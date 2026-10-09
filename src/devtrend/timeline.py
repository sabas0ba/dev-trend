"""日付と週に関する補助関数。renderer 間で同じ週の区切りと表記を使うために集約する。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Final

from devtrend.model import DateRange

_WEEK: Final = timedelta(days=7)


def week_start(day: date) -> date:
    """その日を含む週の月曜日。ISO 週に合わせる。"""
    return day - timedelta(days=day.weekday())


def week_label(monday: date) -> str:
    """`W33` 形式。年をまたぐ範囲でも ISO 週番号で一意に読める長さに留める。"""
    return f"W{monday.isocalendar().week:02d}"


def weeks_in(period: DateRange) -> list[date]:
    """期間に重なる週の月曜日を昇順で返す。"""
    weeks: list[date] = []
    monday = week_start(period.start)
    while monday <= period.end:
        weeks.append(monday)
        monday += _WEEK
    return weeks


def clamp(period: DateRange, bounds: DateRange) -> DateRange | None:
    """`period` を `bounds` に収める。重ならなければ None。"""
    if not period.overlaps(bounds):
        return None
    return DateRange(max(period.start, bounds.start), min(period.end, bounds.end))


def short_date(day: date) -> str:
    return day.strftime("%m-%d")
