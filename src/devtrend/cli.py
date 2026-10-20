"""CLI の定義。

全段階を単一 CLI のサブコマンドとし、手元と GitHub Actions で同じコマンドを使う。
引数の体系は docs/spec.md の「CLI」節に従う。各段階の処理は実装段階ごとに
追加するため、未実装のサブコマンドは明示的な終了コードで失敗させる。
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Final

from devtrend import __version__
from devtrend.config import Config, ConfigError, load_config
from devtrend.github.client import GitHubClient, GitHubError
from devtrend.github.collector import CollectError, CollectOptions, collect_repo, list_owner_repos
from devtrend.local.collector import LocalCollectError, LocalOptions, collect_local
from devtrend.merge import MergeError, merge_repos
from devtrend.model import DateRange, ModelError, Report, dump_report, load_report
from devtrend.prepare import build_bundle, select_entries, write_bundle
from devtrend.render import OUTPUT_FILES, render_all
from devtrend.select import narrow_range, parse_day
from devtrend.snapshot import SNAPSHOTS_DIR, integrate, load_snapshots, prune_snapshots, strip_local, write_snapshot
from devtrend.summaries import SUMMARIES_DIR, SummaryLoad, load_summaries
from devtrend.timeline import week_start

# 認証トークンを受け取る環境変数。値はログと生成物に出力しない。
TOKEN_ENV: Final = "GITHUB_TOKEN"

DATA_FILE: Final = "data.json"

# 既定の設定ファイル名。--config を省略したときにリポジトリ直下から読む。
DEFAULT_CONFIG: Final = "dev-trend.toml"

# 手元実行の既定の出力先。一時ファイルはリポジトリ内の git ignore 対象に置く。
DEFAULT_OUT: Final = ".work/out"

# render が受け付ける出力形式。順序は --format の既定値の順序でもある。
FORMATS: Final[tuple[str, ...]] = ("html", "ascii", "mermaid")

EXIT_OK: Final = 0
EXIT_ERROR: Final = 1
# argparse の usage error と同じ値。未実装も利用者の操作では解消できないため揃える。
EXIT_USAGE: Final = 2

SUBCOMMANDS: Final[tuple[str, ...]] = ("collect", "prepare", "render", "check")


def parse_formats(value: str) -> list[str]:
    """`--format html,ascii` 形式の値を検証して一覧にする。

    重複は除き、未知の形式は argparse のエラーとして利用者に返す。
    """
    formats: list[str] = []
    for name in value.split(","):
        name = name.strip()
        if not name:
            continue
        if name not in FORMATS:
            choices = ", ".join(FORMATS)
            raise argparse.ArgumentTypeError(f"未知の出力形式 {name!r} (選択肢: {choices})")
        if name not in formats:
            formats.append(name)
    if not formats:
        raise argparse.ArgumentTypeError("出力形式を 1 つ以上指定する")
    return formats


def _add_range_arguments(parser: argparse.ArgumentParser) -> None:
    # collect と render の双方で対象期間を指定できるようにする。
    parser.add_argument("--since", metavar="DATE", help="対象期間の開始日 (YYYY-MM-DD)")
    parser.add_argument("--until", metavar="DATE", help="対象期間の終了日 (YYYY-MM-DD)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devtrend",
        description="GitHub リポジトリ群の branch / PR 単位の開発トレンドを図示する",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--config",
        metavar="PATH",
        default=DEFAULT_CONFIG,
        help=f"設定ファイル (既定: {DEFAULT_CONFIG})",
    )
    parser.add_argument(
        "--out",
        metavar="DIR",
        default=DEFAULT_OUT,
        help=f"出力先ディレクトリ (既定: {DEFAULT_OUT})",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    collect = subparsers.add_parser("collect", help="データソースから正規化 JSON を生成する")
    collect.add_argument("--repo", action="append", default=[], metavar="OWNER/NAME", help="対象リポジトリを追加する")
    collect.add_argument("--owner", action="append", default=[], metavar="OWNER", help="対象のユーザまたは organization を追加する")
    collect.add_argument("--local", action="append", default=[], metavar="PATH", help="対象のローカル clone を追加する")
    _add_range_arguments(collect)
    collect.add_argument(
        "--snapshots",
        metavar="DIR",
        help=f"スナップショットのディレクトリ (既定: <out>/{SNAPSHOTS_DIR})。指定すると設定の snapshot.enabled に関わらず蓄積を有効にする",
    )
    collect.add_argument(
        "--snapshots-read-only",
        action="store_true",
        help="スナップショットを読むだけで書かない (手元で data ブランチの checkout を参照するとき)",
    )

    prepare = subparsers.add_parser("prepare", help="要約の依頼バンドルを出力する")
    _add_data_arguments(prepare)
    prepare.add_argument("--only", action="append", default=[], metavar="KEY_OR_REPO", help="依頼対象を項目 key またはリポジトリで絞り込む")
    prepare.add_argument("--force", action="store_true", help="input_hash が一致する項目も依頼に載せる")
    prepare.add_argument("--dry-run", action="store_true", help="依頼対象と理由を表示し、ファイルを書かない")

    render = subparsers.add_parser("render", help="要約結果を検証して取り込み、指定形式を出力する")
    _add_data_arguments(render)
    _add_range_arguments(render)
    render.add_argument(
        "--format",
        dest="formats",
        type=parse_formats,
        default=list(FORMATS),
        metavar=",".join(FORMATS),
        help="出力形式 (comma 区切り)",
    )

    check = subparsers.add_parser("check", help="要約結果の検証だけを行い、結果を報告する")
    _add_data_arguments(check)

    return parser


def _add_data_arguments(parser: argparse.ArgumentParser) -> None:
    # prepare、render、check は同じ入力 (正規化 JSON と要約結果) を読む。
    parser.add_argument("--data", metavar="PATH", help=f"正規化 JSON (既定: <out>/{DATA_FILE})")
    parser.add_argument("--summaries", metavar="DIR", help=f"要約結果のディレクトリ (既定: <out>/{SUMMARIES_DIR})")


def _error(message: str) -> int:
    print(f"devtrend: {message}", file=sys.stderr)
    return EXIT_ERROR


def _log(message: str) -> None:
    print(f"devtrend: {message}", file=sys.stderr)


def _load_config(args: argparse.Namespace) -> Config:
    path = Path(args.config)
    # 既定名のファイルが無いのは正常 (既定値で動く)。明示されたパスが無いのは誤り。
    if args.config != DEFAULT_CONFIG and not path.is_file():
        raise ConfigError(f"設定ファイルがない: {path}")
    return load_config(path)


def default_range(weeks: int, today: date) -> DateRange:
    """直近 `weeks` 週。今日を含む週の月曜日から数えて週数分さかのぼる。"""
    start = week_start(today) - timedelta(days=7 * (weeks - 1))
    return DateRange(start, today)


def _range_from_args(args: argparse.Namespace, config: Config, today: date) -> DateRange:
    if args.since is None and args.until is None:
        return default_range(config.range.weeks, today)
    base = default_range(config.range.weeks, today)
    start = base.start if args.since is None else parse_day(args.since)
    end = today if args.until is None else parse_day(args.until)
    if end < start:
        raise ValueError(f"期間が空: {start} .. {end}")
    return DateRange(start, end)


def resolve_targets(client: GitHubClient, config: Config, args: argparse.Namespace) -> list[str]:
    """設定と引数から対象リポジトリの一覧を作る。順序を保ち、重複と除外対象を除く。"""
    repos: list[str] = []

    def add(repo_id: str) -> None:
        if repo_id not in repos and repo_id not in config.targets.exclude:
            repos.append(repo_id)

    for owner in list(config.targets.owners) + list(args.owner):
        for repo_id in list_owner_repos(client, owner):
            add(repo_id)
    for repo_id in list(config.targets.repos) + list(args.repo):
        if repo_id.count("/") != 1 or not all(repo_id.split("/")):
            raise CollectError(f"リポジトリは owner/name 形式で指定する: {repo_id!r}")
        add(repo_id)
    return repos


def run_collect(
    args: argparse.Namespace,
    client_factory: Callable[[str | None], GitHubClient] = GitHubClient,
    today: date | None = None,
    now: datetime | None = None,
) -> int:
    try:
        config = _load_config(args)
        today = today or datetime.now(timezone.utc).date()
        bounds = _range_from_args(args, config, today)
        local_paths = [Path(p) for p in list(config.targets.local) + list(args.local)]
        wants_github = bool(config.targets.owners or config.targets.repos or args.owner or args.repo)
        if not wants_github and not local_paths:
            return _error("対象がない (--repo / --owner / --local または設定ファイルで指定する)")

        github_repos = []
        excluded_keys: set[str] = set()
        requests = 0
        if wants_github:
            token = os.environ.get(TOKEN_ENV) or None
            client = client_factory(token)
            if not client.authenticated:
                _log(f"{TOKEN_ENV} が未設定のため、未認証の低い rate limit で GitHub API に接続する")
            targets = resolve_targets(client, config, args)
            if not targets and not local_paths:
                return _error("対象リポジトリがない (--repo / --owner または設定ファイルで指定する)")
            options = CollectOptions(range=bounds, language=config.summary.language)
            for repo_id in targets:
                before = client.request_count
                warnings: list[str] = []
                repo = collect_repo(client, repo_id, options, warnings=warnings, excluded_keys=excluded_keys)
                for warning in warnings:
                    _log(f"warning: {warning}")
                github_repos.append(repo)
                _log(f"collect {repo_id}: {len(repo.items)} items, {client.request_count - before} requests")
            requests = client.request_count

        generated_at = now or datetime.now(timezone.utc)
        if config.snapshot.enabled or args.snapshots:
            if wants_github:
                github_repos = _apply_snapshots(args, config, github_repos, bounds, generated_at, today, frozenset(excluded_keys))
            else:
                # GitHub 側を収集していない実行で空の結果を保存すると、その週の記録を消してしまう。
                _log("snapshots: GitHub の対象が無いため、スナップショットの保存と統合を行わない")

        local_repos = []
        local_options = LocalOptions(range=bounds, language=config.summary.language)
        for path in local_paths:
            repo = collect_local(path, local_options)
            local_repos.append(repo)
            _log(f"collect {path} ({repo.id}): {len(repo.items)} local items")
        repos = merge_repos(github_repos, local_repos, config.summary.language)
    except (ConfigError, CollectError, LocalCollectError, MergeError, GitHubError, ValueError) as error:
        return _error(str(error))

    report = Report(generated_at=generated_at, range=bounds, repos=tuple(repos))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / DATA_FILE
    path.write_text(dump_report(report), encoding="utf-8")
    _log(f"data -> {path} ({bounds.start} .. {bounds.end}, {requests} requests)")
    return EXIT_OK


def _summaries_dir(args: argparse.Namespace) -> Path:
    return Path(args.summaries) if args.summaries else Path(args.out) / SUMMARIES_DIR


def _load_inputs(args: argparse.Namespace) -> tuple[Report, SummaryLoad, Config]:
    """正規化 JSON、要約結果、設定を読む。失敗は ModelError / ConfigError / FileNotFoundError。"""
    config = _load_config(args)
    out_dir = Path(args.out)
    data_path = Path(args.data) if args.data else out_dir / DATA_FILE
    if not data_path.is_file():
        raise FileNotFoundError(f"正規化 JSON がない: {data_path}")
    report = load_report(data_path)
    load = load_summaries(_summaries_dir(args), report, config.summary.max_chars)
    return report, load, config


def _report_problems(load: SummaryLoad) -> None:
    for problem in load.problems:
        _log(f"warning: 要約結果を採用しない: {problem}")


def run_render(args: argparse.Namespace) -> int:
    try:
        report, load, _config = _load_inputs(args)
        since = None if args.since is None else parse_day(args.since)
        until = None if args.until is None else parse_day(args.until)
        report = narrow_range(report, since, until)
    except (ModelError, ConfigError, ValueError, FileNotFoundError) as error:
        return _error(str(error))
    _report_problems(load)

    outputs = render_all(report, args.formats, summaries=load.valid)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        path = out_dir / OUTPUT_FILES[name]
        path.write_text(content, encoding="utf-8")
        _log(f"{name} -> {path}")
    return EXIT_OK


def run_prepare(args: argparse.Namespace, now: datetime | None = None) -> int:
    try:
        report, load, config = _load_inputs(args)
    except (ModelError, ConfigError, ValueError, FileNotFoundError) as error:
        return _error(str(error))
    _report_problems(load)

    entries = select_entries(
        report,
        load,
        out_dir=Path(args.out),
        summaries_dir=_summaries_dir(args),
        only=args.only,
        force=args.force,
        disable_for=config.summary.disable_for,
    )
    if args.dry_run:
        for entry in entries:
            print(f"{entry.reason:8} {entry.key}")
        _log(f"{len(entries)} 件を依頼する (dry-run、書き込みなし)")
        return EXIT_OK

    bundle = build_bundle(
        report,
        entries,
        config.summary.language,
        config.summary.max_chars,
        summaries_dir=_summaries_dir(args),
        generated_at=now,
        working_directory=os.getcwd(),
    )
    requests_dir = write_bundle(bundle, Path(args.out))
    _log(f"requests -> {requests_dir} ({len(entries)} 件)")
    return EXIT_OK


def run_check(args: argparse.Namespace) -> int:
    try:
        report, load, _config = _load_inputs(args)
    except (ModelError, ConfigError, ValueError, FileNotFoundError) as error:
        return _error(str(error))
    _report_problems(load)
    total = len(report.items())
    print(f"valid: {len(load.valid)} / {total}, stale: {len(load.stale)}, missing: {len(load.missing)}, invalid: {len(load.problems)}")
    for key in load.stale:
        print(f"stale    {key}")
    for key in load.missing:
        print(f"missing  {key}")
    return EXIT_ERROR if load.problems else EXIT_OK


def _apply_snapshots(
    args: argparse.Namespace,
    config: Config,
    github_repos: list,
    bounds: DateRange,
    generated_at: datetime,
    today: date,
    excluded_keys: frozenset[str],
) -> list:
    """GitHub 側の結果をスナップショットとして保存し、過去分を統合して返す。

    ローカル clone の統合前に行うため、未 push の内容は保存されない。
    """
    directory = Path(args.snapshots) if args.snapshots else Path(args.out) / SNAPSHOTS_DIR
    current = Report(generated_at=generated_at, range=bounds, repos=tuple(github_repos))
    # 書いた直後のファイルは現在の結果そのものなので読まない。読み取り専用では今週の記録も
    # 他の実行が残したものであり、統合の対象に含める (同じ週の推移は現在の値で上書きされる)。
    written: Path | None = None
    if not args.snapshots_read_only:
        written = write_snapshot(directory, strip_local(current), today)
        removed = prune_snapshots(directory, today, config.snapshot.keep_weeks)
        _log(f"snapshot -> {written}" + (f" ({len(removed)} 件を削除)" if removed else ""))
    load = load_snapshots(directory, exclude=written)
    for problem in load.problems:
        _log(f"warning: スナップショットを読み飛ばす: {problem}")
    if load.snapshots:
        _log(f"snapshots: {len(load.snapshots)} 件を統合 ({load.snapshots[0].week} .. {load.snapshots[-1].week})")
    return list(integrate(current, load.snapshots, excluded_keys=excluded_keys).repos)


COMMANDS: Final[dict[str, Callable[[argparse.Namespace], int]]] = {
    "collect": run_collect,
    "prepare": run_prepare,
    "render": run_render,
    "check": run_check,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return COMMANDS[args.command](args)
