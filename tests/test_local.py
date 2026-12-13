"""ローカル clone の collector を、一時的な git リポジトリで検証する。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from devtrend.local.collector import LocalCollectError, LocalOptions, collect_local
from devtrend.local.git import Git, parse_github_remote
from devtrend.model import DateRange, State
from tests.gitfixture import build_clone

RANGE = DateRange(date(2026, 8, 31), date(2026, 10, 5))


class RemoteUrlTest(unittest.TestCase):
    def test_github_forms(self) -> None:
        for url in (
            "https://github.com/sample-user/texloom.git",
            "https://github.com/sample-user/texloom",
            "git@github.com:sample-user/texloom.git",
            "ssh://git@github.com/sample-user/texloom.git",
        ):
            with self.subTest(url=url):
                self.assertEqual(parse_github_remote(url), "sample-user/texloom")

    def test_non_github(self) -> None:
        self.assertIsNone(parse_github_remote("https://gitlab.com/a/b.git"))
        self.assertIsNone(parse_github_remote("/srv/git/repo.git"))


class CollectLocalTest(unittest.TestCase):
    def setUp(self) -> None:
        work_dir = Path(__file__).resolve().parents[1] / ".work"
        work_dir.mkdir(exist_ok=True)
        self._tmp = tempfile.TemporaryDirectory(dir=work_dir)
        self.root = Path(self._tmp.name)
        self.clone = build_clone(self.root / "texloom", remote_url="https://github.com/sample-user/texloom.git")
        self.options = LocalOptions(range=RANGE)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_repo_identity_and_default_branch(self) -> None:
        repo = collect_local(self.clone, self.options)
        self.assertEqual(repo.id, "sample-user/texloom")
        self.assertEqual(repo.default_branch, "main")

    def test_items(self) -> None:
        repo = collect_local(self.clone, self.options)
        by_branch = {item.branch: item for item in repo.items}
        self.assertEqual(sorted(by_branch), ["exp/local-only", "feat/merged", "feat/tiling", "main"])
        self.assertTrue(all(item.state is State.LOCAL and item.sources == ("local",) for item in repo.items))

        tiling = by_branch["feat/tiling"]
        self.assertEqual([c.subject for c in tiling.commits], ["feat: tileable noise output", "feat: seam blending"])
        self.assertEqual([c.pushed for c in tiling.commits], [True, False])
        self.assertTrue(all(c.author for c in tiling.commits))
        self.assertFalse(any(c.author_is_login for c in tiling.commits))
        self.assertEqual((tiling.start, tiling.end), (date(2026, 9, 5), date(2026, 9, 6)))
        self.assertEqual((tiling.ahead, tiling.behind), (2, 1))
        self.assertEqual(tiling.extract.commit_types, {"feat": 2})
        self.assertEqual(tiling.extract.top_paths, ("src/tiling",))
        self.assertEqual(tiling.head_sha, Git(self.clone).rev_parse("refs/heads/feat/tiling"))
        self.assertEqual(tiling.key, "sample-user/texloom/branch-feat-2Ftiling")

        main = by_branch["main"]
        self.assertEqual([c.subject for c in main.commits], ["docs: local notes"])
        self.assertFalse(main.commits[0].pushed)

        scratch = by_branch["exp/local-only"]
        self.assertEqual(scratch.unpushed_count, 1)
        self.assertEqual((scratch.ahead, scratch.behind), (1, 0))

    def test_merge_commit_has_first_parent_diff(self) -> None:
        repo = collect_local(self.clone, self.options)
        merged = next(item for item in repo.items if item.branch == "feat/merged")
        by_subject = {c.subject: c for c in merged.commits}
        self.assertIn("Merge main into feat/merged", by_subject)
        merge_commit = by_subject["Merge main into feat/merged"]
        # main 側の変更 (fix: seed handling) が 1 親目との差分として数えられる。
        self.assertGreater(merge_commit.additions + merge_commit.deletions, 0)

    def test_weekly_counts_use_author_date(self) -> None:
        # 09-10 のコミットは committer date が 10-20 (期間外) だが author date で数える。
        repo = collect_local(self.clone, self.options)
        self.assertEqual([(w.week.isoformat(), w.count) for w in repo.weekly_commits], [("2026-08-31", 2), ("2026-09-07", 1)])

    def test_stale_branch_is_skipped(self) -> None:
        repo = collect_local(self.clone, self.options)
        self.assertNotIn("old/stale", {item.branch for item in repo.items})

    def test_weekly_counts_use_pushed_default_branch(self) -> None:
        repo = collect_local(self.clone, self.options)
        self.assertEqual([(w.week.isoformat(), w.count) for w in repo.weekly_commits], [("2026-08-31", 2), ("2026-09-07", 1)])

    def test_subdirectory_is_accepted(self) -> None:
        repo = collect_local(self.clone / "src", self.options)
        self.assertEqual(repo.id, "sample-user/texloom")

    def test_clone_without_remote(self) -> None:
        clone = build_clone(self.root / "plain", remote_url=None)
        repo = collect_local(clone, self.options)
        self.assertEqual(repo.id, "local/plain")
        self.assertEqual(repo.default_branch, "main")
        branches = {item.branch for item in repo.items}
        self.assertEqual(branches, {"exp/local-only", "feat/merged", "feat/tiling"})
        self.assertTrue(all(not c.pushed for item in repo.items for c in item.commits))

    def test_not_a_work_tree(self) -> None:
        # bare repository には作業ツリーが無く、clone として扱えない。
        with self.assertRaises(LocalCollectError):
            collect_local(self.root / "texloom" / "origin.git", self.options)

    def test_working_tree_and_refs_are_untouched(self) -> None:
        git = Git(self.clone)
        before = git.run("for-each-ref") + git.run("status", "--porcelain")
        collect_local(self.clone, self.options)
        self.assertEqual(git.run("for-each-ref") + git.run("status", "--porcelain"), before)


if __name__ == "__main__":
    unittest.main()
