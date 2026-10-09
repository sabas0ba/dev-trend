from __future__ import annotations

import unittest
from datetime import date

from devtrend.model import DateRange
from devtrend.select import narrow_range, parse_day
from tests.support import load_fixture


class NarrowRangeTest(unittest.TestCase):
    def test_no_bounds_returns_same_report(self) -> None:
        report = load_fixture()
        self.assertIs(narrow_range(report, None, None), report)

    def test_narrow_drops_items_and_weeks(self) -> None:
        report = narrow_range(load_fixture(), date(2026, 9, 1), date(2026, 9, 30))
        self.assertEqual(report.range, DateRange(date(2026, 9, 1), date(2026, 9, 30)))
        keys = [item.key for _repo, item in report.items()]
        self.assertEqual(
            keys,
            [
                "sample-user/vrc_sabatools/pr-15",
                "sample-user/texloom/pr-4",
                "sample-user/texloom/pr-5",
                "sample-user/texloom/pr-7",
                "sample-user/texloom/local-exp-scratch",
            ],
        )
        weeks = [w.week for w in report.repos[0].weekly_commits]
        self.assertEqual(weeks[0], date(2026, 8, 31))
        self.assertEqual(weeks[-1], date(2026, 9, 28))

    def test_bounds_outside_report_are_clamped(self) -> None:
        report = narrow_range(load_fixture(), date(2020, 1, 1), date(2030, 1, 1))
        self.assertEqual(report.range, load_fixture().range)

    def test_empty_range_is_error(self) -> None:
        with self.assertRaises(ValueError):
            narrow_range(load_fixture(), date(2026, 10, 1), date(2026, 9, 1))

    def test_parse_day(self) -> None:
        self.assertEqual(parse_day("2026-09-01"), date(2026, 9, 1))
        with self.assertRaises(ValueError):
            parse_day("2026/09/01")


if __name__ == "__main__":
    unittest.main()
