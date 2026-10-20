"""スナップショット蓄積。

実行ごとの正規化 JSON を週 1 件 (その週の月曜日の日付をファイル名にする) 保存し、
次回以降の collect が過去分を読み込んで統合する。API から復元できない情報、すなわち
PR を経ずに消えた branch と ahead / behind の推移が加わる。

保存先は任意のディレクトリであり、GitHub Actions では data ブランチの checkout を指す。
手元実行で data ブランチを読むだけにしたい場合は読み取り専用で使う。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Final

from devtrend.model import AheadBehind, Item, ModelError, Repo, Report, State, WeeklyCount, dump_report, load_report
from devtrend.timeline import week_start

SNAPSHOTS_DIR: Final = "snapshots"
_NAME: Final = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")


@dataclass(frozen=True)
class Snapshot:
    week: date
    path: Path
    report: Report


@dataclass(frozen=True)
class SnapshotLoad:
    snapshots: list[Snapshot]  # 古い順
    problems: list[str]


def snapshot_path(directory: Path, today: date) -> Path:
    return directory / f"{week_start(today).isoformat()}.json"


def strip_local(report: Report) -> Report:
    """ローカル clone 由来の内容を除く。公開先 (data ブランチ) に未 push の内容を書かないため。"""
    repos: list[Repo] = []
    for repo in report.repos:
        if "github" not in {s for item in repo.items for s in item.sources} and repo.id.startswith("local/"):
            continue
        items = tuple(
            replace(item, sources=("github",), commits=tuple(c for c in item.commits if c.pushed))
            for item in repo.items
            if item.state is not State.LOCAL and "github" in item.sources
        )
        repos.append(replace(repo, items=items))
    return replace(report, repos=tuple(repos))


def write_snapshot(directory: Path, report: Report, today: date) -> Path:
    """その週のファイルを上書きする。呼び出し側がローカル由来の内容を除いた report を渡す。"""
    directory.mkdir(parents=True, exist_ok=True)
    path = snapshot_path(directory, today)
    path.write_text(dump_report(report), encoding="utf-8")
    return path


def prune_snapshots(directory: Path, today: date, keep_weeks: int) -> list[Path]:
    """保持週数より古いファイルを削除し、削除したパスを返す。"""
    oldest = week_start(today) - timedelta(days=7 * (keep_weeks - 1))
    removed: list[Path] = []
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        match = _NAME.match(path.name)
        if match is None:
            continue
        try:
            week = date.fromisoformat(match.group(1))
        except ValueError:
            continue
        if week < oldest:
            path.unlink()
            removed.append(path)
    return removed


def load_snapshots(directory: Path, exclude: Path | None = None) -> SnapshotLoad:
    """ディレクトリ内のスナップショットを古い順に読む。壊れたファイルは問題として報告し、読み飛ばす。"""
    snapshots: list[Snapshot] = []
    problems: list[str] = []
    if not directory.is_dir():
        return SnapshotLoad(snapshots=[], problems=[])
    for path in sorted(directory.glob("*.json")):
        if exclude is not None and path.resolve() == exclude.resolve():
            continue
        match = _NAME.match(path.name)
        if match is None:
            problems.append(f"{path.name}: ファイル名が YYYY-MM-DD.json でない")
            continue
        try:
            week = date.fromisoformat(match.group(1))
            report = load_report(path)
        except (ValueError, ModelError, OSError) as error:
            problems.append(f"{path.name}: {error}")
            continue
        snapshots.append(Snapshot(week=week, path=path, report=report))
    return SnapshotLoad(snapshots=snapshots, problems=problems)


def integrate(report: Report, snapshots: list[Snapshot], *, excluded_keys: frozenset[str] = frozenset()) -> Report:
    """過去のスナップショットを現在の収集結果に統合する。

    - 現在の結果に無い項目 (PR を経ずに消えた branch など) は、最新のスナップショットの内容で
      補い、期間が対象期間に重なるものだけ残す
    - ahead / behind の推移は、各スナップショットの値を古い順に並べ、現在の値を末尾に置く
    - 週次コミット数は現在の結果を優先し、無い週をスナップショットで補う
    - 今回の収集で明示的に除外された key は、消えた branch と区別して復元しない
    対象から外れたリポジトリ (スナップショットにしか無いもの) は加えない。
    """
    if not snapshots:
        return report
    today = report.generated_at.date()
    repos: list[Repo] = []
    for repo in report.repos:
        past = [(snap.week, r) for snap in snapshots for r in snap.report.repos if r.id == repo.id]
        current_keys = {item.key for item in repo.items}

        items: list[Item] = []
        for item in repo.items:
            items.append(replace(item, history=_with_current(_history(item.key, past), item, today)))

        recovered: dict[str, Item] = {}
        for _week, old in past:
            for item in old.items:
                if item.key not in current_keys and item.key not in excluded_keys and item.period.overlaps(report.range):
                    recovered[item.key] = item
        for key, item in recovered.items():
            items.append(replace(item, history=_history(key, past)))
        items.sort(key=lambda i: (i.start, i.end, i.key))

        weekly = {w.week: w.count for _week, old in past for w in old.weekly_commits}
        weekly.update({w.week: w.count for w in repo.weekly_commits})
        in_range = {w: c for w, c in weekly.items() if week_start(report.range.start) <= w <= report.range.end}
        repos.append(
            replace(
                repo,
                items=tuple(items),
                weekly_commits=tuple(WeeklyCount(week=w, count=c) for w, c in sorted(in_range.items())),
            )
        )
    return replace(report, repos=tuple(repos))


def _history(key: str, past: list[tuple[date, Repo]]) -> tuple[AheadBehind, ...]:
    points: list[AheadBehind] = []
    for week, old in past:
        for item in old.items:
            if item.key == key and item.ahead is not None and item.behind is not None:
                points.append(AheadBehind(date=week, ahead=item.ahead, behind=item.behind))
    return tuple(points)


def _with_current(points: tuple[AheadBehind, ...], item: Item, today: date) -> tuple[AheadBehind, ...]:
    """現在の値を末尾に置く。同じ週の記録 (読み取り専用で読んだ今週分) は現在の値で置き換える。"""
    if item.ahead is None or item.behind is None:
        return points
    week = week_start(today)
    current = AheadBehind(date=week, ahead=item.ahead, behind=item.behind)
    return tuple(p for p in points if p.date != week) + (current,)
