"""GitHub とローカルの突き合わせを、一致、ローカル先行、ローカルのみの各ケースで検証する。"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date

from devtrend.merge import MergeError, merge_items, merge_repos, shares_history
from devtrend.model import Commit, Extract, Item, Repo, State
from tests.support import load_fixture


def local_item(github: Item, extra: list[Commit], head_sha: str, ahead: int, behind: int) -> Item:
    commits = [replace(c, pushed=True) for c in github.commits] + extra
    return Item(
        key=github.key,
        branch=github.branch,
        sources=("local",),
        state=State.LOCAL,
        start=min(c.date for c in commits),
        end=max(c.date for c in commits),
        head_sha=head_sha,
        commits=tuple(sorted(commits, key=lambda c: (c.date, c.sha))),
        input_hash="x" * 64,
        ahead=ahead,
        behind=behind,
        extract=Extract(commit_types={"feat": 1}, top_paths=("src/local",)),
    )


class MergeItemsTest(unittest.TestCase):
    def setUp(self) -> None:
        report = load_fixture()
        self.github = replace(
            report.find_item("sample-user/texloom/pr-7"),
            commits=tuple(replace(c, pushed=True) for c in report.find_item("sample-user/texloom/pr-7").commits),
        )

    def test_identical_sides_keep_github_item(self) -> None:
        local = local_item(self.github, [], self.github.head_sha, 5, 2)
        merged = merge_items(self.github, local, "ja")
        self.assertEqual(merged.sources, ("github", "local"))
        self.assertEqual(merged.head_sha, self.github.head_sha)
        self.assertEqual(merged.input_hash, self.github.input_hash)
        self.assertEqual([c.pushed for c in merged.commits], [True] * 5)
        self.assertEqual(merged.state, State.OPEN)
        self.assertEqual(merged.extract, self.github.extract)

    def test_local_ahead_adds_unpushed_commits(self) -> None:
        extra = Commit(sha="f" * 40, date=date(2026, 10, 6), subject="fix: local only", additions=3, deletions=1, pushed=False)
        local = local_item(self.github, [extra], "f" * 40, 6, 2)
        merged = merge_items(self.github, local, "ja")
        self.assertEqual(merged.head_sha, "f" * 40)
        self.assertNotEqual(merged.input_hash, self.github.input_hash)
        self.assertEqual(merged.unpushed_count, 1)
        self.assertEqual(merged.end, date(2026, 10, 6))
        self.assertEqual((merged.ahead, merged.behind), (6, 2))
        self.assertEqual(merged.state, State.OPEN)
        self.assertEqual(merged.pr, self.github.pr)
        self.assertEqual(merged.extract.commit_types, {"feat": 3, "fix": 2, "test": 1})
        self.assertEqual(merged.extract.top_paths, self.github.extract.top_paths)

    def test_local_author_name_fills_missing_author_as_name(self) -> None:
        # GitHub 側で作成者が取れないコミットはローカルの author 名で補う。名前は login ではない。
        github = replace(self.github, commits=tuple(replace(c, author=None, author_is_login=False) for c in self.github.commits))
        named = [replace(c, author="taro", author_is_login=False) for c in github.commits]
        local = replace(local_item(github, [], github.head_sha, 5, 2), commits=tuple(named))
        merged = merge_items(github, local, "ja")
        self.assertEqual({(c.author, c.author_is_login) for c in merged.commits}, {("taro", False)})


class IdentityTest(unittest.TestCase):
    def setUp(self) -> None:
        report = load_fixture()
        self.github_repo = report.repos[1]
        self.pr7 = self.github_repo.items[2]

    def _local_repo(self, *items: Item) -> Repo:
        return Repo(id="sample-user/texloom", default_branch="main", weekly_commits=(), items=tuple(items))

    def test_reused_branch_name_without_shared_commits_stays_local(self) -> None:
        foreign = Commit(sha="e" * 40, date=date(2026, 10, 1), subject="feat: new work", additions=1, deletions=0, pushed=False)
        local = replace(
            local_item(self.pr7, [], "e" * 40, 1, 0),
            commits=(foreign,),
            key="sample-user/texloom/branch-feat-2Ftiling",
        )
        self.assertFalse(shares_history(self.pr7, local))
        merged = merge_repos([self.github_repo], [self._local_repo(local)], "ja")
        items = {i.key: i for i in merged[0].items}
        self.assertEqual(items["sample-user/texloom/pr-7"], self.pr7)
        self.assertEqual(items["sample-user/texloom/branch-feat-2Ftiling"].state, State.LOCAL)

    def test_branch_without_pr_merges_by_ref_name(self) -> None:
        branch_item = self.github_repo.items[3]  # local-exp-scratch: PR なし
        github_branch = replace(branch_item, key="sample-user/texloom/branch-exp-2Fscratch", state=State.BRANCH, sources=("github",))
        repo = replace(self.github_repo, items=(github_branch,))
        rewritten = Commit(sha="d" * 40, date=date(2026, 10, 2), subject="wip: rewritten", additions=1, deletions=0, pushed=False)
        local = replace(local_item(github_branch, [], "d" * 40, 1, 0), commits=(rewritten,))
        merged = merge_repos([repo], [self._local_repo(local)], "ja")
        self.assertEqual(len(merged[0].items), 1)
        self.assertEqual(merged[0].items[0].sources, ("github", "local"))

    def test_duplicate_local_clones_are_rejected(self) -> None:
        with self.assertRaises(MergeError):
            merge_repos([], [self._local_repo(), self._local_repo()], "ja")


class MergeReposTest(unittest.TestCase):
    def test_repo_level_merge(self) -> None:
        report = load_fixture()
        github_repo = report.repos[1]
        pr7 = github_repo.items[2]
        local_only = replace(
            pr7,
            key="sample-user/texloom/branch-wip-2Fx",
            branch="wip/x",
            sources=("local",),
            state=State.LOCAL,
            pr=None,
            discussion=None,
        )
        local_repo = Repo(
            id="sample-user/texloom",
            default_branch="main",
            weekly_commits=(),
            items=(local_item(pr7, [], pr7.head_sha, 5, 2), local_only),
        )
        other = Repo(id="local/scratch", default_branch="main", weekly_commits=(), items=())
        merged = merge_repos([report.repos[0], github_repo], [local_repo, other], "ja")
        self.assertEqual([r.id for r in merged], ["sample-user/vrc_sabatools", "sample-user/texloom", "local/scratch"])
        texloom = merged[1]
        self.assertEqual(texloom.weekly_commits, github_repo.weekly_commits)
        by_branch = {i.branch: i for i in texloom.items}
        self.assertEqual(by_branch["feat/tiling"].sources, ("github", "local"))
        self.assertEqual(by_branch["wip/x"].state, State.LOCAL)
        self.assertEqual(len(texloom.items), len(github_repo.items) + 1)
        # GitHub だけのリポジトリはそのまま。
        self.assertEqual(merged[0], report.repos[0])


if __name__ == "__main__":
    unittest.main()
