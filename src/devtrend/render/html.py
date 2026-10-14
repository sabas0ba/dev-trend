"""HTML 形式。単一ファイル、外部依存なし、inline SVG で描画する。

要約結果とリポジトリ由来の文字列は信頼せず、すべて `html.escape` を経て埋め込む。
色は状態と系列の識別に使うが、記号と表で同じ情報を読めるようにする (色のみに依存しない)。
配色は明暗双方で検証済みの値を CSS 変数に置き、`prefers-color-scheme` で切り替える。
"""

from __future__ import annotations

import html
import math
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Final

from devtrend.keys import key_to_html_id
from devtrend.model import State
from devtrend.render.common import STATE_SYMBOL, ItemView, RepoView, ReportView, sanitize_text
from devtrend.timeline import short_date

# 図の寸法 (viewBox 単位)。幅は CSS で親要素に合わせて縮尺する。
WIDTH: Final = 960
LABEL_WIDTH: Final = 250
RIGHT_PAD: Final = 16
LANE_HEIGHT: Final = 28
HEADER_HEIGHT: Final = 24
BAR_HEIGHT: Final = 12
DOT_RADIUS: Final = 4

# 週次チャートの寸法。
WEEKLY_HEIGHT: Final = 180
WEEKLY_LEFT: Final = 48
WEEKLY_BOTTOM: Final = 28
MAX_BAR_WIDTH: Final = 24
STACK_GAP: Final = 2

# 系列 (リポジトリ) に割り当てる色の数。超えた分は "Other" に畳む。
MAX_SERIES: Final = 8

_STATE_CLASS: Final[Mapping[State, str]] = {
    State.MERGED: "merged",
    State.OPEN: "open",
    State.CLOSED: "closed",
    State.BRANCH: "branch",
    State.LOCAL: "local",
}


def esc(text: str) -> str:
    return html.escape(sanitize_text(text), quote=True)


def _fit_text(text: str, width_px: float, font_px: float = 12) -> str:
    """SVG の text は折り返さないため、推定幅で切り詰める。全角文字は 1 文字を 1em とみなす。"""
    budget = width_px
    result: list[str] = []
    for char in text:
        char_width = font_px if ord(char) > 0x2E7F else font_px * 0.58
        if budget - char_width < font_px:
            return "".join(result) + "…" if result else ""
        budget -= char_width
        result.append(char)
    return "".join(result)


class _TimeScale:
    def __init__(self, start: date, days: int) -> None:
        self.start = start
        self.days = days
        self.plot_width = WIDTH - LABEL_WIDTH - RIGHT_PAD
        self.day_width = self.plot_width / days

    def x(self, day: date) -> float:
        return LABEL_WIDTH + (day - self.start).days * self.day_width

    def center(self, day: date) -> float:
        return self.x(day) + self.day_width / 2


