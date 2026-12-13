"""正規化 JSON の読み込み、検証、書き出しを検証する。"""

from __future__ import annotations

import json
import unittest
from datetime import date

from devtrend.model import DateRange, ModelError, State, dump_report, report_from_dict, report_to_dict
from tests.support import load_fixture, load_fixture_dict, mutated_fixture


class LoadTest(unittest.TestCase):
    def test_fixture_loads(self) -> None:
        report = load_fixture()
        self.assertEqual(report.range, DateRange(date(2026, 8, 10), date(2026, 10, 5)))
        self.assertEqual([repo.id for repo in report.repos], ["sample-user/vrc_sabatools", "sample-user/texloom"])
        self.assertEqual(len(report.items()), 8)

    def test_item_properties(self) -> None:
        item = load_fixture().find_item("sample-user/texloom/pr-7")
        assert item is not None
        self.assertEqual(item.state, State.OPEN)
        self.assertEqual((item.additions, item.deletions), (300, 25))
        self.assertEqual(item.unpushed_count, 2)
        self.assertTrue(item.state.has_pr)

    def test_round_trip_is_stable(self) -> None:
        report = load_fixture()
        again = report_from_dict(report_to_dict(report))
        self.assertEqual(again, report)
        self.assertEqual(json.loads(dump_report(report)), report_to_dict(report))

    def test_round_trip_preserves_source_document(self) -> None:
        # fixture は書き出し形式と同じ並びで書いてあるため、dict として一致する。
        self.assertEqual(report_to_dict(load_fixture()), load_fixture_dict())


class AuthorKindTest(unittest.TestCase):
    def test_missing_flag_means_not_a_login(self) -> None:
        # 旧版のデータには区別が無い。login と確認できないものはリンクしない側に倒す。
        def mutate(data):
            for commit in data["repos"][1]["items"][2]["commits"]:
                commit.pop("author_is_login", None)

        report = report_from_dict(mutated_fixture(mutate))
        self.assertFalse(any(c.author_is_login for r in report.repos for i in r.items for c in i.commits))

    def test_flag_must_be_bool(self) -> None:
        def mutate(data):
            data["repos"][1]["items"][2]["commits"][0]["author_is_login"] = "yes"

        with self.assertRaises(ModelError):
            report_from_dict(mutated_fixture(mutate))


class ValidationTest(unittest.TestCase):
    def assert_rejects(self, mutate, path_fragment: str) -> None:
        with self.assertRaises(ModelError) as raised:
            report_from_dict(mutated_fixture(mutate))
        self.assertIn(path_fragment, raised.exception.path)

    def test_unsupported_schema_version(self) -> None:
        self.assert_rejects(lambda d: d.update(schema_version=2), "schema_version")

    def test_range_order(self) -> None:
        self.assert_rejects(lambda d: d["range"].update(start="2026-10-06"), "range")

    def test_unknown_state(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["items"][0].update(state="draft"), "state")

    def test_pr_required_for_pr_states(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["items"][0].update(pr=None), "pr")

    def test_item_period_order(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["items"][0].update(end="2026-08-01"), "end")

    def test_short_sha(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["items"][0].update(head_sha="abc123"), "head_sha")

    def test_week_must_start_on_monday(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["weekly_commits"][0].update(week="2026-08-11"), "week")

    def test_duplicate_week(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["weekly_commits"][1].update(week="2026-08-10"), "weekly_commits[1].week")

    def test_malformed_key(self) -> None:
        for key in ("bad", "owner/repo", "owner/../pr-1", "owner/repo/pr 1"):
            with self.subTest(key=key):
                self.assert_rejects(lambda d, key=key: d["repos"][0]["items"][0].update(key=key), "key")

    def test_bool_is_not_int(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0]["weekly_commits"][0].update(count=True), "count")

    def test_duplicate_key(self) -> None:
        def mutate(d):
            d["repos"][1]["items"][0]["key"] = d["repos"][0]["items"][0]["key"]

        self.assert_rejects(mutate, "key")

    def test_repo_id_format(self) -> None:
        self.assert_rejects(lambda d: d["repos"][0].update(id="no-slash"), "id")

    def test_datetime_requires_timezone(self) -> None:
        self.assert_rejects(lambda d: d.update(generated_at="2026-10-05T00:00:00"), "generated_at")

    def test_not_an_object(self) -> None:
        with self.assertRaises(ModelError):
            report_from_dict([])


if __name__ == "__main__":
    unittest.main()
