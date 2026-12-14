"""HTML 形式。単一ファイル、外部依存なし、inline SVG と inline ES module で描画する。

要約結果とリポジトリ由来の文字列は信頼せず、HTML へは `html.escape`、埋め込み JSON へは
`<` / `>` / `&` / 行区切り文字を Unicode エスケープした上で出力する。
色は状態と系列の識別に使うが、記号と表で同じ情報を読めるようにする (色のみに依存しない)。
配色は明暗双方で検証済みの値を CSS 変数に置き、`prefers-color-scheme` で切り替える。
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Final

from devtrend.keys import key_to_html_id
from devtrend.model import Commit, State
from devtrend.render.common import (
    STATE_SYMBOL,
    ItemView,
    Person,
    RepoView,
    ReportView,
    commit_author,
    count_text,
    sanitize_text,
)
from devtrend.render.html_client import CLIENT_JS, CSS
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

# 期間選択ブラシ内のスパークバー寸法。
BRUSH_HEIGHT: Final = 32

# 系列 (リポジトリ) に割り当てる色の数。超えた分は "Other" に畳む。
MAX_SERIES: Final = 8

# 生成元ツールの公開 URL。レポート単体から生成元を辿れるようにする。
TOOL_REPO_URL: Final = "https://github.com/sabas0ba/dev-trend"

_GITHUB_SEGMENT_RE: Final = re.compile(r"^[A-Za-z0-9_.-]+$")
_GITHUB_LOGIN_RE: Final = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")
_HEX40_RE: Final = re.compile(r"^[0-9a-f]{40}$")

_STATE_CLASS: Final[Mapping[State, str]] = {
    State.MERGED: "merged",
    State.OPEN: "open",
    State.CLOSED: "closed",
    State.BRANCH: "branch",
    State.LOCAL: "local",
}

_PRESET_CANDIDATES: Final[tuple[tuple[int, str], ...]] = (
    (7, "1週"),
    (14, "2週"),
    (28, "4週"),
    (56, "8週"),
    (91, "13週"),
    (182, "26週"),
)


def esc(text: str) -> str:
    return html.escape(sanitize_text(text), quote=True)


def _safe_json(data: Any) -> str:
    """`<script type="application/json">` 内でタグ終端や HTML コメントが成立しない JSON にする。"""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def github_owner_url(owner: str) -> str | None:
    """正当な GitHub オーナー名に対してのみ URL を返す。`local` 擬似オーナーは除外する。"""
    if owner == "local" or owner in (".", "..") or not _GITHUB_SEGMENT_RE.match(owner):
        return None
    return f"https://github.com/{owner}"


def github_repo_url(repo_id: str) -> str | None:
    if repo_id.count("/") != 1:
        return None
    owner, name = repo_id.split("/", 1)
    owner_url = github_owner_url(owner)
    if owner_url is None or name in (".", "..") or not _GITHUB_SEGMENT_RE.match(name):
        return None
    return f"{owner_url}/{name}"


def github_pr_url(repo_id: str, pr_number: int) -> str | None:
    base = github_repo_url(repo_id)
    return None if base is None or pr_number < 1 else f"{base}/pull/{pr_number}"


def github_issue_url(repo_id: str, issue_number: int) -> str | None:
    base = github_repo_url(repo_id)
    return None if base is None or issue_number < 1 else f"{base}/issues/{issue_number}"


def github_commit_url(repo_id: str, sha: str, *, pushed: bool) -> str | None:
    base = github_repo_url(repo_id)
    if base is None or not pushed or not _HEX40_RE.match(sha):
        return None
    return f"{base}/commit/{sha}"


def github_branch_url(repo_id: str, branch: str, sources: Sequence[str], state: State) -> str | None:
    base = github_repo_url(repo_id)
    if base is None or "github" not in sources or state != State.BRANCH:
        return None
    encoded = urllib.parse.quote(branch, safe="/")
    if not encoded or encoded.startswith("/") or "/../" in f"/{encoded}/" or "/./" in f"/{encoded}/":
        return None
    return f"{base}/tree/{encoded}"


def github_user_url(person: Person, repo_id: str) -> str | None:
    """GitHub 上のリポジトリに紐づく正当な login にのみプロフィール URL を返す。

    Git の author 名は login と同じ形でも別人のアカウントを指しうるため、リンクしない。
    """
    if not person.is_login or github_repo_url(repo_id) is None or person.name == "ghost":
        return None
    if not _GITHUB_LOGIN_RE.match(person.name):
        return None
    return f"https://github.com/{person.name}"


def _person_html(person: Person, repo_id: str) -> str:
    return _ext_link(github_user_url(person, repo_id), esc(person.label))


def _author_suffix(commit: Commit, sep: str) -> str:
    person = commit_author(commit)
    return "" if person is None else f"{sep}{person.label}"


def _ext_link(url: str | None, inner_html: str, *, cls: str = "ext-link", title: str | None = None) -> str:
    if url is None:
        return inner_html
    title_attr = "" if title is None else f' title="{esc(title)}"'
    return f'<a class="{cls}" href="{esc(url)}" target="_blank" rel="noopener noreferrer"{title_attr}>{inner_html}</a>'


def _scope_html(view: ReportView) -> str:
    owners = sorted({repo.repo.owner for repo in view.repos})
    if not owners:
        return esc(view.scope)
    parts = [_ext_link(github_owner_url(owner), f"{esc(owner)}/*") for owner in owners]
    return ", ".join(parts)


def _series_class(repo_index: int) -> str:
    return f"s{repo_index + 1}" if repo_index < MAX_SERIES else "other"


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


def _group_commits_by_day(item: ItemView) -> list[tuple[date, list[Commit]]]:
    grouped: dict[date, list[Commit]] = {}
    for commit in item.item.commits:
        if item.period.start <= commit.date <= item.period.end:
            grouped.setdefault(commit.date, []).append(commit)
    return sorted(grouped.items(), key=lambda kv: kv[0])


def _commit_day_tooltip(day: date, commits: Sequence[Commit]) -> str:
    if len(commits) == 1:
        c = commits[0]
        author = _author_suffix(c, "  ")
        suffix = "" if c.pushed else " (unpushed)"
        return f"{day.isoformat()}  {c.sha[:7]}{author}  {c.subject}  +{c.additions} -{c.deletions}{suffix}"
    parts = [
        f"{c.sha[:7]}"
        + _author_suffix(c, " ")
        + f" {c.subject} (+{c.additions} -{c.deletions})"
        for c in commits[:5]
    ]
    if len(commits) > 5:
        parts.append(f"+{len(commits) - 5} more")
    return f"{day.isoformat()} ({count_text(len(commits), 'commit')}): " + " / ".join(parts)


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
        by_text = f"  by {', '.join(a.label for a in item.authors)}" if item.authors else ""
        tooltip = f"{item.item.branch} {item.ref}  {item.state.value}{by_text}  {item.period_text}  {item.stats_text}"
        out.append(
            f'<a href="#{key_to_html_id(item.key)}" class="lane {state_class}" data-item-key="{esc(item.key)}">'
        )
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

        for day, day_commits in _group_commits_by_day(item):
            has_unpushed = any(not c.pushed for c in day_commits)
            cls = "commit unpushed" if has_unpushed else "commit"
            radius = DOT_RADIUS if len(day_commits) == 1 else DOT_RADIUS + 1.2
            cx = _fmt(scale.center(day))
            cy = _fmt(mid)
            out.append(
                f'<g class="commit-node" data-item-key="{esc(item.key)}" data-date="{day.isoformat()}">'
                f"<title>{esc(_commit_day_tooltip(day, day_commits))}</title>"
                f'<circle class="commit-hit" cx="{cx}" cy="{cy}" r="8"/>'
                f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{_fmt(radius)}"/></g>'
            )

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
        monday = view.weeks[week_index]
        week_range = f"{monday.isoformat()} .. {(monday + timedelta(days=6)).isoformat()}"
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
                f'width="{_fmt(bar_w)}" height="{_fmt(draw_h)}" '
                f'data-week="{esc(label)}" data-week-range="{esc(week_range)}" '
                f'data-series="{esc(name)}" data-count="{value}" data-total="{totals[week_index]}">'
                f"<title>{esc(f'{label} {name}: {value}')}</title></rect>"
            )
            stack_bottom = y_top
        if totals[week_index]:
            out.append(
                f'<text class="value" x="{_fmt(cx)}" y="{_fmt(y_of(totals[week_index]) - 4)}" '
                f'text-anchor="middle">{totals[week_index]}</text>'
            )
    out.append("</svg>")
    return "\n".join(out)


def _brush_spark_svg(view: ReportView) -> str:
    """期間選択ブラシの背景に置く日別コミット密度のミニグラフ。"""
    days = view.range.days
    daily = [0] * days
    for item in view.all_items():
        for commit in item.item.commits:
            offset = (commit.date - view.range.start).days
            if 0 <= offset < days:
                daily[offset] += 1
    peak = max(daily, default=0)
    col_w = WIDTH / max(1, days)
    out = [f'<svg viewBox="0 0 {WIDTH} {BRUSH_HEIGHT}" preserveAspectRatio="none" aria-hidden="true">']
    for monday in view.weeks:
        if monday <= view.range.start:
            continue
        x = (monday - view.range.start).days * col_w
        out.append(f'<line class="spark-week" x1="{_fmt(x)}" y1="0" x2="{_fmt(x)}" y2="{BRUSH_HEIGHT}"/>')
    if peak > 0:
        bar_w = max(1.0, col_w - 0.8)
        for index, count in enumerate(daily):
            if count <= 0:
                continue
            h = max(3.0, (count / peak) * (BRUSH_HEIGHT - 6))
            x = index * col_w
            y = BRUSH_HEIGHT - h
            out.append(f'<rect class="spark-bar" x="{_fmt(x)}" y="{_fmt(y)}" width="{_fmt(bar_w)}" height="{_fmt(h)}"/>')
    out.append("</svg>")
    return "".join(out)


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
    keys = [
        f'<span class="key"><i class="sw s{i + 1}"></i>{_ext_link(github_repo_url(r.repo.id), esc(r.label))}</span>'
        for i, r in enumerate(view.repos[:MAX_SERIES])
    ]
    if len(view.repos) > MAX_SERIES:
        keys.append('<span class="key"><i class="sw other"></i>Other</span>')
    return f'<p class="legend">{"".join(keys)}</p>'


def _controls_html(view: ReportView) -> str:
    all_items = view.all_items()
    active_repos = sum(1 for r in view.repos if r.items)
    people = view.all_people()
    user_select = ""
    if people:
        options = [f'<option value="">関係者: すべて ({len(people)})</option>']
        options.extend(
            f'<option value="{esc(person.label)}">{esc(person.label)} ({count})</option>'
            for person, count in people
        )
        user_select = (
            f'<select id="dt-user" class="user-select" aria-label="関係者で絞り込み">{"".join(options)}</select>'
        )
    total_days = view.range.days
    presets = [
        f'<button type="button" class="chip" data-days="{days}">{label}</button>'
        for days, label in _PRESET_CANDIDATES
        if days + 3 < total_days
    ]
    presets.append('<button type="button" class="chip is-active" data-days="all">全期間</button>')
    start_iso = esc(view.range.start.isoformat())
    end_iso = esc(view.range.end.isoformat())
    return (
        '<section class="controls" aria-label="表示の絞り込みと期間">'
        '<div class="controls-row">'
        '<div class="search-box">'
        '<input type="search" id="dt-search" placeholder="検索: repo, branch, PR, user, commit, path, 要約… (/)" '
        'aria-label="内容を検索" autocomplete="off">'
        "</div>"
        f"{user_select}"
        '<div class="state-filters" id="dt-states" role="group" aria-label="状態で絞り込み">'
        '<button type="button" class="chip is-active" data-state="all" aria-pressed="true">All</button>'
        '<button type="button" class="chip" data-state="merged" aria-pressed="false"><i class="sw-state merged"></i>M merged</button>'
        '<button type="button" class="chip" data-state="open" aria-pressed="false"><i class="sw-state open"></i>&gt; open</button>'
        '<button type="button" class="chip" data-state="closed" aria-pressed="false"><i class="sw-state closed"></i>X closed</button>'
        '<button type="button" class="chip" data-state="branch" aria-pressed="false"><i class="sw-state branch"></i>. branch</button>'
        '<button type="button" class="chip" data-state="local" aria-pressed="false"><i class="sw-state local"></i>L local</button>'
        "</div>"
        '<div class="controls-status">'
        f'<span id="dt-count" class="muted">{len(all_items)} / {count_text(len(all_items), "item")} ({count_text(active_repos, "repo")})</span>'
        '<button type="button" id="dt-reset" class="btn-small" hidden>リセット</button>'
        "</div>"
        "</div>"
        '<div class="controls-row">'
        f'<div class="range-presets" id="dt-presets" role="group" aria-label="表示期間のプリセット">{"".join(presets)}</div>'
        '<div class="range-inputs">'
        '<button type="button" id="dt-prev" class="btn-step" disabled title="1週間前へ移動 (Shift+クリックで期間幅分移動)" aria-label="前の期間へ">◀</button>'
        f'<input type="date" id="dt-since" value="{start_iso}" min="{start_iso}" max="{end_iso}" aria-label="開始日">'
        '<span class="muted">..</span>'
        f'<input type="date" id="dt-until" value="{end_iso}" min="{start_iso}" max="{end_iso}" aria-label="終了日">'
        '<button type="button" id="dt-next" class="btn-step" disabled title="1週間後へ移動 (Shift+クリックで期間幅分移動)" aria-label="次の期間へ">▶</button>'
        "</div>"
        "</div>"
        '<div class="brush" id="dt-brush" title="ドラッグで表示期間を選択・移動 (ダブルクリックで全期間)">'
        f"{_brush_spark_svg(view)}"
        '<div class="brush-shade brush-shade-left" id="dt-shade-l" style="width:0%"></div>'
        '<div class="brush-shade brush-shade-right" id="dt-shade-r" style="width:0%"></div>'
        '<div class="brush-window" id="dt-brush-win" style="left:0%;width:100%">'
        '<button type="button" class="brush-handle brush-handle-w" id="dt-handle-w" aria-label="開始日を調整"></button>'
        '<button type="button" class="brush-handle brush-handle-e" id="dt-handle-e" aria-label="終了日を調整"></button>'
        "</div>"
        "</div>"
        "</section>"
    )


def _repo_summary_html(repo: RepoView, repo_index: int) -> str:
    repo_url = github_repo_url(repo.repo.id)
    pill = (
        ""
        if repo_url is None
        else f'<a class="gh-pill" href="{esc(repo_url)}" target="_blank" rel="noopener noreferrer" '
        f'title="{esc(repo.repo.id)} を GitHub で開く">GitHub ↗</a>'
    )
    sw = f'<i class="repo-sw sw {_series_class(repo_index)}"></i>' if repo_index >= 0 else ""
    return (
        '<summary class="repo-summary">'
        f'<span class="repo-title"><span class="chevron" aria-hidden="true"></span>{sw}'
        f'<span class="repo-name">{esc(repo.label)}</span>'
        f'<span class="repo-meta muted" data-role="count">{count_text(len(repo.items), "item")}</span></span>'
        f"{pill}</summary>"
    )


def _weekly_table(view: ReportView) -> str:
    head = "".join(f"<th>{esc(l)}</th>" for l in view.week_labels)
    rows = []
    for repo in view.repos:
        cells = "".join(f'<td class="num">{c}</td>' for c in repo.weekly)
        repo_link = _ext_link(github_repo_url(repo.repo.id), esc(repo.label))
        rows.append(f'<tr><th scope="row">{repo_link}</th>{cells}<td class="num">{repo.total}</td></tr>')
    return (
        "<details><summary>表で見る</summary>"
        '<div class="table-wrap"><table class="weekly-table">'
        f'<thead id="dt-weekly-thead"><tr><th>repo</th>{head}<th>total</th></tr></thead>'
        f'<tbody id="dt-weekly-tbody">{"".join(rows)}</tbody></table></div></details>'
    )


def _people_cell_html(item: ItemView) -> str:
    repo_id = item.repo.id
    authors_html = ", ".join(_person_html(a, repo_id) for a in item.authors)
    part_html = ", ".join(_person_html(p, repo_id) for p in item.participants)
    if authors_html and part_html:
        return f'{authors_html} <span class="muted">rev: {part_html}</span>'
    if authors_html:
        return authors_html
    if part_html:
        return f'<span class="muted">rev: {part_html}</span>'
    return ""


def _items_table(view: ReportView) -> str:
    rows = []
    for item in view.all_items():
        pr = item.item.pr
        repo_short = item.repo.id.split("/", 1)[1] if "/" in item.repo.id else item.repo.id
        repo_cell = _ext_link(github_repo_url(item.repo.id), esc(repo_short))
        pr_url = None if pr is None else github_pr_url(item.repo.id, pr.number)
        ref_cell = _ext_link(pr_url, esc(item.ref))
        rows.append(
            f'<tr data-item-key="{esc(item.key)}">'
            f'<td data-col="repo">{repo_cell}</td>'
            f'<td data-col="branch"><a href="#{key_to_html_id(item.key)}">{esc(item.item.branch)}</a></td>'
            f'<td data-col="ref">{ref_cell}</td>'
            f'<td data-col="state"><span class="state {_STATE_CLASS[item.state]}">{esc(STATE_SYMBOL[item.state])} {esc(item.state.value)}</span></td>'
            f'<td data-col="people">{_people_cell_html(item)}</td>'
            f'<td data-col="period">{esc(item.period_text)}</td>'
            # 狭い画面のカード表示では CSS が data-unit を単位として後置する。
            f'<td data-col="commits" class="num" data-unit="{"commit" if len(item.item.commits) == 1 else "commits"}">'
            f"{len(item.item.commits)}</td>"
            f'<td data-col="diff" class="num">+{item.item.additions} -{item.item.deletions}</td>'
            f'<td data-col="comments" class="num">{"" if pr is None else pr.comment_count}</td>'
            f'<td data-col="review">{"" if pr is None or not pr.review_decision else esc(pr.review_decision)}</td>'
            f'<td data-col="summary">{"" if item.development is None else esc(item.development)}</td>'
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table class="items"><thead><tr><th>repo</th><th>branch</th><th>ref</th><th>state</th>'
        "<th>people</th><th>period</th><th>commits</th><th>+/-</th><th>comments</th><th>review</th><th>開発</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _detail_section(item: ItemView) -> str:
    repo_id = item.repo.id
    repo_url = github_repo_url(repo_id)
    branch_url = github_branch_url(repo_id, item.item.branch, item.item.sources, item.state)
    pushed_head = ("github" in item.item.sources and item.item.unpushed_count == 0) or any(
        c.sha == item.item.head_sha and c.pushed for c in item.item.commits
    )
    head_url = github_commit_url(repo_id, item.item.head_sha, pushed=pushed_head)

    meta: list[str] = [
        f"<dt>repo</dt><dd>{_ext_link(repo_url, esc(repo_id))}</dd>",
        f"<dt>sources</dt><dd>{esc(', '.join(item.item.sources))}</dd>",
        f"<dt>head</dt><dd>{_ext_link(head_url, f'<code>{esc(item.item.head_sha[:12])}</code>')}</dd>",
    ]
    if item.authors:
        meta.append(f"<dt>authors</dt><dd>{', '.join(_person_html(a, repo_id) for a in item.authors)}</dd>")
    if item.participants:
        meta.append(
            f"<dt>review / comment</dt><dd>{', '.join(_person_html(p, repo_id) for p in item.participants)}</dd>"
        )
    if item.item.ahead is not None and item.item.behind is not None:
        meta.append(f"<dt>ahead / behind</dt><dd>{item.item.ahead} / {item.item.behind}</dd>")
    pr = item.item.pr
    pr_url = None if pr is None else github_pr_url(repo_id, pr.number)
    if pr is not None:
        meta.append(f"<dt>title</dt><dd>{_ext_link(pr_url, esc(pr.title))}</dd>")
        meta.append(f"<dt>comments</dt><dd>{pr.comment_count}</dd>")
        if pr.review_decision:
            meta.append(f"<dt>review</dt><dd>{esc(pr.review_decision)}</dd>")
        if pr.closing_issues:
            issue_links = ", ".join(
                _ext_link(github_issue_url(repo_id, n), f"#{n}") for n in pr.closing_issues
            )
            meta.append(f"<dt>closes</dt><dd>{issue_links}</dd>")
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

    commit_items: list[str] = []
    for c in item.item.commits:
        c_url = github_commit_url(repo_id, c.sha, pushed=c.pushed)
        sha_html = _ext_link(c_url, f"<code>{esc(c.sha[:7])}</code>")
        person = commit_author(c)
        author_html = "" if person is None else f" {_person_html(person, repo_id)}"
        commit_items.append(
            f"<li>{sha_html} {esc(c.date.isoformat())}{author_html} {esc(c.subject)} "
            f'<span class="muted">+{c.additions} -{c.deletions}{"" if c.pushed else " (unpushed)"}</span></li>'
        )
    commits = "".join(commit_items)

    branch_heading = _ext_link(branch_url, esc(item.item.branch))
    ref_heading = _ext_link(pr_url, esc(item.ref))
    return (
        f'<section class="item" id="{key_to_html_id(item.key)}" data-item-key="{esc(item.key)}">'
        f'<h3><span class="state {_STATE_CLASS[item.state]}">{esc(STATE_SYMBOL[item.state])}</span> '
        f'{branch_heading} <span class="muted">{ref_heading} {esc(item.state.value)} {esc(item.period_text)} {esc(item.stats_text)}</span></h3>'
        f"<dl>{''.join(meta)}</dl>{summary}{history}"
        f'<details class="item-commits"><summary>commits ({len(item.item.commits)})</summary><ul>{commits}</ul></details>'
        "</section>"
    )


def _build_search_text(repo: RepoView, item: ItemView) -> str:
    parts: list[str] = [
        repo.repo.id,
        repo.label,
        item.item.branch,
        item.ref,
        item.state.value,
        item.item.head_sha[:12],
    ]
    pr = item.item.pr
    if pr is not None:
        parts.append(pr.title)
        if pr.review_decision:
            parts.append(pr.review_decision)
        parts.extend(f"#{n}" for n in pr.closing_issues)
    if item.development:
        parts.append(item.development)
    if item.discussion:
        parts.append(item.discussion)
    parts.extend(item.item.extract.top_paths)
    parts.extend(item.item.extract.commit_types.keys())
    for person in item.people:
        parts.append(person.label)
    for commit in item.item.commits:
        parts.append(commit.sha[:12])
        parts.append(commit.subject)
    return sanitize_text(" ".join(parts)).lower()


def _client_payload(view: ReportView) -> dict[str, Any]:
    repos_payload: list[dict[str, Any]] = []
    for repo_view in view.repos:
        repo = repo_view.repo
        weekly_map = {w.week.isoformat(): w.count for w in repo.weekly_commits}
        items_payload: list[dict[str, Any]] = []
        for item in repo_view.items:
            pr = item.item.pr
            pr_url = None if pr is None else github_pr_url(repo.id, pr.number)
            items_payload.append(
                {
                    "key": item.key,
                    "htmlId": key_to_html_id(item.key),
                    "branch": sanitize_text(item.item.branch),
                    "ref": item.ref,
                    "prUrl": pr_url,
                    "prTitle": item.title,
                    "state": _STATE_CLASS[item.state],
                    "symbol": STATE_SYMBOL[item.state],
                    "hasPr": item.state.has_pr,
                    "start": item.item.start.isoformat(),
                    "end": item.item.end.isoformat(),
                    "additions": item.item.additions,
                    "deletions": item.item.deletions,
                    "unpushedCount": item.item.unpushed_count,
                    "ahead": item.item.ahead,
                    "behind": item.item.behind,
                    "authors": [p.label for p in item.authors],
                    "participants": [p.label for p in item.participants],
                    "people": [p.label for p in item.people],
                    "development": item.development,
                    "discussion": item.discussion,
                    "extractText": item.extract_text,
                    "searchText": _build_search_text(repo_view, item),
                    "commits": [
                        {
                            "sha": c.sha[:7],
                            "url": github_commit_url(repo.id, c.sha, pushed=c.pushed),
                            "date": c.date.isoformat(),
                            "subject": sanitize_text(c.subject),
                            "additions": c.additions,
                            "deletions": c.deletions,
                            "pushed": c.pushed,
                            "author": None if (person := commit_author(c)) is None else person.label,
                        }
                        for c in item.item.commits
                    ],
                }
            )
        repos_payload.append(
            {
                "id": sanitize_text(repo.id),
                "label": sanitize_text(repo_view.label),
                "url": github_repo_url(repo.id),
                "weekly": weekly_map,
                "items": items_payload,
            }
        )
    return {
        "range": {"start": view.range.start.isoformat(), "end": view.range.end.isoformat()},
        "repos": repos_payload,
    }


def render_html(view: ReportView) -> str:
    scale = _TimeScale(view.range.start, view.range.days)
    has_items = bool(view.all_items())
    empty_attr = " hidden" if has_items else ""

    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="ja">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(view.title)}</title>",
        f"<style>{CSS}</style>",
        "</head>",
        "<body>",
        "<header>",
        '<div class="header-top">',
        f'<h1><a class="brand-link" href="{TOOL_REPO_URL}" target="_blank" rel="noopener noreferrer">dev-trend</a> '
        f'<span class="muted">{_scope_html(view)}</span></h1>',
        f'<a class="gh-pill" href="{TOOL_REPO_URL}" target="_blank" rel="noopener noreferrer">Generated by sabas0ba/dev-trend ↗</a>',
        "</div>",
        f'<p class="muted meta-line"><span id="dt-range-label">{esc(view.range.start.isoformat())} .. {esc(view.range.end.isoformat())}</span>'
        f" · generated {esc(view.report.generated_at.strftime('%Y-%m-%d %H:%M UTC'))}</p>",
        _legend_html(view),
        "</header>",
        _controls_html(view),
        '<div class="section-head">'
        "<h2>branches and pull requests</h2>"
        '<div class="section-actions">'
        '<button type="button" class="btn-small" data-collapse-target="lanes" data-collapse-action="expand">すべて展開</button>'
        '<button type="button" class="btn-small" data-collapse-target="lanes" data-collapse-action="collapse">すべて折りたたむ</button>'
        "</div></div>",
        '<div id="dt-lanes-list">',
    ]
    for repo_index, repo in enumerate(view.repos):
        if not repo.items:
            continue
        parts.append(
            f'<details class="repo-card" open data-repo="{esc(repo.repo.id)}">'
            f"{_repo_summary_html(repo, repo_index)}"
            f'<div class="repo-body">{_swimlane_svg(view, repo, scale)}</div>'
            "</details>"
        )
    parts.append("</div>")
    parts.append(f'<p id="dt-lanes-empty" class="empty-msg muted"{empty_attr}>条件に一致する項目はありません。</p>')

    parts.append('<div class="section-head"><h2>weekly commits</h2></div>')
    parts.append(f'<figure>{_series_legend(view)}<div id="dt-weekly-svg-wrap">{_weekly_svg(view)}</div></figure>')
    parts.append(_weekly_table(view))

    parts.append('<div class="section-head"><h2>items</h2></div>')
    parts.append(_items_table(view))
    parts.append(f'<p id="dt-items-empty" class="empty-msg muted"{empty_attr}>条件に一致する項目はありません。</p>')

    parts.append(
        '<div class="section-head">'
        "<h2>details</h2>"
        '<div class="section-actions">'
        '<button type="button" class="btn-small" data-collapse-target="details" data-collapse-action="expand">すべて展開</button>'
        '<button type="button" class="btn-small" data-collapse-target="details" data-collapse-action="collapse">すべて折りたたむ</button>'
        "</div></div>"
    )
    parts.append('<div id="dt-details-list">')
    for repo_index, repo in enumerate(view.repos):
        if not repo.items:
            continue
        detail_cards = "\n".join(_detail_section(item) for item in repo.items)
        parts.append(
            f'<details class="repo-card repo-details-group" open data-repo="{esc(repo.repo.id)}">'
            f"{_repo_summary_html(repo, repo_index)}"
            f'<div class="repo-details-body">\n{detail_cards}\n</div>'
            "</details>"
        )
    parts.append("</div>")
    parts.append(f'<p id="dt-details-empty" class="empty-msg muted"{empty_attr}>条件に一致する項目はありません。</p>')

    parts.append(
        '<footer class="report-footer">'
        f"<span>{esc(view.scope)} · {esc(view.range.start.isoformat())} .. {esc(view.range.end.isoformat())}</span>"
        f'<span>Generated by <a class="ext-link" href="{TOOL_REPO_URL}" target="_blank" rel="noopener noreferrer">sabas0ba/dev-trend</a></span>'
        "</footer>"
    )
    parts.append('<div id="dt-tooltip" class="dt-tooltip" role="tooltip" hidden></div>')
    parts.append(f'<script type="application/json" id="devtrend-data">{_safe_json(_client_payload(view))}</script>')
    parts.append(f'<script type="module">{CLIENT_JS}</script>')
    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts) + "\n"
