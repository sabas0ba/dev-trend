"""Mermaid 形式。README や Issue に貼る Markdown として出力する。

gantt はタスク名に `#` と `:` を使えず、状態表現も done / active / crit の 3 種に限られる。
PR のない branch とローカルのみの branch は無印とし、名前に種別を書いて区別する。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

from devtrend.model import State
from devtrend.render.common import ItemView, ReportView, sanitize_text

# gantt の文法に干渉する文字。`%%` はコメント、`;` と改行は文の区切りになる。
# `<` `>` は Mermaid の描画器が HTML として解釈しうるため同様に除く。
_GANTT_FORBIDDEN: Final = re.compile(r"[#:;%<>\r\n]+")

# Markdown の構文として解釈されうる文字をエスケープする。
_MARKDOWN_SPECIAL: Final = re.compile(r"([\\`*_\[\]<>|#~])")

_STATE_TAG: Final[Mapping[State, str]] = {
    State.MERGED: "done",
    State.OPEN: "active",
    State.CLOSED: "crit",
    State.BRANCH: "",
    State.LOCAL: "",
}


def gantt_text(text: str) -> str:
    return _GANTT_FORBIDDEN.sub(" ", sanitize_text(text)).strip() or "-"


def markdown_text(text: str) -> str:
    return _MARKDOWN_SPECIAL.sub(r"\\\1", sanitize_text(text))


def _task_line(view: ItemView) -> str:
    name = gantt_text(" ".join(filter(None, [view.item.branch, view.ref_word, view.state.value])))
    tag = _STATE_TAG[view.state]
    duration = (view.period.end - view.period.start).days + 1
    attributes = ", ".join(filter(None, [tag, view.period.start.isoformat(), f"{duration}d"]))
    return f"    {name} :{attributes}"


def render_gantt(view: ReportView) -> str:
    lines = [
        "gantt",
        f"    title {gantt_text(view.title)}",
        "    dateFormat YYYY-MM-DD",
        "    axisFormat %m-%d",
    ]
    for repo in view.repos:
        if not repo.items:
            continue
        lines.append(f"    section {gantt_text(repo.label)}")
        lines.extend(_task_line(item) for item in repo.items)
    return "\n".join(lines)


def render_weekly_chart(view: ReportView, repo_index: int) -> str:
    repo = view.repos[repo_index]
    labels = ", ".join(view.week_labels)
    values = ", ".join(str(c) for c in repo.weekly)
    top = max(repo.weekly, default=0) or 1
    return "\n".join(
        [
            "xychart-beta",
            f'    title "{gantt_text(repo.label).replace(chr(34), " ")}"',
            f"    x-axis [{labels}]",
            f'    y-axis "commits" 0 --> {top}',
            f"    bar [{values}]",
        ]
    )


def _item_bullets(view: ItemView) -> list[str]:
    head = " ".join(
        filter(
            None,
            [
                f"- **{markdown_text(view.item.branch)}**",
                view.ref_word,
                view.state.value,
                f"{view.period_text}, {view.stats_text}",
            ],
        )
    )
    lines = [head]
    if view.title:
        lines.append(f"  - title: {markdown_text(view.title)}")
    if view.extract_text:
        lines.append(f"  - {markdown_text(view.extract_text)}")
    if view.development:
        lines.append(f"  - 開発: {markdown_text(view.development)}")
    if view.discussion:
        lines.append(f"  - 議論: {markdown_text(view.discussion)}")
    return lines


def render_mermaid(view: ReportView) -> str:
    parts: list[str] = [f"# {markdown_text(view.title)}", "", "```mermaid", render_gantt(view), "```", ""]
    parts.append("## weekly commits")
    parts.append("")
    for index, repo in enumerate(view.repos):
        parts.append(f"### {markdown_text(repo.label)} ({repo.total})")
        parts.append("")
        parts.extend(["```mermaid", render_weekly_chart(view, index), "```", ""])
    parts.append("## items")
    parts.append("")
    for item in view.all_items():
        parts.extend(_item_bullets(item))
    return "\n".join(parts).rstrip("\n") + "\n"
