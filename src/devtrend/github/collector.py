"""GitHub API から正規化 JSON の Repo を組み立てる。

API の応答は信頼せず、必要なフィールドだけを型を確かめて取り出す。1 回の実行で同じコミットを
二度取得しないよう、コミット詳細は collector 内で cache する。
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Final

from devtrend.extract import build_extract
from devtrend.github.client import API_ROOT, GitHubClient, GitHubError, next_page_url
from devtrend.hashing import compute_input_hash
from devtrend.model import (
    Comment,
    Commit,
    DateRange,
    Discussion,
    Item,
    LinkedIssue,
    PullRequest,
    Repo,
    State,
    WeeklyCount,
)
from devtrend.timeline import week_start

# PR 本文から紐づく Issue 番号を読む。GitHub の closing keyword と同じ語を対象にする。
_CLOSING_KEYWORD: Final = re.compile(
    r"\b(?:close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved)\s*:?\s+#(\d+)", re.IGNORECASE
)

# branch 名を key の要素に符号化する。`-` を escape 文字とし、`-` 自体は `--`、それ以外の
# key に使えない文字は UTF-8 の各バイトを `-XX` にする。単射なので別名の branch が衝突しない。
_KEY_PLAIN: Final = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._")


class CollectError(RuntimeError):
    pass


@dataclass(frozen=True)
class CollectOptions:
    range: DateRange
    language: str = "ja"
    include_forks: bool = False


@dataclass
class _CommitDetail:
    additions: int
    deletions: int
    files: tuple[tuple[str, int], ...]
    author: str | None = None
    author_is_login: bool = False


@dataclass
class _Context:
    client: GitHubClient
    owner: str
    name: str
    options: CollectOptions
    warnings: list[str]
    excluded_keys: set[str]
    details: dict[str, _CommitDetail] = field(default_factory=dict)

    @property
    def repo_path(self) -> str:
        return f"/repos/{self.owner}/{self.name}"

    @property
    def repo_id(self) -> str:
        return f"{self.owner}/{self.name}"


# --- 応答の読み取り ------------------------------------------------------------


def _str(data: Mapping[str, Any], key: str, default: str | None = None) -> str:
    value = data.get(key)
    if isinstance(value, str):
        return value
    if default is not None:
        return default
    raise CollectError(f"応答に文字列の {key} がない")


def _int(data: Mapping[str, Any], key: str, default: int | None = None) -> int:
    value = data.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if default is not None:
        return default
    raise CollectError(f"応答に整数の {key} がない")


def _mapping(data: Any, what: str) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise CollectError(f"{what} の応答が object でない")
    return data


def _datetime(text: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise CollectError(f"時刻の形式が不正: {text!r}") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _optional_datetime(data: Mapping[str, Any], key: str) -> datetime | None:
    value = data.get(key)
    return _datetime(value) if isinstance(value, str) and value else None


def _login(data: Any) -> str:
    if isinstance(data, Mapping) and isinstance(data.get("login"), str):
        return data["login"]
    return "ghost"


def _optional_login(data: Any) -> str | None:
    if isinstance(data, Mapping) and isinstance(data.get("login"), str) and data["login"].strip():
        return data["login"].strip()
    return None


def _commit_author(data: Mapping[str, Any], inner_author: Mapping[str, Any]) -> tuple[str | None, bool]:
    """作成者と、それが login かどうか。

    GitHub アカウントの login を優先し、紐づけが無いコミットは Git の author 名を使う。Git の author 名は
    login と同じ形 (1 語の英数字など) でも同名の別アカウントを指しうるため、login かどうかを併せて返す。
    """
    login = _optional_login(data.get("author"))
    if login is not None:
        return login, True
    name = inner_author.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip(), False
    return None, False


def branch_key_segment(branch: str) -> str:
    """branch 名から key の末尾要素を作る。`feat/x` は `branch-feat-2Fx`、`feat-x` は `branch-feat--x`。"""
    encoded: list[str] = []
    for char in branch:
        if char in _KEY_PLAIN:
            encoded.append(char)
        elif char == "-":
            encoded.append("--")
        else:
            encoded.extend(f"-{byte:02X}" for byte in char.encode("utf-8"))
    return "branch-" + "".join(encoded)


def _ref_path(ref: str) -> str:
    """branch 名を URL のパスに埋め込む。`/` は compare の記法として残し、それ以外を符号化する。"""
    return urllib.parse.quote(ref, safe="/")


def _paged_object(ctx: _Context, path: str, list_key: str) -> tuple[Mapping[str, Any], list[Any]]:
    """object を返すが一部の配列だけが paging される endpoint (compare、commit) を最後まで読む。"""
    url: str | None = f"{API_ROOT}{path}?per_page=100"
    first: Mapping[str, Any] | None = None
    items: list[Any] = []
    while url:
        body, headers = ctx.client.get_url(url)
        data = _mapping(body, path)
        if first is None:
            first = data
        items.extend(data.get(list_key) or [])
        url = next_page_url(url, headers.get("Link"))
    assert first is not None
    return first, items


def _compare(ctx: _Context, base: str, head: str) -> tuple[Mapping[str, Any], list[Any]] | None:
    try:
        return _paged_object(ctx, f"{ctx.repo_path}/compare/{_ref_path(base)}...{_ref_path(head)}", "commits")
    except GitHubError as error:
        # 404 だけでは参照の削除や権限不足と区別できないため、API の理由も限定する。
        if error.status == 404 and error.message.startswith("No common ancestor between "):
            return None
        raise


def parse_closing_issues(body: str) -> tuple[int, ...]:
    seen: list[int] = []
    for match in _CLOSING_KEYWORD.finditer(body):
        number = int(match.group(1))
        if number not in seen:
            seen.append(number)
    return tuple(seen)


# --- 取得 ----------------------------------------------------------------------


def list_owner_repos(client: GitHubClient, owner: str, include_forks: bool = False) -> list[str]:
    """owner (ユーザまたは organization) の public リポジトリ。archive 済みと fork は既定で除く。"""
    repos: list[str] = []
    for entry in client.paginate(f"/users/{owner}/repos", {"type": "owner", "sort": "full_name"}):
        data = _mapping(entry, "repos")
        if data.get("private") or data.get("archived") or data.get("disabled"):
            continue
        if data.get("fork") and not include_forks:
            continue
        repos.append(_str(data, "full_name"))
    return repos


def _commit_detail(ctx: _Context, sha: str) -> _CommitDetail:
    if sha not in ctx.details:
        # 変更ファイルが 300 を超えるコミットは files だけが page 分割される。
        data, raw_files = _paged_object(ctx, f"{ctx.repo_path}/commits/{sha}", "files")
        stats = data.get("stats") if isinstance(data.get("stats"), Mapping) else {}
        inner = data.get("commit") if isinstance(data.get("commit"), Mapping) else {}
        inner_author = inner.get("author") if isinstance(inner.get("author"), Mapping) else {}
        files: list[tuple[str, int]] = []
        for entry in raw_files:
            if isinstance(entry, Mapping) and isinstance(entry.get("filename"), str):
                files.append((entry["filename"], _int(entry, "changes", 0)))
        author, author_is_login = _commit_author(data, inner_author)
        ctx.details[sha] = _CommitDetail(
            additions=_int(stats, "additions", 0),
            deletions=_int(stats, "deletions", 0),
            files=tuple(files),
            author=author,
            author_is_login=author_is_login,
        )
    return ctx.details[sha]


@dataclass(frozen=True)
class _RawCommit:
    sha: str
    date: date
    subject: str
    author: str | None = None
    author_is_login: bool = False


def _raw_commits(entries: Iterable[Any]) -> list[_RawCommit]:
    """一覧応答から日付、件名、作成者を読む。詳細 (stats) は期間の判定後に取得する。"""
    commits: list[_RawCommit] = []
    for entry in entries:
        data = _mapping(entry, "commits")
        inner = _mapping(data.get("commit"), "commit")
        author = inner.get("author") if isinstance(inner.get("author"), Mapping) else {}
        name, is_login = _commit_author(data, author)
        commits.append(
            _RawCommit(
                sha=_str(data, "sha"),
                date=_datetime(_str(author, "date")).date(),
                subject=_str(inner, "message", "").split("\n", 1)[0],
                author=name,
                author_is_login=is_login,
            )
        )
    commits.sort(key=lambda c: (c.date, c.sha))
    return commits


def _commits_with_details(ctx: _Context, raw: Iterable[_RawCommit]) -> list[Commit]:
    commits: list[Commit] = []
    for entry in raw:
        detail = _commit_detail(ctx, entry.sha)
        # 作成者は一覧応答を優先し、欠けている場合だけ詳細応答で補う。名前と login の区別は同じ側から取る。
        source = entry if entry.author else detail
        commits.append(
            Commit(
                sha=entry.sha,
                date=entry.date,
                subject=entry.subject,
                additions=detail.additions,
                deletions=detail.deletions,
                pushed=True,
                author=source.author,
                author_is_login=source.author_is_login,
            )
        )
    return commits


def _changed_files(ctx: _Context, commits: Iterable[Commit]) -> list[tuple[str, int]]:
    files: list[tuple[str, int]] = []
    for commit in commits:
        files.extend(ctx.details[commit.sha].files)
    return files


def _weekly_commits(ctx: _Context, default_branch: str) -> tuple[WeeklyCount, ...]:
    bounds = ctx.options.range
    counts: dict[date, int] = {}
    params = {
        "sha": default_branch,
        "since": f"{bounds.start.isoformat()}T00:00:00Z",
        "until": f"{bounds.end.isoformat()}T23:59:59Z",
    }
    try:
        entries = list(ctx.client.paginate(f"{ctx.repo_path}/commits", params))
    except GitHubError as error:
        # コミットの無い空のリポジトリは 409 を返す。項目も週次も無い Repo として扱う。
        if error.status == 409:
            return ()
        raise
    for entry in entries:
        data = _mapping(entry, "commits")
        inner = _mapping(data.get("commit"), "commit")
        author = inner.get("author") if isinstance(inner.get("author"), Mapping) else {}
        day = _datetime(_str(author, "date")).date()
        if bounds.contains(day):
            week = week_start(day)
            counts[week] = counts.get(week, 0) + 1
    return tuple(WeeklyCount(week=w, count=c) for w, c in sorted(counts.items()))


def _review_decision(reviews: Iterable[Mapping[str, Any]]) -> str | None:
    """レビュアーごとの最終判定から PR 全体の判定を決める。GraphQL の reviewDecision に近づける。"""
    latest: dict[str, str] = {}
    for review in reviews:
        state = _str(review, "state", "")
        if state not in ("APPROVED", "CHANGES_REQUESTED"):
            continue
        latest[_login(review.get("user"))] = state
    if "CHANGES_REQUESTED" in latest.values():
        return "CHANGES_REQUESTED"
    if "APPROVED" in latest.values():
        return "APPROVED"
    return None


def _unique_other_logins(logins: Iterable[str | None], excluded: str | None) -> tuple[str, ...]:
    seen: list[str] = []
    for login in logins:
        if login and login != excluded and login not in seen:
            seen.append(login)
    return tuple(seen)


def _discussion(
    ctx: _Context,
    number: int,
    body: str,
    *,
    pr_author: str | None = None,
) -> tuple[Discussion, int, str | None, tuple[str, ...], tuple[str, ...]]:
    comments: list[Comment] = []
    comment_logins: list[str | None] = []
    for entry in ctx.client.paginate(f"{ctx.repo_path}/issues/{number}/comments"):
        data = _mapping(entry, "issue comments")
        comment_logins.append(_optional_login(data.get("user")))
        comments.append(
            Comment(
                kind="issue",
                author=_login(data.get("user")),
                created_at=_datetime(_str(data, "created_at")),
                body=_str(data, "body", ""),
            )
        )
    for entry in ctx.client.paginate(f"{ctx.repo_path}/pulls/{number}/comments"):
        data = _mapping(entry, "review comments")
        comment_logins.append(_optional_login(data.get("user")))
        comments.append(
            Comment(
                kind="review",
                author=_login(data.get("user")),
                created_at=_datetime(_str(data, "created_at")),
                body=_str(data, "body", ""),
            )
        )
    reviews = [_mapping(r, "reviews") for r in ctx.client.paginate(f"{ctx.repo_path}/pulls/{number}/reviews")]
    reviewer_logins = _unique_other_logins((_optional_login(r.get("user")) for r in reviews), pr_author)
    commenter_logins = _unique_other_logins(comment_logins, pr_author)
    for review in reviews:
        text = _str(review, "body", "")
        submitted = review.get("submitted_at")
        if not text or not isinstance(submitted, str):
            continue
        comments.append(
            Comment(
                kind="review_summary",
                author=_login(review.get("user")),
                created_at=_datetime(submitted),
                body=text,
                state=_str(review, "state", ""),
            )
        )
    comments.sort(key=lambda c: (c.created_at, c.kind, c.author))

    issues: list[LinkedIssue] = []
    for issue_number in parse_closing_issues(body):
        data = ctx.client.get_optional(f"{ctx.repo_path}/issues/{issue_number}")
        if data is None:
            continue
        issue = _mapping(data, "issue")
        if "pull_request" in issue:
            continue
        issues.append(LinkedIssue(number=issue_number, title=_str(issue, "title", ""), body=_str(issue, "body", "") or ""))

    discussion = Discussion(body=body, comments=tuple(comments), issues=tuple(issues))
    comment_count = sum(1 for c in comments if c.kind != "review_summary")
    return discussion, comment_count, _review_decision(reviews), reviewer_logins, commenter_logins


def _pr_item(ctx: _Context, data: Mapping[str, Any]) -> Item | None:
    number = _int(data, "number")
    head = _mapping(data.get("head"), "pull head")
    base = _mapping(data.get("base"), "pull base")
    merged_at = _optional_datetime(data, "merged_at")
    closed_at = _optional_datetime(data, "closed_at")
    created_at = _datetime(_str(data, "created_at"))
    updated_at = _optional_datetime(data, "updated_at")
    body = data.get("body") if isinstance(data.get("body"), str) else ""

    raw = _raw_commits(ctx.client.paginate(f"{ctx.repo_path}/pulls/{number}/commits"))
    head_sha = _str(head, "sha")

    if merged_at is not None:
        state = State.MERGED
        end = merged_at.date()
    elif closed_at is not None:
        state = State.CLOSED
        end = closed_at.date()
    else:
        state = State.OPEN
        end = max([c.date for c in raw] + [created_at.date()])
    start = min([c.date for c in raw] + [created_at.date()])
    end = max(start, end)
    if not DateRange(start, end).overlaps(ctx.options.range):
        return None
    commits = _commits_with_details(ctx, raw)

    ahead = behind = None
    if state is State.OPEN:
        comparison = _compare(ctx, _str(base, "ref"), head_sha)
        if comparison is None:
            # PR のコミットと議論は比較とは独立に取得できるため、項目は残す。
            ctx.warnings.append(f"{ctx.repo_id}: PR #{number} は共通祖先がないため ahead/behind を取得しない")
        else:
            compare, _ = comparison
            ahead = _int(compare, "ahead_by", 0)
            behind = _int(compare, "behind_by", 0)

    pr_author = _optional_login(data.get("user"))
    discussion, comment_count, decision, reviewers, commenters = _discussion(ctx, number, body, pr_author=pr_author)
    pr = PullRequest(
        number=number,
        title=_str(data, "title", ""),
        created_at=created_at,
        merged_at=merged_at,
        closed_at=closed_at,
        review_decision=decision,
        comment_count=comment_count,
        closing_issues=tuple(i.number for i in discussion.issues),
        updated_at=updated_at,
        author=pr_author,
        reviewers=reviewers,
        commenters=commenters,
    )
    return Item(
        key=f"{ctx.repo_id}/pr-{number}",
        branch=_str(head, "ref"),
        sources=("github",),
        state=state,
        start=start,
        end=end,
        head_sha=head_sha,
        commits=tuple(commits),
        input_hash=compute_input_hash(head_sha, body, updated_at, ctx.options.language),
        ahead=ahead,
        behind=behind,
        pr=pr,
        extract=build_extract((c.subject for c in commits), _changed_files(ctx, commits)),
        discussion=discussion,
    )


def _pull_requests(ctx: _Context) -> list[Item]:
    items: list[Item] = []
    params = {"state": "all", "sort": "updated", "direction": "desc"}
    for entry in ctx.client.paginate(f"{ctx.repo_path}/pulls", params):
        data = _mapping(entry, "pulls")
        updated = _optional_datetime(data, "updated_at")
        # 更新日時の降順で並ぶため、範囲より前に更新が止まった PR 以降は見なくてよい。
        if updated is not None and updated.date() < ctx.options.range.start:
            break
        item = _pr_item(ctx, data)
        if item is not None:
            items.append(item)
    return items


def _branch_item(ctx: _Context, default_branch: str, name: str, head_sha: str) -> Item | None:
    key = f"{ctx.repo_id}/{branch_key_segment(name)}"
    # 250 コミットを超える差分は page 分割されるため、commits を最後まで集める。
    comparison = _compare(ctx, default_branch, name)
    if comparison is None:
        # merge-base が無い履歴を通常の開発 branch として数えず、他の項目の収集は続ける。
        ctx.warnings.append(f"{ctx.repo_id}: branch {name!r} は {default_branch!r} と共通祖先がないため省略する")
        ctx.excluded_keys.add(key)
        return None
    compare, raw_entries = comparison
    raw = _raw_commits(raw_entries)
    if not raw:
        return None
    start = raw[0].date
    end = raw[-1].date
    if not DateRange(start, end).overlaps(ctx.options.range):
        return None
    commits = _commits_with_details(ctx, raw)
    return Item(
        key=key,
        branch=name,
        sources=("github",),
        state=State.BRANCH,
        start=start,
        end=end,
        head_sha=head_sha,
        commits=tuple(commits),
        input_hash=compute_input_hash(head_sha, "", None, ctx.options.language),
        ahead=_int(compare, "ahead_by", len(commits)),
        behind=_int(compare, "behind_by", 0),
        pr=None,
        extract=build_extract((c.subject for c in commits), _changed_files(ctx, commits)),
        discussion=None,
    )


def _branches(ctx: _Context, default_branch: str, pr_branches: set[str]) -> list[Item]:
    items: list[Item] = []
    for entry in ctx.client.paginate(f"{ctx.repo_path}/branches"):
        data = _mapping(entry, "branches")
        name = _str(data, "name")
        if name == default_branch or name in pr_branches:
            continue
        commit = _mapping(data.get("commit"), "branch commit")
        item = _branch_item(ctx, default_branch, name, _str(commit, "sha"))
        if item is not None:
            items.append(item)
    return items


def collect_repo(
    client: GitHubClient,
    repo_id: str,
    options: CollectOptions,
    *,
    warnings: list[str] | None = None,
    excluded_keys: set[str] | None = None,
) -> Repo:
    owner, _, name = repo_id.partition("/")
    if not owner or not name or "/" in name:
        raise CollectError(f"リポジトリは owner/name 形式で指定する: {repo_id!r}")
    ctx = _Context(
        client=client,
        owner=owner,
        name=name,
        options=options,
        warnings=warnings if warnings is not None else [],
        excluded_keys=excluded_keys if excluded_keys is not None else set(),
    )

    info = _mapping(client.get(ctx.repo_path), "repo")
    if info.get("private"):
        raise CollectError(f"{repo_id}: private リポジトリは初期範囲の対象外")
    default_branch = _str(info, "default_branch", "main")

    weekly = _weekly_commits(ctx, default_branch)
    pr_items = _pull_requests(ctx)
    pr_branches = {item.branch for item in pr_items}
    branch_items = _branches(ctx, default_branch, pr_branches)

    items = sorted(pr_items + branch_items, key=lambda i: (i.start, i.end, i.key))
    return Repo(id=repo_id, default_branch=default_branch, weekly_commits=weekly, items=tuple(items))