def _fmt(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _bar_path(x0: float, x1: float, y: float, h: float, rounded_end: bool) -> str:
    """開始側を直角、終端側を 4px の丸みにする。終端が範囲外で切れる場合は直角のまま。"""
    if not rounded_end or x1 - x0 < 8:
        return f"M{_fmt(x0)},{_fmt(y)}H{_fmt(x1)}V{_fmt(y + h)}H{_fmt(x0)}Z"
    r = 4
    return (
        f"M{_fmt(x0)},{_fmt(y)}H{_fmt(x1 - r)}Q{_fmt(x1)},{_fmt(y)} {_fmt(x1)},{_fmt(y + r)}"
        f"V{_fmt(y + h - r)}Q{_fmt(x1)},{_fmt(y + h)} {_fmt(x1 - r)},{_fmt(y + h)}H{_fmt(x0)}Z"
    )


def _swimlane_svg(view: ReportView, repo: RepoView, scale: _TimeScale) -> str:
    height = HEADER_HEIGHT + LANE_HEIGHT * len(repo.items) + 8
    out: list[str] = [
        f'<svg class="lanes" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-label="{esc(repo.label)} のスイムレーン">'
    ]
    # 週の境界。ヘアラインの格子と日付ラベル。
    for monday in view.weeks:
        if monday < view.range.start:
            continue
        x = scale.x(monday)
        out.append(f'<line class="grid" x1="{_fmt(x)}" y1="{HEADER_HEIGHT}" x2="{_fmt(x)}" y2="{height}"/>')
        # 右端で切れるラベルは置かない。格子線だけで週の境界は読める。
        if x + 40 <= WIDTH - RIGHT_PAD:
            out.append(f'<text class="axis" x="{_fmt(x + 3)}" y="{HEADER_HEIGHT - 8}">{short_date(monday)}</text>')

    for index, item in enumerate(repo.items):
        top = HEADER_HEIGHT + LANE_HEIGHT * index
        mid = top + LANE_HEIGHT / 2
        state_class = _STATE_CLASS[item.state]
        tooltip = f"{item.item.branch} {item.ref}  {item.state.value}  {item.period_text}  {item.stats_text}"
        out.append(f'<a href="#{key_to_html_id(item.key)}" class="lane {state_class}">')
        out.append(f"<title>{esc(tooltip)}</title>")
        out.append(f'<rect class="lane-bg" x="0" y="{top}" width="{WIDTH}" height="{LANE_HEIGHT}"/>')
        out.append(f'<text class="branch" x="8" y="{_fmt(mid + 4)}">{esc(_fit_text(item.item.branch, 180))}</text>')
        out.append(f'<text class="ref" x="{LABEL_WIDTH - 8}" y="{_fmt(mid + 4)}" text-anchor="end">{esc(item.ref)}</text>')

        x0 = scale.x(item.period.start)
        x1 = scale.x(item.period.end) + scale.day_width
        ends_inside = item.item.end <= view.range.end
        y = mid - BAR_HEIGHT / 2
        out.append(f'<path class="bar" d="{_bar_path(x0, x1, y, BAR_HEIGHT, ends_inside and item.state.has_pr)}"/>')
        if item.state in (State.BRANCH, State.LOCAL) and ends_inside:
            # 最後のコミット以降を「活動なし」として範囲の末尾まで細い線で示す。
            tail_end = LABEL_WIDTH + scale.plot_width
            out.append(f'<line class="idle" x1="{_fmt(x1)}" y1="{_fmt(mid)}" x2="{_fmt(tail_end)}" y2="{_fmt(mid)}"/>')

        for commit in item.item.commits:
            if not item.period.start <= commit.date <= item.period.end:
                continue
            cls = "commit" if commit.pushed else "commit unpushed"
            out.append(f'<circle class="{cls}" cx="{_fmt(scale.center(commit.date))}" cy="{_fmt(mid)}" r="{DOT_RADIUS}"/>')

        symbol = STATE_SYMBOL[item.state]
        marker_x = min(x1 + 6, WIDTH - RIGHT_PAD - 8)
        out.append(f'<text class="marker" x="{_fmt(marker_x)}" y="{_fmt(mid + 4)}">{esc(symbol)}</text>')
        if item.development:
            # 見出しは bar の右に置く。右に余白が無い項目 (範囲の末尾まで続く open など) は左に置く。
            right_x = marker_x + 14
            right_room = WIDTH - RIGHT_PAD - right_x
            left_room = x0 - LABEL_WIDTH - 8
            if right_room >= 60:
                out.append(
                    f'<text class="headline" x="{_fmt(right_x)}" y="{_fmt(mid + 4)}">'
                    f"{esc(_fit_text(item.development, right_room))}</text>"
                )
            elif left_room >= 60:
                out.append(
                    f'<text class="headline" x="{_fmt(x0 - 6)}" y="{_fmt(mid + 4)}" text-anchor="end">'
                    f"{esc(_fit_text(item.development, left_room))}</text>"
                )
        out.append("</a>")
    out.append("</svg>")
    return "\n".join(out)


def _nice_ceiling(value: int) -> int:
    if value <= 0:
        return 1
    magnitude = 10 ** (len(str(value)) - 1)
    for step in (1, 2, 5, 10):
        if value <= step * magnitude:
            return step * magnitude
    return value


def _weekly_svg(view: ReportView) -> str:
    series = list(view.repos[:MAX_SERIES])
    other = list(view.repos[MAX_SERIES:])
    totals = [sum(r.weekly[i] for r in view.repos) for i in range(len(view.weeks))]
    top = _nice_ceiling(max(totals, default=0))
    plot_w = WIDTH - WEEKLY_LEFT - RIGHT_PAD
    plot_h = WEEKLY_HEIGHT - WEEKLY_BOTTOM - 8
    col_w = plot_w / max(1, len(view.weeks))
    bar_w = min(MAX_BAR_WIDTH, col_w * 0.6)
    baseline = 8 + plot_h

    def y_of(value: float) -> float:
        return baseline - value / top * plot_h

    out = [f'<svg class="weekly" viewBox="0 0 {WIDTH} {WEEKLY_HEIGHT}" role="img" aria-label="週次コミット数">']
    for tick in (0, top / 2, top):
        y = y_of(tick)
        out.append(f'<line class="grid" x1="{WEEKLY_LEFT}" y1="{_fmt(y)}" x2="{WIDTH - RIGHT_PAD}" y2="{_fmt(y)}"/>')
        out.append(f'<text class="axis" x="{WEEKLY_LEFT - 6}" y="{_fmt(y + 4)}" text-anchor="end">{_fmt(tick)}</text>')

    for week_index, label in enumerate(view.week_labels):
        cx = WEEKLY_LEFT + col_w * week_index + col_w / 2
        out.append(f'<text class="axis" x="{_fmt(cx)}" y="{WEEKLY_HEIGHT - 10}" text-anchor="middle">{esc(label)}</text>')
        stack_bottom = baseline
        segments: list[tuple[str, str, int]] = [(f"s{i + 1}", r.label, r.weekly[week_index]) for i, r in enumerate(series)]
        if other:
            segments.append(("other", "Other", sum(r.weekly[week_index] for r in other)))
        for cls, name, value in segments:
            if value <= 0:
                continue
            seg_h = value / top * plot_h
            y_top = stack_bottom - seg_h
            # 積み上げの区切りは枠線ではなく、面の色の 2px の隙間で示す。
            draw_h = max(0.0, seg_h - (STACK_GAP if stack_bottom != baseline else 0))
            out.append(
                f'<rect class="seg {cls}" x="{_fmt(cx - bar_w / 2)}" y="{_fmt(y_top)}" '
                f'width="{_fmt(bar_w)}" height="{_fmt(draw_h)}"><title>{esc(f"{label} {name}: {value}")}</title></rect>'
            )
            stack_bottom = y_top
        if totals[week_index]:
            out.append(
                f'<text class="value" x="{_fmt(cx)}" y="{_fmt(y_of(totals[week_index]) - 4)}" '
                f'text-anchor="middle">{totals[week_index]}</text>'
            )
    out.append("</svg>")
    return "\n".join(out)


def _legend_html(view: ReportView) -> str:
    items = [
        ("merged", "M merged"),
        ("open", "&gt; open"),
        ("closed", "X closed"),
        ("branch", ". branch (no PR)"),
        ("local", "L local only"),
    ]
    spans = "".join(f'<span class="key {cls}"><i></i>{label}</span>' for cls, label in items)
    spans += '<span class="key"><i class="dot"></i>commit</span><span class="key"><i class="dot unpushed"></i>unpushed</span>'
    return f'<p class="legend">{spans}</p>'


def _series_legend(view: ReportView) -> str:
    if len(view.repos) < 2:
        return ""
    keys = [f'<span class="key"><i class="sw s{i + 1}"></i>{esc(r.label)}</span>' for i, r in enumerate(view.repos[:MAX_SERIES])]
    if len(view.repos) > MAX_SERIES:
        keys.append('<span class="key"><i class="sw other"></i>Other</span>')
    return f'<p class="legend">{"".join(keys)}</p>'


def _weekly_table(view: ReportView) -> str:
    head = "".join(f"<th>{esc(l)}</th>" for l in view.week_labels)
    rows = []
    for repo in view.repos:
        cells = "".join(f'<td class="num">{c}</td>' for c in repo.weekly)
        rows.append(f"<tr><th scope=\"row\">{esc(repo.label)}</th>{cells}<td class=\"num\">{repo.total}</td></tr>")
    return (
        "<details><summary>表で見る</summary>"
        f'<table class="weekly-table"><thead><tr><th>repo</th>{head}<th>total</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></details>"
    )


def _items_table(view: ReportView) -> str:
    rows = []
    for item in view.all_items():
        pr = item.item.pr
        rows.append(
            "<tr>"
            f"<td>{esc(item.repo.id.split('/', 1)[1] if '/' in item.repo.id else item.repo.id)}</td>"
            f'<td><a href="#{key_to_html_id(item.key)}">{esc(item.item.branch)}</a></td>'
            f"<td>{esc(item.ref)}</td>"
            f'<td><span class="state {_STATE_CLASS[item.state]}">{esc(STATE_SYMBOL[item.state])} {esc(item.state.value)}</span></td>'
            f"<td>{esc(item.period_text)}</td>"
            f'<td class="num">{len(item.item.commits)}</td>'
            f'<td class="num">+{item.item.additions} -{item.item.deletions}</td>'
            f'<td class="num">{"" if pr is None else pr.comment_count}</td>'
            f"<td>{'' if pr is None or not pr.review_decision else esc(pr.review_decision)}</td>"
            f"<td>{'' if item.development is None else esc(item.development)}</td>"
            "</tr>"
        )
    return (
        '<table class="items"><thead><tr><th>repo</th><th>branch</th><th>ref</th><th>state</th>'
        "<th>period</th><th>commits</th><th>+/-</th><th>comments</th><th>review</th><th>開発</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _detail_section(item: ItemView) -> str:
    meta: list[str] = [
        f"<dt>repo</dt><dd>{esc(item.repo.id)}</dd>",
        f"<dt>sources</dt><dd>{esc(', '.join(item.item.sources))}</dd>",
        f"<dt>head</dt><dd><code>{esc(item.item.head_sha[:12])}</code></dd>",
    ]
    if item.item.ahead is not None and item.item.behind is not None:
        meta.append(f"<dt>ahead / behind</dt><dd>{item.item.ahead} / {item.item.behind}</dd>")
    pr = item.item.pr
    if pr is not None:
        meta.append(f"<dt>title</dt><dd>{esc(pr.title)}</dd>")
        meta.append(f"<dt>comments</dt><dd>{pr.comment_count}</dd>")
        if pr.review_decision:
            meta.append(f"<dt>review</dt><dd>{esc(pr.review_decision)}</dd>")
        if pr.closing_issues:
            meta.append(f"<dt>closes</dt><dd>{esc(', '.join(f'#{n}' for n in pr.closing_issues))}</dd>")
    types = item.item.extract.commit_types
    if types:
        ordered = sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))
        meta.append(f"<dt>commit types</dt><dd>{esc(', '.join(f'{k} {v}' for k, v in ordered))}</dd>")
    if item.item.extract.top_paths:
        meta.append(f"<dt>paths</dt><dd>{esc(', '.join(item.item.extract.top_paths))}</dd>")

    summary = ""
    if item.development:
        summary += f'<p class="summary"><b>開発</b> {esc(item.development)}</p>'
    if item.discussion:
        summary += f'<p class="summary"><b>議論</b> {esc(item.discussion)}</p>'
    if item.summary is not None and item.summary.generated_by:
        summary += f'<p class="muted">summary by {esc(item.summary.generated_by)}</p>'

    history = ""
    if len(item.item.history) > 1:
        rows = "".join(
            f'<tr><td>{esc(h.date.isoformat())}</td><td class="num">{h.ahead}</td><td class="num">{h.behind}</td></tr>'
            for h in item.item.history
        )
        history = (
            "<details><summary>ahead / behind の推移</summary>"
            f'<table class="history"><thead><tr><th>week</th><th>ahead</th><th>behind</th></tr></thead><tbody>{rows}</tbody></table></details>'
        )

    commits = "".join(
        f'<li><code>{esc(c.sha[:7])}</code> {esc(c.date.isoformat())} {esc(c.subject)} '
        f'<span class="muted">+{c.additions} -{c.deletions}{"" if c.pushed else " (unpushed)"}</span></li>'
        for c in item.item.commits
    )
    return (
        f'<section class="item" id="{key_to_html_id(item.key)}">'
        f"<h3><span class=\"state {_STATE_CLASS[item.state]}\">{esc(STATE_SYMBOL[item.state])}</span> "
        f"{esc(item.item.branch)} <span class=\"muted\">{esc(item.ref)} {esc(item.state.value)} {esc(item.period_text)} {esc(item.stats_text)}</span></h3>"
        f"<dl>{''.join(meta)}</dl>{summary}{history}<details><summary>commits ({len(item.item.commits)})</summary><ul>{commits}</ul></details>"
        "</section>"
    )


