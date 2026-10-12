"""ASCII 形式。端末、CI ログ、PR コメントに貼るための縮約版。

1 文字あたりの日数は期間に応じて 1、2、7 から選び、横幅を一定以下に保つ。
コミット単位の点は省略し、未 push のコミットがある日だけ `~` で区別する。
"""

from __future__ import annotations

import math
from datetime import date
from typing import Final

from devtrend.model import DateRange, State
from devtrend.render.common import (
    STATE_SYMBOL,
    ItemView,
    ReportView,
    display_width,
    pad_to_width,
    truncate_to_width,
)
from devtrend.timeline import short_date, weeks_in

# 図の横幅の上限 (文字数)。80 桁の端末で項目ラベルと合わせて収まる値。
MAX_COLUMNS: Final = 84

# 1 文字あたりの日数の候補。週の区切りと整合する値に限る。
DAYS_PER_CHAR_CHOICES: Final = (1, 2, 7)

LEGEND: Final = "legend: = active  ~ unpushed  M merged  X closed  > open  . no activity (no PR)  L local"

# branch 名の表示幅の上限。長い名前で図が右に押し出されるのを防ぐ。
MAX_BRANCH_WIDTH: Final = 40


def choose_days_per_char(days: int) -> int:
    """横幅が MAX_COLUMNS 以下になる最小の縮尺。候補で収まらない長い期間は週の倍数で広げる。"""
    for candidate in DAYS_PER_CHAR_CHOICES:
        if math.ceil(days / candidate) <= MAX_COLUMNS:
            return candidate
    weeks_per_char = math.ceil(days / (7 * MAX_COLUMNS))
    return 7 * weeks_per_char


class _Scale:
    def __init__(self, start: date, days: int) -> None:
        self.start = start
        self.days_per_char = choose_days_per_char(days)
        self.columns = math.ceil(days / self.days_per_char)

    def column(self, day: date) -> int:
        return (day - self.start).days // self.days_per_char

    def header(self) -> str:
        """週の開始位置に `|MM-DD` を置く。桁が足りない縮尺では間引く。"""
        chars = [" "] * self.columns
        chars_per_week = 7 / self.days_per_char
        every = max(1, math.ceil(6 / chars_per_week))
        end = self.start.fromordinal(self.start.toordinal() + self.days_per_char * self.columns - 1)
        for index, monday in enumerate(weeks_in(DateRange(self.start, end))):
            if monday < self.start or index % every:
                continue
            col = self.column(monday)
            label = "|" + short_date(monday)
            for offset, char in enumerate(label):
                if col + offset < self.columns:
                    chars[col + offset] = char
        return "".join(chars).rstrip()

    def lane(self, view: ItemView) -> str:
        chars = [" "] * self.columns
        first = self.column(view.period.start)
        last = self.column(view.period.end)
        for col in range(first, last + 1):
            chars[col] = "="
        for commit in view.item.commits:
            if not commit.pushed and view.period.start <= commit.date <= view.period.end:
                chars[self.column(commit.date)] = "~"
        state = view.state
        if state in (State.BRANCH, State.LOCAL):
            # PR が無い branch は、最後のコミット以降を「活動なし」として範囲の末尾まで示す。
            for col in range(last + 1, self.columns):
                chars[col] = "."
            if state is State.LOCAL:
                chars[last] = STATE_SYMBOL[state]
        else:
            # 範囲内で終わる項目は終端記号を次の桁に置く。範囲の末尾に達する場合は最後の桁を使う。
            marker_col = min(last + 1, self.columns - 1)
            chars[marker_col] = STATE_SYMBOL[state]
        return "".join(chars).rstrip()


def _label_widths(view: ReportView) -> tuple[int, int]:
    items = view.all_items()
    branch_width = min(MAX_BRANCH_WIDTH, max([display_width(v.item.branch) for v in items] + [len("branch")]))
    ref_width = max([len(v.ref) for v in items] + [1])
    return branch_width, ref_width


def render_ascii(view: ReportView) -> str:
    scale = _Scale(view.range.start, view.range.days)
    branch_width, ref_width = _label_widths(view)
    label_width = 2 + branch_width + 2 + ref_width + 2

    lines: list[str] = [view.title, LEGEND, ""]
    lines.append(" " * label_width + scale.header())
    for repo in view.repos:
        lines.append(repo.label)
        for item in repo.items:
            branch = truncate_to_width(item.item.branch, branch_width)
            label = "  " + pad_to_width(branch, branch_width) + "  " + item.ref.rjust(ref_width) + "  "
            lines.append((label + scale.lane(item)).rstrip())
            if item.development:
                text = truncate_to_width("開発: " + item.development, scale.columns)
                lines.append(" " * label_width + text)
    lines.append("")

    lines.extend(_weekly_table(view, label_width))
    lines.append("")
    lines.extend(_details(view))
    return "\n".join(lines).rstrip("\n") + "\n"


def _weekly_table(view: ReportView, label_width: int) -> list[str]:
    cell = max(4, max((len(str(c)) for r in view.repos for c in r.weekly), default=1) + 1)
    header = pad_to_width("weekly commits", label_width) + "".join(l.rjust(cell) for l in view.week_labels) + "   total"
    rows = [header]
    for repo in view.repos:
        counts = "".join(str(c).rjust(cell) for c in repo.weekly)
        rows.append(pad_to_width("  " + repo.label, label_width) + counts + str(repo.total).rjust(8))
    return rows


def _details(view: ReportView) -> list[str]:
    lines: list[str] = []
    for item in view.all_items():
        head = f"{item.item.branch} {item.ref}  {item.state.value}  {item.period_text}  {item.stats_text}"
        lines.append(head)
        if item.title:
            lines.append(f"  title: {item.title}")
        if item.extract_text:
            lines.append(f"  {item.extract_text}")
        if item.development:
            lines.append(f"  開発: {item.development}")
        if item.discussion:
            lines.append(f"  議論: {item.discussion}")
    return lines
