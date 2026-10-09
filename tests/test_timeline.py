from __future__ import annotations

import unittest
from datetime import date

from devtrend.model import DateRange
from devtrend.timeline import clamp, week_label, week_start, weeks_in


class WeekTest(unittest.TestCase):
    def test_week_start_is_monday(self) -> None:
        self.assertEqual(week_start(date(2026, 8, 13)), date(2026, 8, 10))
        self.assertEqual(week_start(date(2026, 8, 10)), date(2026, 8, 10))
        self.assertEqual(week_start(date(2026, 8, 16)), date(2026, 8, 10))

    def test_week_label_uses_iso_week(self) -> None:
        self.assertEqual(week_label(date(2026, 8, 10)), "W33")
        self.assertEqual(week_label(date(2027, 1, 4)), "W01")

    def test_weeks_in_covers_partial_weeks(self) -> None:
        weeks = weeks_in(DateRange(date(2026, 8, 12), date(2026, 8, 25)))
        self.assertEqual(weeks, [date(2026, 8, 10), date(2026, 8, 17), date(2026, 8, 24)])


class ClampTest(unittest.TestCase):
    def test_clamp_inside(self) -> None:
        bounds = DateRange(date(2026, 8, 10), date(2026, 10, 5))
        self.assertEqual(
            clamp(DateRange(date(2026, 8, 1), date(2026, 8, 20)), bounds),
            DateRange(date(2026, 8, 10), date(2026, 8, 20)),
        )

    def test_clamp_disjoint(self) -> None:
        bounds = DateRange(date(2026, 8, 10), date(2026, 10, 5))
        self.assertIsNone(clamp(DateRange(date(2026, 7, 1), date(2026, 7, 20)), bounds))


if __name__ == "__main__":
    unittest.main()
