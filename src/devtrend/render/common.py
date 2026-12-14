"""3 形式の renderer が共有する前処理。

並び順、表示用ラベル、抽出要約の文字列化をここで一度決め、形式ごとの差を
エスケープと記号の違いに限定する。
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from devtrend.model import Commit, DateRange, Item, Repo, Report, State
from devtrend.summary import Summary
from devtrend.timeline import clamp, short_date, week_label, weeks_in

# 制御文字は出力を崩すため空白に置き換える。改行も 1 行表示のため同様に扱う。
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]+")

# 項目の状態を文字でも区別する。色だけに依存しないための記号 (docs/spec.md)。
STATE_SYMBOL: Mapping[State, str] = {
    State.MERGED: "M",
    State.OPEN: ">",
    State.CLOSED: "X",
    State.BRANCH: ".",
    State.LOCAL: "L",
}

STATE_LABEL: Mapping[State, str] = {
    State.MERGED: "merged",
    State.OPEN: "open",
    State.CLOSED: "closed",
    State.BRANCH: "branch",
    State.LOCAL: "local",
}


def sanitize_text(text: str) -> str:
    """1 行に収め、制御文字を除く。エスケープは形式ごとに別途行う。"""
    return " ".join(_CONTROL.sub(" ", text).split())


def count_text(count: int, singular: str, plural: str | None = None) -> str:
    """件数と単位。英語の単位語は 1 件のときだけ単数形にする。"""
    unit = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {unit}"


@dataclass(frozen=True)
class Person:
    """レポートに出す関係者。

    `is_login` が真のものは GitHub アカウントの login、偽のものは Git の author 名である。
    author 名は login と同じ形でも別人のアカウントを指しうるため、`@` を付けずリンクもしない。
    """

    name: str
    is_login: bool

    @property
    def label(self) -> str:
        return f"@{self.name}" if self.is_login else self.name


def commit_author(commit: Commit) -> Person | None:
    if not commit.author:
        return None
    name = sanitize_text(commit.author)
    return Person(name, commit.author_is_login) if name else None


def display_width(text: str) -> int:
    """端末上の表示幅。東アジアの全角文字を 2 として数える。"""
    width = 0
    for char in text:
        width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return width


def truncate_to_width(text: str, width: int, ellipsis: str = "…") -> str:
    if display_width(text) <= width:
        return text
    limit = width - display_width(ellipsis)
    result = []
    used = 0
    for char in text:
        char_width = display_width(char)
        if used + char_width > limit:
            break
        result.append(char)
        used += char_width
    return "".join(result) + ellipsis


def pad_to_width(text: str, width: int) -> str:
    return text + " " * max(0, width - display_width(text))


@dataclass(frozen=True)
class ItemView:
    repo: Repo
    item: Item
    period: DateRange
    summary: Summary | None

    @property
    def key(self) -> str:
        return self.item.key

    @property
    def state(self) -> State:
        return self.item.state

    @property
    def ref(self) -> str:
        """`#12`。PR のない項目は `-` とし、種別は state で示す。"""
        return "-" if self.item.pr is None else f"#{self.item.pr.number}"

    @property
    def ref_word(self) -> str:
        """`#` と `:` を使えない Mermaid 向けの参照表記。PR のない項目は空。"""
        return "" if self.item.pr is None else f"PR{self.item.pr.number}"

    @property
    def period_text(self) -> str:
        return f"{short_date(self.item.start)} .. {short_date(self.item.end)}"

    @property
    def stats_text(self) -> str:
        text = f"{count_text(len(self.item.commits), 'commit')}  +{self.item.additions} -{self.item.deletions}"
        if self.item.unpushed_count:
            text += f"  ({self.item.unpushed_count} unpushed)"
        return text

    @property
    def extract_text(self) -> str:
        parts: list[str] = []
        types = self.item.extract.commit_types
        if types:
            ordered = sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))
            parts.append("types: " + ", ".join(f"{name} {count}" for name, count in ordered))
        if self.item.extract.top_paths:
            parts.append("paths: " + ", ".join(sanitize_text(p) for p in self.item.extract.top_paths))
        if self.item.pr is not None:
            parts.append(f"comments {self.item.pr.comment_count}")
            if self.item.pr.review_decision:
                parts.append(f"review {sanitize_text(self.item.pr.review_decision)}")
        if self.item.ahead is not None and self.item.behind is not None:
            parts.append(f"ahead {self.item.ahead} / behind {self.item.behind}")
        return " | ".join(parts)

    @property
    def title(self) -> str | None:
        return None if self.item.pr is None else sanitize_text(self.item.pr.title)

    @property
    def development(self) -> str | None:
        return None if self.summary is None else sanitize_text(self.summary.development)

    @property
    def discussion(self) -> str | None:
        if self.summary is None or self.summary.discussion is None:
            return None
        return sanitize_text(self.summary.discussion)

    @property
    def authors(self) -> tuple[Person, ...]:
        """PR 作成者とコミット作成者を出現順・重複なしで並べる。

        login と author 名は表記が同じでも同一人物と確認できないため、別の関係者として扱う。
        """
        seen: list[Person] = []
        if self.item.pr is not None and self.item.pr.author:
            name = sanitize_text(self.item.pr.author)
            if name:
                seen.append(Person(name, True))
        for commit in self.item.commits:
            person = commit_author(commit)
            if person is not None and person not in seen:
                seen.append(person)
        return tuple(seen)

    @property
    def participants(self) -> tuple[Person, ...]:
        """レビューおよびコメントを行った関係者を重複なしで並べる (PR 作成者自身は除く)。いずれも login。"""
        if self.item.pr is None:
            return ()
        pr_author = sanitize_text(self.item.pr.author) if self.item.pr.author else None
        seen: list[Person] = []
        for raw in (*self.item.pr.reviewers, *self.item.pr.commenters):
            name = sanitize_text(raw)
            person = Person(name, True)
            if name and name != pr_author and person not in seen:
                seen.append(person)
        return tuple(seen)

    @property
    def people(self) -> tuple[Person, ...]:
        """作成・コミット・レビュー・コメントに関与した全関係者。"""
        seen = list(self.authors)
        for name in self.participants:
            if name not in seen:
                seen.append(name)
        return tuple(seen)


@dataclass(frozen=True)
class RepoView:
    repo: Repo
    label: str
    items: tuple[ItemView, ...]
    weekly: tuple[int, ...]

    @property
    def total(self) -> int:
        return sum(self.weekly)


@dataclass(frozen=True)
class ReportView:
    report: Report
    scope: str
    weeks: tuple[date, ...]
    repos: tuple[RepoView, ...]

    @property
    def range(self) -> DateRange:
        return self.report.range

    @property
    def title(self) -> str:
        return f"dev-trend  {self.scope}  {self.range.start.isoformat()} .. {self.range.end.isoformat()}"

    @property
    def week_labels(self) -> tuple[str, ...]:
        return tuple(week_label(week) for week in self.weeks)

    def all_items(self) -> list[ItemView]:
        return [item for repo in self.repos for item in repo.items]

    def all_people(self) -> list[tuple[Person, int]]:
        """レポート全体に登場する関係者と関与項目数を、項目数の降順・名前順で返す。"""
        counts: dict[Person, int] = {}
        for item in self.all_items():
            for person in item.people:
                counts[person] = counts.get(person, 0) + 1
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].name.lower(), kv[0].name, not kv[0].is_login))

    @staticmethod
    def build(report: Report, summaries: Mapping[str, Summary]) -> ReportView:
        owners = sorted({repo.owner for repo in report.repos})
        single_owner = len(owners) == 1
        scope = f"{owners[0]}/*" if single_owner else ", ".join(f"{o}/*" for o in owners) or "-"
        weeks = tuple(weeks_in(report.range))

        repos: list[RepoView] = []
        for repo in report.repos:
            counts = {w.week: w.count for w in repo.weekly_commits}
            items: list[ItemView] = []
            for item in repo.items:
                period = clamp(item.period, report.range)
                if period is None:
                    continue
                items.append(ItemView(repo=repo, item=item, period=period, summary=summaries.get(item.key)))
            items.sort(key=lambda v: (v.item.start, v.item.end, v.item.key))
            repos.append(
                RepoView(
                    repo=repo,
                    label=repo.id.split("/", 1)[1] if single_owner else repo.id,
                    items=tuple(items),
                    weekly=tuple(counts.get(week, 0) for week in weeks),
                )
            )
        return ReportView(report=report, scope=scope, weeks=weeks, repos=tuple(repos))