_CSS: Final = """
:root {
  color-scheme: light dark;
  --surface: #fcfcfb; --page: #f9f9f7; --ink: #0b0b0b; --ink-2: #52514e; --muted: #898781;
  --grid: #e1e0d9; --axis: #c3c2b7; --border: rgba(11,11,11,0.10);
  --merged: #2a78d6; --open: #1baf7a; --closed: #eb6834; --branch: #898781; --local: #898781;
  --s1: #2a78d6; --s2: #eb6834; --s3: #1baf7a; --s4: #eda100; --s5: #e87ba4; --s6: #008300; --s7: #4a3aa7; --s8: #e34948;
  --other: #c3c2b7; --target: #fff3c4;
}
@media (prefers-color-scheme: dark) {
  :root {
    --surface: #1a1a19; --page: #0d0d0d; --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
    --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
    --merged: #3987e5; --open: #199e70; --closed: #d95926; --branch: #898781; --local: #898781;
    --s1: #3987e5; --s2: #d95926; --s3: #199e70; --s4: #c98500; --s5: #d55181; --s6: #008300; --s7: #9085e9; --s8: #e66767;
    --other: #383835; --target: #3a3200;
  }
}
html { background: var(--page); color: var(--ink); font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
body { margin: 0 auto; max-width: 1040px; padding: 16px 20px 48px; }
h1 { font-size: 20px; margin: 0 0 4px; }
h2 { font-size: 16px; margin: 28px 0 8px; }
h3 { font-size: 14px; margin: 0 0 6px; }
.muted { color: var(--muted); }
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 6px 0; color: var(--ink-2); font-size: 12px; }
.key i { display: inline-block; width: 14px; height: 8px; margin-right: 6px; border-radius: 0 3px 3px 0; vertical-align: middle; background: var(--muted); }
.key.merged i { background: var(--merged); } .key.open i { background: var(--open); } .key.closed i { background: var(--closed); }
.key.branch i { background: var(--branch); } .key.local i { background: transparent; border: 1.5px dashed var(--local); box-sizing: border-box; }
.key i.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ink-2); }
.key i.dot.unpushed { background: var(--surface); border: 2px solid var(--ink-2); box-sizing: border-box; }
.key i.sw { border-radius: 2px; } .sw.s1{background:var(--s1)} .sw.s2{background:var(--s2)} .sw.s3{background:var(--s3)} .sw.s4{background:var(--s4)}
.sw.s5{background:var(--s5)} .sw.s6{background:var(--s6)} .sw.s7{background:var(--s7)} .sw.s8{background:var(--s8)} .sw.other{background:var(--other)}
figure { margin: 12px 0; padding: 8px 0 4px; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; }
figcaption { padding: 0 12px 4px; font-weight: 600; }
svg { display: block; width: 100%; height: auto; font: 12px system-ui, -apple-system, "Segoe UI", sans-serif; }
.grid { stroke: var(--grid); stroke-width: 1; }
.axis { fill: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
.lane .lane-bg { fill: transparent; }
.lane:hover .lane-bg, .lane:focus .lane-bg { fill: var(--grid); }
.lane { outline: none; }
.branch { fill: var(--ink); } .ref { fill: var(--ink-2); font-variant-numeric: tabular-nums; }
.marker { fill: var(--ink-2); font-weight: 700; } .headline { fill: var(--ink-2); }
.lane .bar { fill: var(--branch); }
.lane.merged .bar { fill: var(--merged); } .lane.open .bar { fill: var(--open); } .lane.closed .bar { fill: var(--closed); }
.lane.local .bar { fill: none; stroke: var(--local); stroke-width: 1.5; stroke-dasharray: 4 3; }
.idle { stroke: var(--axis); stroke-width: 1; stroke-dasharray: 2 4; }
.commit { fill: var(--ink-2); stroke: var(--surface); stroke-width: 1.5; }
.commit.unpushed { fill: var(--surface); stroke: var(--ink-2); stroke-width: 2; }
.weekly .seg.s1{fill:var(--s1)} .weekly .seg.s2{fill:var(--s2)} .weekly .seg.s3{fill:var(--s3)} .weekly .seg.s4{fill:var(--s4)}
.weekly .seg.s5{fill:var(--s5)} .weekly .seg.s6{fill:var(--s6)} .weekly .seg.s7{fill:var(--s7)} .weekly .seg.s8{fill:var(--s8)} .weekly .seg.other{fill:var(--other)}
.weekly .seg:hover { opacity: 0.8; }
.value { fill: var(--ink-2); font-size: 11px; font-variant-numeric: tabular-nums; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td { text-align: left; padding: 4px 8px; border-bottom: 1px solid var(--grid); vertical-align: top; }
th { color: var(--ink-2); font-weight: 600; }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.state { white-space: nowrap; } .state::before { content: ""; display: inline-block; width: 8px; height: 8px; margin-right: 6px; border-radius: 2px; background: var(--branch); }
.state.merged::before { background: var(--merged); } .state.open::before { background: var(--open); } .state.closed::before { background: var(--closed); }
.state.local::before { background: transparent; border: 1.5px dashed var(--local); box-sizing: border-box; }
.item { margin: 12px 0; padding: 10px 12px; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; }
.item:target { background: var(--target); }
.item dl { display: grid; grid-template-columns: max-content 1fr; gap: 2px 12px; margin: 6px 0; font-size: 13px; }
.item dt { color: var(--muted); } .item dd { margin: 0; }
.summary { margin: 6px 0; } .summary b { color: var(--ink-2); margin-right: 6px; }
details summary { cursor: pointer; color: var(--ink-2); font-size: 13px; }
code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }
ul { margin: 6px 0; padding-left: 20px; }
a { color: inherit; }
"""


def render_html(view: ReportView) -> str:
    scale = _TimeScale(view.range.start, view.range.days)
    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="ja">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(view.title)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<header>",
        f"<h1>dev-trend <span class=\"muted\">{esc(view.scope)}</span></h1>",
        f'<p class="muted">{esc(view.range.start.isoformat())} .. {esc(view.range.end.isoformat())}'
        f" · generated {esc(view.report.generated_at.strftime('%Y-%m-%d %H:%M UTC'))}</p>",
        _legend_html(view),
        "</header>",
        "<h2>branches and pull requests</h2>",
    ]
    for repo in view.repos:
        if not repo.items:
            continue
        parts.append(f"<figure><figcaption>{esc(repo.label)}</figcaption>{_swimlane_svg(view, repo, scale)}</figure>")

    parts.append("<h2>weekly commits</h2>")
    parts.append(f"<figure>{_series_legend(view)}{_weekly_svg(view)}</figure>")
    parts.append(_weekly_table(view))

    parts.append("<h2>items</h2>")
    parts.append(_items_table(view))

    parts.append("<h2>details</h2>")
    parts.extend(_detail_section(item) for item in view.all_items())
    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts) + "\n"
