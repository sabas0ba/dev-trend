"""要約結果の検証。不適合の結果が採用されないことをケース別に確かめる。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from devtrend.keys import key_to_filename
from devtrend.summaries import load_summaries, parse_summary, summary_path
from tests.support import load_fixture

KEY = "sample-user/texloom/pr-7"
HASH = "2222222222222222222222222222222222222222222222222222222222222207"


def valid_summary(**overrides):
    data = {
        "schema_version": 1,
        "key": KEY,
        "input_hash": HASH,
        "development": "タイリング可能なノイズ出力を追加。",
        "discussion": "境界の補間方式が未決。",
        "generated_by": "agent",
    }
    data.update(overrides)
    return data


class ParseSummaryTest(unittest.TestCase):
    def test_valid(self) -> None:
        summary = parse_summary(valid_summary(), 200)
        self.assertEqual(summary.key, KEY)
        self.assertEqual(summary.discussion, "境界の補間方式が未決。")

    def test_blank_discussion_becomes_none(self) -> None:
        self.assertIsNone(parse_summary(valid_summary(discussion="  "), 200).discussion)
        self.assertIsNone(parse_summary({k: v for k, v in valid_summary().items() if k != "discussion"}, 200).discussion)

    def test_rejections(self) -> None:
        cases = {
            "not object": [],
            "unknown field": valid_summary(extra=1),
            "schema version": valid_summary(schema_version=2),
            "bool version": valid_summary(schema_version=True),
            "empty key": valid_summary(key=""),
            "short hash": valid_summary(input_hash="abc"),
            "empty development": valid_summary(development="   "),
            "development too long": valid_summary(development="x" * 201),
            "discussion too long": valid_summary(discussion="y" * 201),
            "discussion type": valid_summary(discussion=5),
            "generated_by type": valid_summary(generated_by=5),
        }
        for name, data in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                parse_summary(data, 200)


class LoadSummariesTest(unittest.TestCase):
    def setUp(self) -> None:
        work_dir = Path(__file__).resolve().parents[1] / ".work"
        work_dir.mkdir(exist_ok=True)
        self._tmp = tempfile.TemporaryDirectory(dir=work_dir)
        self.dir = Path(self._tmp.name)
        self.report = load_fixture()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, name: str, data) -> Path:
        path = self.dir / name
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def test_missing_directory_marks_everything_missing(self) -> None:
        load = load_summaries(self.dir / "none", self.report, 200)
        self.assertEqual(load.valid, {})
        self.assertEqual(len(load.missing), 8)
        self.assertEqual(load.problems, [])

    def test_valid_file_is_adopted(self) -> None:
        self.write(summary_path(self.dir, KEY).name, valid_summary())
        load = load_summaries(self.dir, self.report, 200)
        self.assertEqual(list(load.valid), [KEY])
        self.assertNotIn(KEY, load.missing)
        self.assertEqual(len(load.missing), 7)

    def test_stale_hash_is_not_adopted_but_not_a_problem(self) -> None:
        self.write(summary_path(self.dir, KEY).name, valid_summary(input_hash="0" * 64))
        load = load_summaries(self.dir, self.report, 200)
        self.assertEqual(load.valid, {})
        self.assertEqual(load.stale, [KEY])
        self.assertNotIn(KEY, load.missing)
        self.assertEqual(load.problems, [])

    def test_key_must_match_filename(self) -> None:
        self.write(summary_path(self.dir, "sample-user/texloom/pr-4").name, valid_summary())
        load = load_summaries(self.dir, self.report, 200)
        self.assertEqual(load.valid, {})
        self.assertEqual(len(load.problems), 1)
        self.assertIn("ファイル名と一致しない", load.problems[0].reason)

    def test_unknown_item_is_a_problem(self) -> None:
        key = "sample-user/texloom/pr-99"
        self.write(f"{key_to_filename(key)}.json", valid_summary(key=key))
        load = load_summaries(self.dir, self.report, 200)
        self.assertIn("対応する項目がない", load.problems[0].reason)

    def test_bad_filename_and_bad_json_are_problems(self) -> None:
        self.write("..__x__y.json", valid_summary())
        self.write(summary_path(self.dir, KEY).name, "{not json")
        load = load_summaries(self.dir, self.report, 200)
        reasons = sorted(p.reason.split(":")[0] for p in load.problems)
        self.assertEqual(reasons, ["ファイル名を key に戻せない", "不適合"])

    def test_noncanonical_filename_is_rejected(self) -> None:
        # `%2D` は `-` の不要な符号化であり、正準名 `...__pr-7.json` の別名になる。
        self.write("sample-user__texloom__pr%2D7.json", valid_summary(input_hash="0" * 64))
        self.write(summary_path(self.dir, KEY).name, valid_summary())
        load = load_summaries(self.dir, self.report, 200)
        self.assertEqual(list(load.valid), [KEY])
        self.assertEqual(load.stale, [])
        self.assertEqual(len(load.problems), 1)
        self.assertIn("正準でない", load.problems[0].reason)

    def test_limit_from_config(self) -> None:
        self.write(summary_path(self.dir, KEY).name, valid_summary(development="x" * 50))
        self.assertEqual(load_summaries(self.dir, self.report, 40).valid, {})
        self.assertEqual(list(load_summaries(self.dir, self.report, 50).valid), [KEY])


if __name__ == "__main__":
    unittest.main()
