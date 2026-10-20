"""スナップショットの保存、保持期間、統合を検証する。"""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

from devtrend.model import AheadBehind, DateRange, Report, State, WeeklyCount, load_report
from devtrend.snapshot import integrate, load_snapshots, prune_snapshots, snapshot_path, strip_local, write_snapshot
from tests.support import load_fixture


class StripLocalTest(unittest.TestCase):
    def test_local_items_and_unpushed_commits_are_removed(self) -> None:
        report = load_fixture()
        stripped = strip_local(report)
        texloom = stripped.repos[1]
        states = {item.state for item in texloom.items}
        self.assertNotIn(State.LOCAL, states)
        tiling = next(item for item in texloom.items if item.branch == "feat/tiling")
        self.assertEqual(tiling.sources, ("github",))
        self.assertTrue(all(c.pushed for c in tiling.commits))
        self.assertEqual(len(tiling.commits), 3)

    def test_local_only_repository_is_dropped(self) -> None:
        report = load_fixture()
        local_repo = replace(report.repos[1], id="local/scratch", items=tuple(i for i in report.repos[1].items if i.state is State.LOCAL))
        stripped = strip_local(replace(report, repos=(report.repos[0], local_repo)))
        self.assertEqual([r.id for r in stripped.repos], ["sample-user/vrc_sabatools"])


class FilesTest(unittest.TestCase):
    def setUp(self) -> None:
        work_dir = Path(__file__).resolve().parents[1] / ".work"
        work_dir.mkdir(exist_ok=True)
        self._tmp = tempfile.TemporaryDirectory(dir=work_dir)
        self.dir = Path(self._tmp.name) / "snapshots"
        self.report = strip_local(load_fixture())

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_one_file_per_week(self) -> None:
        first = write_snapshot(self.dir, self.report, date(2026, 10, 7))
        second = write_snapshot(self.dir, self.report, date(2026, 10, 9))
        self.assertEqual(first, second)
        self.assertEqual(first.name, "2026-10-05.json")
        self.assertEqual(snapshot_path(self.dir, date(2026, 10, 12)).name, "2026-10-12.json")
        self.assertEqual(load_report(first), self.report)

    def test_prune_keeps_recent_weeks(self) -> None:
        for day in (date(2026, 7, 6), date(2026, 8, 3), date(2026, 9, 7), date(2026, 10, 5)):
            write_snapshot(self.dir, self.report, day)
        (self.dir / "notes.txt").write_text("x", encoding="utf-8")
        removed = prune_snapshots(self.dir, date(2026, 10, 7), keep_weeks=10)
        self.assertEqual([p.name for p in removed], ["2026-07-06.json"])
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.json")), ["2026-08-03.json", "2026-09-07.json", "2026-10-05.json"])

    def test_load_reports_broken_files(self) -> None:
        write_snapshot(self.dir, self.report, date(2026, 9, 7))
        (self.dir / "2026-09-14.json").write_text("{", encoding="utf-8")
        (self.dir / "latest.json").write_text("{}", encoding="utf-8")
        load = load_snapshots(self.dir)
        self.assertEqual([s.week for s in load.snapshots], [date(2026, 9, 7)])
        self.assertEqual(len(load.problems), 2)
        self.assertEqual(load_snapshots(self.dir / "missing").snapshots, [])

    def test_exclude_current_file(self) -> None:
        current = write_snapshot(self.dir, self.report, date(2026, 10, 5))
        write_snapshot(self.dir, self.report, date(2026, 9, 28))
        load = load_snapshots(self.dir, exclude=current)
        self.assertEqual([s.week for s in load.snapshots], [date(2026, 9, 28)])


class IntegrateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.current = strip_local(load_fixture())
        self.current = replace(self.current, generated_at=datetime(2026, 10, 7, tzinfo=timezone.utc))

    def _snapshot(self, week: date, report: Report):
        from devtrend.snapshot import Snapshot

        return Snapshot(week=week, path=Path(f"{week}.json"), report=report)

    def test_history_is_collected_in_order(self) -> None:
        texloom = self.current.repos[1]
        pr7 = next(i for i in texloom.items if i.key == "sample-user/texloom/pr-7")
        older = replace(self.current, repos=(replace(texloom, items=(replace(pr7, ahead=2, behind=0),)),))
        newer = replace(self.current, repos=(replace(texloom, items=(replace(pr7, ahead=4, behind=1),)),))
        merged = integrate(self.current, [self._snapshot(date(2026, 9, 21), older), self._snapshot(date(2026, 9, 28), newer)])
        item = merged.find_item("sample-user/texloom/pr-7")
        assert item is not None
        self.assertEqual(
            item.history,
            (
                AheadBehind(date(2026, 9, 21), 2, 0),
                AheadBehind(date(2026, 9, 28), 4, 1),
                AheadBehind(date(2026, 10, 5), 5, 2),
            ),
        )

    def test_vanished_branch_is_recovered_from_latest_snapshot(self) -> None:
        vrc = self.current.repos[0]
        gone = next(i for i in vrc.items if i.state is State.BRANCH)
        without = replace(self.current, repos=(replace(vrc, items=tuple(i for i in vrc.items if i.key != gone.key)), self.current.repos[1]))
        older = replace(self.current, repos=(replace(vrc, items=(replace(gone, ahead=1, behind=5),)),))
        newer = replace(self.current, repos=(replace(vrc, items=(replace(gone, ahead=3, behind=9),)),))
        merged = integrate(without, [self._snapshot(date(2026, 9, 7), older), self._snapshot(date(2026, 9, 14), newer)])
        item = merged.find_item(gone.key)
        assert item is not None
        self.assertEqual((item.ahead, item.behind), (3, 9))
        self.assertEqual([h.behind for h in item.history], [5, 9])

    def test_excluded_keys_are_repo_scoped_and_do_not_mutate_history(self) -> None:
        template = next(i for i in self.current.repos[0].items if i.state is State.BRANCH)
        first = replace(template, key="example/first/branch-feature", branch="feature")
        second = replace(template, key="example/second/branch-feature", branch="feature")
        repos = (
            replace(self.current.repos[0], id="example/first", items=(first,)),
            replace(self.current.repos[0], id="example/second", items=(second,)),
        )
        old = replace(self.current, repos=repos)
        newer = replace(old, repos=tuple(replace(r, items=(replace(r.items[0], ahead=9),)) for r in repos))
        current = replace(old, repos=tuple(replace(r, items=()) for r in repos))
        snapshots = [self._snapshot(date(2026, 9, 7), old), self._snapshot(date(2026, 9, 14), newer)]
        result = integrate(current, snapshots, excluded_keys=frozenset({first.key}))
        self.assertIsNone(result.find_item(first.key))
        recovered = result.find_item(second.key)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered.ahead, 9)
        self.assertEqual([p.date for p in recovered.history], [date(2026, 9, 7), date(2026, 9, 14)])
        self.assertEqual(result.repos[0].weekly_commits, old.repos[0].weekly_commits)
        self.assertIsNotNone(integrate(current, snapshots).find_item(first.key))

    def test_vanished_branch_outside_range_is_not_recovered(self) -> None:
        vrc = self.current.repos[0]
        gone = next(i for i in vrc.items if i.state is State.BRANCH)
        old_item = replace(gone, start=date(2026, 5, 1), end=date(2026, 5, 9))
        without = replace(self.current, repos=(replace(vrc, items=tuple(i for i in vrc.items if i.key != gone.key)), self.current.repos[1]))
        older = replace(self.current, repos=(replace(vrc, items=(old_item,)),))
        merged = integrate(without, [self._snapshot(date(2026, 5, 4), older)])
        self.assertIsNone(merged.find_item(gone.key))

    def test_weekly_counts_are_filled_from_snapshots(self) -> None:
        vrc = self.current.repos[0]
        trimmed = replace(vrc, weekly_commits=vrc.weekly_commits[4:])
        current = replace(self.current, repos=(trimmed, self.current.repos[1]))
        older = replace(self.current, repos=(replace(vrc, weekly_commits=(WeeklyCount(date(2026, 8, 10), 99), WeeklyCount(date(2026, 8, 17), 14), WeeklyCount(date(2026, 7, 6), 1))),))
        merged = integrate(current, [self._snapshot(date(2026, 8, 17), older)])
        weeks = {w.week: w.count for w in merged.repos[0].weekly_commits}
        self.assertEqual(weeks[date(2026, 8, 10)], 99)
        self.assertNotIn(date(2026, 7, 6), weeks)
        self.assertEqual(weeks[date(2026, 9, 7)], 1)

    def test_repositories_only_in_snapshots_are_ignored(self) -> None:
        extra = replace(self.current.repos[0], id="sample-user/removed")
        older = replace(self.current, repos=(extra,))
        merged = integrate(self.current, [self._snapshot(date(2026, 9, 7), older)])
        self.assertEqual([r.id for r in merged.repos], [r.id for r in self.current.repos])

    def test_no_snapshots_returns_report_unchanged(self) -> None:
        self.assertIs(integrate(self.current, []), self.current)


if __name__ == "__main__":
    unittest.main()
