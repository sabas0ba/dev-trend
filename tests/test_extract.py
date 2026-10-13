from __future__ import annotations

import unittest

from devtrend.extract import build_extract, classify_subject, directory_of
from devtrend.hashing import compute_input_hash
from datetime import datetime, timezone


class ClassifyTest(unittest.TestCase):
    def test_conventional_types(self) -> None:
        self.assertEqual(classify_subject("feat: add"), "feat")
        self.assertEqual(classify_subject("fix(scope)!: breaking"), "fix")
        self.assertEqual(classify_subject("Feat: upper case is not a type"), "other")
        self.assertEqual(classify_subject("wip stuff"), "other")
        self.assertEqual(classify_subject("unknown: prefix"), "other")


class DirectoryTest(unittest.TestCase):
    def test_depth_two(self) -> None:
        self.assertEqual(directory_of("src/tiling/noise.py"), "src/tiling")
        self.assertEqual(directory_of("src/a/b/c.py"), "src/a")
        self.assertEqual(directory_of("tests/test_x.py"), "tests")
        self.assertEqual(directory_of("README.md"), ".")


class BuildExtractTest(unittest.TestCase):
    def test_orders_by_count_then_name(self) -> None:
        extract = build_extract(
            ["feat: a", "fix: b", "feat: c", "docs: d"],
            [("src/x/a.py", 10), ("src/y/b.py", 30), ("docs/c.md", 30), ("README.md", 1), ("tests/t.py", 5)],
        )
        self.assertEqual(list(extract.commit_types.items()), [("feat", 2), ("docs", 1), ("fix", 1)])
        self.assertEqual(extract.top_paths, ("docs", "src/y", "src/x"))


class HashTest(unittest.TestCase):
    def test_each_input_changes_hash(self) -> None:
        when = datetime(2026, 10, 1, tzinfo=timezone.utc)
        base = compute_input_hash("a" * 40, "body", when, "ja")
        self.assertEqual(base, compute_input_hash("a" * 40, "body", when, "ja"))
        self.assertRegex(base, r"^[0-9a-f]{64}$")
        variants = [
            compute_input_hash("b" * 40, "body", when, "ja"),
            compute_input_hash("a" * 40, "body2", when, "ja"),
            compute_input_hash("a" * 40, "body", None, "ja"),
            compute_input_hash("a" * 40, "body", when, "en"),
            compute_input_hash("a" * 40, "body", when, "ja", instructions_version=2),
        ]
        self.assertEqual(len(set(variants + [base])), 6)


if __name__ == "__main__":
    unittest.main()
