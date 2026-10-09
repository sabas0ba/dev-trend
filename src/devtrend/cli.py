"""CLI の定義。

全段階を単一 CLI のサブコマンドとし、手元と GitHub Actions で同じコマンドを使う。
引数の体系は docs/spec.md の「CLI」節に従う。各段階の処理は実装段階ごとに
追加するため、未実装のサブコマンドは明示的な終了コードで失敗させる。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from devtrend import __version__
from devtrend.model import ModelError, load_report
from devtrend.render import OUTPUT_FILES, render_all
from devtrend.select import narrow_range, parse_day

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

    prepare = subparsers.add_parser("prepare", help="要約の依頼バンドルを出力する")
    prepare.add_argument("--only", action="append", default=[], metavar="KEY_OR_REPO", help="依頼対象を項目 key またはリポジトリで絞り込む")
    prepare.add_argument("--force", action="store_true", help="input_hash が一致する項目も依頼に載せる")
    prepare.add_argument("--dry-run", action="store_true", help="依頼対象と理由を表示し、ファイルを書かない")

    render = subparsers.add_parser("render", help="要約結果を検証して取り込み、指定形式を出力する")
    render.add_argument(
        "--data",
        metavar="PATH",
        help="正規化 JSON (既定: <out>/data.json)",
    )
    _add_range_arguments(render)
    render.add_argument(
        "--format",
        dest="formats",
        type=parse_formats,
        default=list(FORMATS),
        metavar=",".join(FORMATS),
        help="出力形式 (comma 区切り)",
    )

    subparsers.add_parser("check", help="要約結果の検証だけを行い、結果を報告する")

    return parser


def _error(message: str) -> int:
    print(f"devtrend: {message}", file=sys.stderr)
    return EXIT_ERROR


def run_render(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    data_path = Path(args.data) if args.data else out_dir / "data.json"
    if not data_path.is_file():
        return _error(f"正規化 JSON がない: {data_path}")
    try:
        report = load_report(data_path)
        since = None if args.since is None else parse_day(args.since)
        until = None if args.until is None else parse_day(args.until)
        report = narrow_range(report, since, until)
    except (ModelError, ValueError) as error:
        return _error(str(error))

    # 要約結果の読み込みと検証は実装段階 4 で追加する。それまでは抽出要約のみで出力する。
    outputs = render_all(report, args.formats, summaries={})
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        path = out_dir / OUTPUT_FILES[name]
        path.write_text(content, encoding="utf-8")
        print(f"devtrend: {name} -> {path}")
    return EXIT_OK


def _not_implemented(args: argparse.Namespace) -> int:
    # 各段階の実装は docs/development.md の「実装の進め方」に従って追加する。
    print(f"devtrend: サブコマンド {args.command!r} は未実装です", file=sys.stderr)
    return EXIT_USAGE


COMMANDS: Final[dict[str, Callable[[argparse.Namespace], int]]] = {
    "collect": _not_implemented,
    "prepare": _not_implemented,
    "render": run_render,
    "check": _not_implemented,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return COMMANDS[args.command](args)
