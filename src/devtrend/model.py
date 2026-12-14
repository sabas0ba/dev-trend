"""正規化 JSON のデータモデル。

docs/spec.md の「正規化 JSON」に対応する。collector が生成し、prepare と render が読む。
外部から読み込む JSON は信頼せず、型と値域を検証してからデータクラスに変換する。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Final

from devtrend.keys import KeyError_, validate_key

SCHEMA_VERSION: Final = 1

# 40 桁の小文字 16 進数。省略形は突き合わせに使えないため受け付けない。
_SHA_LENGTH: Final = 40


class ModelError(ValueError):
    """正規化 JSON が仕様に適合しない場合に送出する。`path` は JSON 内の位置を示す。"""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path


class State(str, Enum):
    MERGED = "merged"
    OPEN = "open"
    CLOSED = "closed"
    BRANCH = "branch"
    LOCAL = "local"

    @property
    def has_pr(self) -> bool:
        return self in (State.MERGED, State.OPEN, State.CLOSED)


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"期間の終了 {self.end} が開始 {self.start} より前")

    @property
    def days(self) -> int:
        """両端を含む日数。"""
        return (self.end - self.start).days + 1

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end

    def overlaps(self, other: DateRange) -> bool:
        return self.start <= other.end and other.start <= self.end


@dataclass(frozen=True)
class Commit:
    sha: str
    date: date
    subject: str
    additions: int
    deletions: int
    pushed: bool = True
    author: str | None = None
    # author が GitHub アカウントの login かどうか。紐づけの無いコミットとローカル clone 由来の
    # コミットは Git の author 名であり、login と同じ形の名前でも別人のアカウントを指しうる。
    author_is_login: bool = False


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    created_at: datetime
    merged_at: datetime | None = None
    closed_at: datetime | None = None
    review_decision: str | None = None
    comment_count: int = 0
    closing_issues: tuple[int, ...] = ()
    # 本文とコメント類の最終更新時刻。input_hash の材料にする。
    updated_at: datetime | None = None
    author: str | None = None
    reviewers: tuple[str, ...] = ()
    commenters: tuple[str, ...] = ()


@dataclass(frozen=True)
class Comment:
    """PR に付いた議論の 1 件。kind は issue (PR 本体のコメント)、review (行コメント)、review_summary。"""

    kind: str
    author: str
    created_at: datetime
    body: str
    state: str | None = None


@dataclass(frozen=True)
class LinkedIssue:
    number: int
    title: str
    body: str


@dataclass(frozen=True)
class Discussion:
    """prepare がコンテキストに載せる議論の本文。render は参照しない。"""

    body: str = ""
    comments: tuple[Comment, ...] = ()
    issues: tuple[LinkedIssue, ...] = ()


@dataclass(frozen=True)
class Extract:
    """ツールが決定的に生成する抽出要約。文章要約がなくてもレポートを成立させる。"""

    commit_types: Mapping[str, int] = field(default_factory=dict)
    top_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class AheadBehind:
    """スナップショットから復元した ahead / behind の推移の 1 点。"""

    date: date
    ahead: int
    behind: int


@dataclass(frozen=True)
class Item:
    key: str
    branch: str
    sources: tuple[str, ...]
    state: State
    start: date
    end: date
    head_sha: str
    commits: tuple[Commit, ...]
    input_hash: str
    ahead: int | None = None
    behind: int | None = None
    pr: PullRequest | None = None
    extract: Extract = field(default_factory=Extract)
    discussion: Discussion | None = None
    # スナップショット蓄積が有効なときだけ入る。古い順。
    history: tuple[AheadBehind, ...] = ()

    @property
    def period(self) -> DateRange:
        return DateRange(self.start, self.end)

    @property
    def additions(self) -> int:
        return sum(commit.additions for commit in self.commits)

    @property
    def deletions(self) -> int:
        return sum(commit.deletions for commit in self.commits)

    @property
    def unpushed_count(self) -> int:
        return sum(1 for commit in self.commits if not commit.pushed)


@dataclass(frozen=True)
class WeeklyCount:
    week: date
    count: int


@dataclass(frozen=True)
class Repo:
    id: str
    default_branch: str
    weekly_commits: tuple[WeeklyCount, ...]
    items: tuple[Item, ...]

    @property
    def owner(self) -> str:
        return self.id.split("/", 1)[0]


@dataclass(frozen=True)
class Report:
    generated_at: datetime
    range: DateRange
    repos: tuple[Repo, ...]
    schema_version: int = SCHEMA_VERSION

    def items(self) -> list[tuple[Repo, Item]]:
        return [(repo, item) for repo in self.repos for item in repo.items]

    def find_item(self, key: str) -> Item | None:
        for _repo, item in self.items():
            if item.key == key:
                return item
        return None


# --- 読み込み (検証付き) ---------------------------------------------------------


def _expect_mapping(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ModelError(path, "object が必要")
    return value


def _expect_list(value: Any, path: str) -> Sequence[Any]:
    if not isinstance(value, list):
        raise ModelError(path, "array が必要")
    return value


def _get(data: Mapping[str, Any], key: str, path: str, *, required: bool = True) -> Any:
    if key not in data:
        if required:
            raise ModelError(f"{path}.{key}", "必須フィールドがない")
        return None
    return data[key]


def _expect_str(value: Any, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ModelError(path, "string が必要")
    if not value and not allow_empty:
        raise ModelError(path, "空文字列は不可")
    return value


def _expect_int(value: Any, path: str, *, minimum: int = 0) -> int:
    # bool は int の subclass であるため明示的に除外する。
    if isinstance(value, bool) or not isinstance(value, int):
        raise ModelError(path, "integer が必要")
    if value < minimum:
        raise ModelError(path, f"{minimum} 以上が必要")
    return value


def _expect_bool(value: Any, path: str) -> bool:
    if not isinstance(value, bool):
        raise ModelError(path, "boolean が必要")
    return value


def _expect_date(value: Any, path: str) -> date:
    text = _expect_str(value, path)
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise ModelError(path, f"YYYY-MM-DD 形式が必要: {text!r}") from error


def _expect_datetime(value: Any, path: str) -> datetime:
    text = _expect_str(value, path)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise ModelError(path, f"ISO 8601 形式が必要: {text!r}") from error
    if parsed.tzinfo is None:
        raise ModelError(path, "時刻には時間帯が必要")
    return parsed.astimezone(timezone.utc)


def _expect_sha(value: Any, path: str) -> str:
    text = _expect_str(value, path)
    if len(text) != _SHA_LENGTH or any(c not in "0123456789abcdef" for c in text):
        raise ModelError(path, "40 桁の小文字 16 進数が必要")
    return text


def _expect_str_list(value: Any, path: str) -> tuple[str, ...]:
    return tuple(_expect_str(v, f"{path}[{i}]") for i, v in enumerate(_expect_list(value, path)))


def _commit_from_dict(data: Any, path: str) -> Commit:
    mapping = _expect_mapping(data, path)
    pushed = _get(mapping, "pushed", path, required=False)
    author = _get(mapping, "author", path, required=False)
    # 未記載は login と確認できないものとして扱う。この区別が無い旧版のデータでは、
    # 誤ったプロフィールへのリンクよりリンクの欠落を選ぶ。
    author_is_login = _get(mapping, "author_is_login", path, required=False)
    return Commit(
        sha=_expect_sha(_get(mapping, "sha", path), f"{path}.sha"),
        date=_expect_date(_get(mapping, "date", path), f"{path}.date"),
        subject=_expect_str(_get(mapping, "subject", path), f"{path}.subject", allow_empty=True),
        additions=_expect_int(_get(mapping, "additions", path), f"{path}.additions"),
        deletions=_expect_int(_get(mapping, "deletions", path), f"{path}.deletions"),
        pushed=True if pushed is None else _expect_bool(pushed, f"{path}.pushed"),
        author=None if author is None else _expect_str(author, f"{path}.author"),
        author_is_login=False
        if author is None or author_is_login is None
        else _expect_bool(author_is_login, f"{path}.author_is_login"),
    )


def _pr_from_dict(data: Any, path: str) -> PullRequest:
    mapping = _expect_mapping(data, path)

    def optional_datetime(key: str) -> datetime | None:
        value = _get(mapping, key, path, required=False)
        return None if value is None else _expect_datetime(value, f"{path}.{key}")

    review = _get(mapping, "review_decision", path, required=False)
    comment_count = _get(mapping, "comment_count", path, required=False)
    closing = _get(mapping, "closing_issues", path, required=False)
    author = _get(mapping, "author", path, required=False)
    reviewers = _get(mapping, "reviewers", path, required=False)
    commenters = _get(mapping, "commenters", path, required=False)
    return PullRequest(
        updated_at=optional_datetime("updated_at"),
        number=_expect_int(_get(mapping, "number", path), f"{path}.number", minimum=1),
        title=_expect_str(_get(mapping, "title", path), f"{path}.title", allow_empty=True),
        created_at=_expect_datetime(_get(mapping, "created_at", path), f"{path}.created_at"),
        merged_at=optional_datetime("merged_at"),
        closed_at=optional_datetime("closed_at"),
        review_decision=None if review is None else _expect_str(review, f"{path}.review_decision"),
        comment_count=0 if comment_count is None else _expect_int(comment_count, f"{path}.comment_count"),
        closing_issues=()
        if closing is None
        else tuple(
            _expect_int(v, f"{path}.closing_issues[{i}]", minimum=1)
            for i, v in enumerate(_expect_list(closing, f"{path}.closing_issues"))
        ),
        author=None if author is None else _expect_str(author, f"{path}.author"),
        reviewers=() if reviewers is None else _expect_str_list(reviewers, f"{path}.reviewers"),
        commenters=() if commenters is None else _expect_str_list(commenters, f"{path}.commenters"),
    )


def _discussion_from_dict(data: Any, path: str) -> Discussion | None:
    if data is None:
        return None
    mapping = _expect_mapping(data, path)
    body = _get(mapping, "body", path, required=False)
    comments: list[Comment] = []
    for i, entry in enumerate(_expect_list(_get(mapping, "comments", path, required=False) or [], f"{path}.comments")):
        entry_path = f"{path}.comments[{i}]"
        entry_map = _expect_mapping(entry, entry_path)
        state = _get(entry_map, "state", entry_path, required=False)
        comments.append(
            Comment(
                kind=_expect_str(_get(entry_map, "kind", entry_path), f"{entry_path}.kind"),
                author=_expect_str(_get(entry_map, "author", entry_path), f"{entry_path}.author", allow_empty=True),
                created_at=_expect_datetime(_get(entry_map, "created_at", entry_path), f"{entry_path}.created_at"),
                body=_expect_str(_get(entry_map, "body", entry_path), f"{entry_path}.body", allow_empty=True),
                state=None if state is None else _expect_str(state, f"{entry_path}.state"),
            )
        )
    issues: list[LinkedIssue] = []
    for i, entry in enumerate(_expect_list(_get(mapping, "issues", path, required=False) or [], f"{path}.issues")):
        entry_path = f"{path}.issues[{i}]"
        entry_map = _expect_mapping(entry, entry_path)
        issues.append(
            LinkedIssue(
                number=_expect_int(_get(entry_map, "number", entry_path), f"{entry_path}.number", minimum=1),
                title=_expect_str(_get(entry_map, "title", entry_path), f"{entry_path}.title", allow_empty=True),
                body=_expect_str(_get(entry_map, "body", entry_path), f"{entry_path}.body", allow_empty=True),
            )
        )
    return Discussion(
        body="" if body is None else _expect_str(body, f"{path}.body", allow_empty=True),
        comments=tuple(comments),
        issues=tuple(issues),
    )


def _history_from_dict(data: Any, path: str) -> tuple[AheadBehind, ...]:
    if data is None:
        return ()
    points: list[AheadBehind] = []
    for i, entry in enumerate(_expect_list(data, path)):
        entry_path = f"{path}[{i}]"
        entry_map = _expect_mapping(entry, entry_path)
        points.append(
            AheadBehind(
                date=_expect_date(_get(entry_map, "date", entry_path), f"{entry_path}.date"),
                ahead=_expect_int(_get(entry_map, "ahead", entry_path), f"{entry_path}.ahead"),
                behind=_expect_int(_get(entry_map, "behind", entry_path), f"{entry_path}.behind"),
            )
        )
    return tuple(points)


def _extract_from_dict(data: Any, path: str) -> Extract:
    if data is None:
        return Extract()
    mapping = _expect_mapping(data, path)
    types_raw = _get(mapping, "commit_types", path, required=False)
    paths_raw = _get(mapping, "top_paths", path, required=False)
    commit_types: dict[str, int] = {}
    if types_raw is not None:
        for name, count in _expect_mapping(types_raw, f"{path}.commit_types").items():
            commit_types[_expect_str(name, f"{path}.commit_types")] = _expect_int(
                count, f"{path}.commit_types.{name}"
            )
    return Extract(
        commit_types=commit_types,
        top_paths=() if paths_raw is None else _expect_str_list(paths_raw, f"{path}.top_paths"),
    )


def _item_from_dict(data: Any, path: str) -> Item:
    mapping = _expect_mapping(data, path)
    state_raw = _expect_str(_get(mapping, "state", path), f"{path}.state")
    try:
        state = State(state_raw)
    except ValueError as error:
        choices = ", ".join(s.value for s in State)
        raise ModelError(f"{path}.state", f"未知の状態 {state_raw!r} (選択肢: {choices})") from error

    start = _expect_date(_get(mapping, "start", path), f"{path}.start")
    end = _expect_date(_get(mapping, "end", path), f"{path}.end")
    if end < start:
        raise ModelError(f"{path}.end", f"終了 {end} が開始 {start} より前")

    pr_raw = _get(mapping, "pr", path, required=False)
    if state.has_pr and pr_raw is None:
        raise ModelError(f"{path}.pr", f"状態 {state.value} には pr が必要")

    def optional_int(key: str) -> int | None:
        value = _get(mapping, key, path, required=False)
        return None if value is None else _expect_int(value, f"{path}.{key}")

    commits = tuple(
        _commit_from_dict(c, f"{path}.commits[{i}]")
        for i, c in enumerate(_expect_list(_get(mapping, "commits", path), f"{path}.commits"))
    )
    # key はファイル名と HTML の id に変換するため、読み込み時に変換規則への適合を確かめる。
    key = _expect_str(_get(mapping, "key", path), f"{path}.key")
    try:
        validate_key(key)
    except KeyError_ as error:
        raise ModelError(f"{path}.key", str(error)) from error
    return Item(
        key=key,
        branch=_expect_str(_get(mapping, "branch", path), f"{path}.branch"),
        sources=_expect_str_list(_get(mapping, "sources", path), f"{path}.sources"),
        state=state,
        start=start,
        end=end,
        head_sha=_expect_sha(_get(mapping, "head_sha", path), f"{path}.head_sha"),
        commits=commits,
        input_hash=_expect_str(_get(mapping, "input_hash", path), f"{path}.input_hash"),
        ahead=optional_int("ahead"),
        behind=optional_int("behind"),
        pr=None if pr_raw is None else _pr_from_dict(pr_raw, f"{path}.pr"),
        extract=_extract_from_dict(_get(mapping, "extract", path, required=False), f"{path}.extract"),
        discussion=_discussion_from_dict(_get(mapping, "discussion", path, required=False), f"{path}.discussion"),
        history=_history_from_dict(_get(mapping, "history", path, required=False), f"{path}.history"),
    )


def _repo_from_dict(data: Any, path: str) -> Repo:
    mapping = _expect_mapping(data, path)
    repo_id = _expect_str(_get(mapping, "id", path), f"{path}.id")
    if repo_id.count("/") != 1 or repo_id.startswith("/") or repo_id.endswith("/"):
        raise ModelError(f"{path}.id", f"owner/name 形式が必要: {repo_id!r}")

    weekly: list[WeeklyCount] = []
    seen_weeks: set[date] = set()
    for i, entry in enumerate(_expect_list(_get(mapping, "weekly_commits", path), f"{path}.weekly_commits")):
        entry_path = f"{path}.weekly_commits[{i}]"
        entry_map = _expect_mapping(entry, entry_path)
        week = _expect_date(_get(entry_map, "week", entry_path), f"{entry_path}.week")
        if week.weekday() != 0:
            raise ModelError(f"{entry_path}.week", f"週の開始は月曜日が必要: {week}")
        # 同じ週が重複すると描画側で片方が黙って失われるため、ここで拒否する。
        if week in seen_weeks:
            raise ModelError(f"{entry_path}.week", f"重複した週: {week}")
        seen_weeks.add(week)
        weekly.append(WeeklyCount(week=week, count=_expect_int(_get(entry_map, "count", entry_path), f"{entry_path}.count")))

    items = tuple(
        _item_from_dict(entry, f"{path}.items[{i}]")
        for i, entry in enumerate(_expect_list(_get(mapping, "items", path), f"{path}.items"))
    )
    return Repo(
        id=repo_id,
        default_branch=_expect_str(_get(mapping, "default_branch", path), f"{path}.default_branch"),
        weekly_commits=tuple(weekly),
        items=items,
    )


def report_from_dict(data: Any) -> Report:
    root = _expect_mapping(data, "$")
    version = _expect_int(_get(root, "schema_version", "$"), "$.schema_version")
    if version != SCHEMA_VERSION:
        raise ModelError("$.schema_version", f"対応する版は {SCHEMA_VERSION} のみ: {version}")

    range_map = _expect_mapping(_get(root, "range", "$"), "$.range")
    try:
        report_range = DateRange(
            start=_expect_date(_get(range_map, "start", "$.range"), "$.range.start"),
            end=_expect_date(_get(range_map, "end", "$.range"), "$.range.end"),
        )
    except ValueError as error:
        raise ModelError("$.range", str(error)) from error

    repos = tuple(
        _repo_from_dict(entry, f"$.repos[{i}]")
        for i, entry in enumerate(_expect_list(_get(root, "repos", "$"), "$.repos"))
    )

    seen: dict[str, str] = {}
    for i, repo in enumerate(repos):
        if repo.id in seen:
            raise ModelError(f"$.repos[{i}].id", f"重複したリポジトリ: {repo.id}")
        seen[repo.id] = repo.id
    keys: set[str] = set()
    for repo, item in [(r, it) for r in repos for it in r.items]:
        if item.key in keys:
            raise ModelError("$.repos[].items[].key", f"重複した key: {item.key}")
        keys.add(item.key)

    return Report(
        schema_version=version,
        generated_at=_expect_datetime(_get(root, "generated_at", "$"), "$.generated_at"),
        range=report_range,
        repos=repos,
    )


def load_report(path: Path) -> Report:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ModelError("$", f"JSON の解析に失敗: {error}") from error
    return report_from_dict(data)


# --- 書き出し -----------------------------------------------------------------


def _datetime_to_str(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def report_to_dict(report: Report) -> dict[str, Any]:
    """JSON 化できる dict にする。`json.dumps(sort_keys=True)` で正準化できる並びにする。"""

    def pr_dict(pr: PullRequest) -> dict[str, Any]:
        data: dict[str, Any] = {
            "number": pr.number,
            "title": pr.title,
            "created_at": _datetime_to_str(pr.created_at),
            "merged_at": None if pr.merged_at is None else _datetime_to_str(pr.merged_at),
            "closed_at": None if pr.closed_at is None else _datetime_to_str(pr.closed_at),
            "review_decision": pr.review_decision,
            "comment_count": pr.comment_count,
            "closing_issues": list(pr.closing_issues),
        }
        if pr.updated_at is not None:
            data["updated_at"] = _datetime_to_str(pr.updated_at)
        if pr.author is not None:
            data["author"] = pr.author
        if pr.reviewers:
            data["reviewers"] = list(pr.reviewers)
        if pr.commenters:
            data["commenters"] = list(pr.commenters)
        return data

    def discussion_dict(discussion: Discussion) -> dict[str, Any]:
        return {
            "body": discussion.body,
            "comments": [
                {
                    "kind": c.kind,
                    "author": c.author,
                    "created_at": _datetime_to_str(c.created_at),
                    "body": c.body,
                    **({} if c.state is None else {"state": c.state}),
                }
                for c in discussion.comments
            ],
            "issues": [{"number": i.number, "title": i.title, "body": i.body} for i in discussion.issues],
        }

    def item_dict(item: Item) -> dict[str, Any]:
        data: dict[str, Any] = {
            "key": item.key,
            "branch": item.branch,
            "sources": list(item.sources),
            "state": item.state.value,
            "start": item.start.isoformat(),
            "end": item.end.isoformat(),
            "head_sha": item.head_sha,
            "commits": [
                {
                    "sha": c.sha,
                    "date": c.date.isoformat(),
                    "subject": c.subject,
                    "additions": c.additions,
                    "deletions": c.deletions,
                    "pushed": c.pushed,
                    **({} if c.author is None else {"author": c.author, "author_is_login": c.author_is_login}),
                }
                for c in item.commits
            ],
            "ahead": item.ahead,
            "behind": item.behind,
            "pr": None if item.pr is None else pr_dict(item.pr),
            "extract": {
                "commit_types": dict(item.extract.commit_types),
                "top_paths": list(item.extract.top_paths),
            },
            "input_hash": item.input_hash,
        }
        # 任意フィールドは無いときに書かず、render だけに必要な JSON を小さく保つ。
        if item.discussion is not None:
            data["discussion"] = discussion_dict(item.discussion)
        if item.history:
            data["history"] = [{"date": h.date.isoformat(), "ahead": h.ahead, "behind": h.behind} for h in item.history]
        return data

    return {
        "schema_version": report.schema_version,
        "generated_at": _datetime_to_str(report.generated_at),
        "range": {"start": report.range.start.isoformat(), "end": report.range.end.isoformat()},
        "repos": [
            {
                "id": repo.id,
                "default_branch": repo.default_branch,
                "weekly_commits": [{"week": w.week.isoformat(), "count": w.count} for w in repo.weekly_commits],
                "items": [item_dict(item) for item in repo.items],
            }
            for repo in report.repos
        ],
    }


def dump_report(report: Report) -> str:
    return json.dumps(report_to_dict(report), ensure_ascii=False, indent=2, sort_keys=False) + "\n"
