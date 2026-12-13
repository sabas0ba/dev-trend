"""ローカル clone から正規化 JSON の Repo を組み立てる。

GitHub 側と突き合わせられるよう、リポジトリは remote の URL で同定し、項目は branch 名で
作る。未 push のコミットは `origin/<branch>` との差で判定する。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from devtrend.extract import build_extract
from devtrend.github.collector import branch_key_segment
from devtrend.hashing import compute_input_hash
from devtrend.local.git import Git, GitError, LogEntry, parse_github_remote
from devtrend.model import Commit, DateRange, Item, Repo, State, WeeklyCount
from devtrend.timeline import week_start

# remote が無い、または GitHub 以外の clone に付ける owner。GitHub 側と突き合わせない。
LOCAL_OWNER = "local"


class LocalCollectError(RuntimeError):
    pass


@dataclass(frozen=True)
class LocalOptions:
    range: DateRange
    language: str = "ja"


def repo_id_for(git: Git) -> str:
    url = git.remote_url()
    if url is not None:
        parsed = parse_github_remote(url)
        if parsed is not None:
            return parsed
    return f"{LOCAL_OWNER}/{git.toplevel().name}"


def _commits(entries: list[LogEntry], unpushed: set[str]) -> list[Commit]:
    commits = [
        Commit(
            sha=e.sha,
            date=e.date,
            subject=e.subject,
            additions=e.additions,
            deletions=e.deletions,
            pushed=e.sha not in unpushed,
            author=e.author,
        )
        for e in entries
    ]
    commits.sort(key=lambda c: (c.date, c.sha))
    return commits


def _item(repo_id: str, branch: str, head_sha: str, entries: list[LogEntry], unpushed: set[str], ahead: int | None, behind: int | None, options: LocalOptions) -> Item | None:
    if not entries:
        return None
    commits = _commits(entries, unpushed)
    start, end = commits[0].date, commits[-1].date
    if not DateRange(start, end).overlaps(options.range):
        return None
    files = [f for e in entries for f in e.files]
    return Item(
        key=f"{repo_id}/{branch_key_segment(branch)}",
        branch=branch,
        sources=("local",),
        state=State.LOCAL,
        start=start,
        end=end,
        head_sha=head_sha,
        commits=tuple(commits),
        input_hash=compute_input_hash(head_sha, "", None, options.language),
        ahead=ahead,
        behind=behind,
        pr=None,
        extract=build_extract((c.subject for c in commits), files),
        discussion=None,
    )


def _weekly(git: Git, base_ref: str, bounds: DateRange) -> tuple[WeeklyCount, ...]:
    """基準 branch のコミットを author date の週で数える。

    `--since` / `--until` は committer date で枝刈りし、rebase や cherry-pick で author date だけが
    期間内のコミットを落とすため使わない。履歴全体を読み、author date で絞る。
    """
    counts: dict[date, int] = {}
    output = git.run("log", base_ref, "--format=%aI")
    for line in output.splitlines():
        if not line.strip():
            continue
        day = date.fromisoformat(line.strip()[:10])
        if bounds.contains(day):
            week = week_start(day)
            counts[week] = counts.get(week, 0) + 1
    return tuple(WeeklyCount(week=w, count=c) for w, c in sorted(counts.items()))


def collect_local(path: Path, options: LocalOptions) -> Repo:
    """clone から Repo を作る。default branch の未 push コミットも 1 項目として含める。"""
    git = Git(path)
    try:
        toplevel = git.toplevel()
    except GitError as error:
        raise LocalCollectError(f"{path}: git リポジトリではない ({error})") from error
    git = Git(toplevel)
    repo_id = repo_id_for(git)
    default = git.default_branch()
    if default is None:
        raise LocalCollectError(f"{toplevel}: default branch を判定できない (origin/HEAD、main、master のいずれも無い)")

    # 比較の基準は remote の default branch。無ければ local の default branch。
    remote_default = f"refs/remotes/origin/{default}"
    base_ref = remote_default if git.ref_exists(remote_default) else f"refs/heads/{default}"

    items: list[Item] = []
    try:
        for branch, head_sha in git.local_branches():
            branch_ref = f"refs/heads/{branch}"
            tracking = f"refs/remotes/origin/{branch}"
            has_tracking = git.ref_exists(tracking)
            if branch == default:
                # default branch 自体は、未 push のコミットがある場合だけ項目にする。
                if not has_tracking:
                    continue
                entries = git.log(f"{tracking}..{branch_ref}")
                item = _item(repo_id, branch, head_sha, entries, {e.sha for e in entries}, None, None, options)
            else:
                entries = git.log(f"{base_ref}..{branch_ref}")
                unpushed = set(git.rev_list(f"{tracking}..{branch_ref}")) if has_tracking else {e.sha for e in entries}
                ahead, behind = git.ahead_behind(base_ref, branch_ref)
                item = _item(repo_id, branch, head_sha, entries, unpushed, ahead, behind, options)
            if item is not None:
                items.append(item)
        weekly = _weekly(git, base_ref, options.range)
    except GitError as error:
        raise LocalCollectError(f"{toplevel}: {error}") from error

    items.sort(key=lambda i: (i.start, i.end, i.key))
    return Repo(id=repo_id, default_branch=default, weekly_commits=weekly, items=tuple(items))
