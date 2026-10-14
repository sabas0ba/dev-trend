"""GitHub とローカル clone の収集結果の統合。

リポジトリは id (remote の URL から得た owner/name) で、項目は branch 名で突き合わせる。
一致した項目は GitHub 側の PR 情報とローカル側のコミット情報を合わせ、ローカルにしか
無いコミットを未 push として区別する。ローカルにしか無い branch は「ローカルのみ」として残す。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from devtrend.extract import build_extract
from devtrend.hashing import compute_input_hash
from devtrend.model import Item, Repo


def merge_items(github: Item, local: Item, language: str) -> Item:
    """同じ branch の 2 項目を 1 つにする。状態と PR 情報は GitHub 側、未 push は local 側に従う。"""
    known = {c.sha for c in github.commits}
    extra = [replace(c, pushed=False) for c in local.commits if c.sha not in known]
    commits = sorted(list(github.commits) + extra, key=lambda c: (c.date, c.sha))

    # ローカルが先行していれば head もローカル側に合わせ、input_hash が変わって再要約の対象になる。
    local_ahead = bool(extra)
    head_sha = local.head_sha if local_ahead else github.head_sha
    body = github.discussion.body if github.discussion is not None else ""
    updated_at = github.pr.updated_at if github.pr is not None else None

    extract = github.extract
    if extra:
        # 変更ファイルの内訳は GitHub 側の項目に残っていないため、type 別件数だけ合算し直す。
        extract = replace(
            build_extract((c.subject for c in commits), ()),
            top_paths=github.extract.top_paths or local.extract.top_paths,
        )

    return replace(
        github,
        sources=tuple(dict.fromkeys(github.sources + local.sources)),
        start=min(github.start, local.start),
        end=max(github.end, local.end),
        head_sha=head_sha,
        commits=tuple(commits),
        input_hash=compute_input_hash(head_sha, body, updated_at, language) if local_ahead else github.input_hash,
        ahead=local.ahead if local.ahead is not None else github.ahead,
        behind=local.behind if local.behind is not None else github.behind,
        extract=extract,
    )


def merge_repo(github: Repo, local: Repo, language: str) -> Repo:
    by_branch = {item.branch: item for item in local.items}
    merged: list[Item] = []
    used: set[str] = set()
    for item in github.items:
        counterpart = by_branch.get(item.branch)
        if counterpart is None or item.branch in used:
            merged.append(item)
            continue
        used.add(item.branch)
        merged.append(merge_items(item, counterpart, language))
    merged.extend(item for item in local.items if item.branch not in used)
    merged.sort(key=lambda i: (i.start, i.end, i.key))
    # 週次コミット数は GitHub 側 (default branch の push 済みコミット) を正とする。
    return replace(github, items=tuple(merged))


def merge_repos(github: Iterable[Repo], local: Iterable[Repo], language: str) -> list[Repo]:
    """id が一致するリポジトリを統合し、残りはそのまま並べる。順序は GitHub、ローカルの順。"""
    local_by_id = {repo.id: repo for repo in local}
    result: list[Repo] = []
    seen: set[str] = set()
    for repo in github:
        counterpart = local_by_id.get(repo.id)
        result.append(repo if counterpart is None else merge_repo(repo, counterpart, language))
        seen.add(repo.id)
    for repo in local:
        if repo.id not in seen:
            result.append(repo)
            seen.add(repo.id)
    return result
