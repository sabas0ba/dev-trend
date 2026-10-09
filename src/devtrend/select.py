"""レポートの対象期間の絞り込み。render の `--since` / `--until` が使う。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from devtrend.model import DateRange, Repo, Report, WeeklyCount
from devtrend.timeline import week_start


def narrow_range(report: Report, since: date | None, until: date | None) -> Report:
    """期間を狭めた Report を返す。期間に重ならない項目と週は除く。項目の期間自体は変えない。"""
    start = report.range.start if since is None else max(since, report.range.start)
    end = report.range.end if until is None else min(until, report.range.end)
    if end < start:
        raise ValueError(f"期間が空: {start} .. {end}")
    bounds = DateRange(start, end)
    if bounds == report.range:
        return report

    first_week = week_start(start)
    repos: list[Repo] = []
    for repo in report.repos:
        items = tuple(item for item in repo.items if item.period.overlaps(bounds))
        weekly = tuple(w for w in repo.weekly_commits if first_week <= w.week <= end)
        repos.append(replace(repo, items=items, weekly_commits=weekly))
    return replace(report, range=bounds, repos=tuple(repos))


def parse_day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise ValueError(f"日付は YYYY-MM-DD 形式で指定する: {text!r}") from error


__all__ = ["WeeklyCount", "narrow_range", "parse_day"]
