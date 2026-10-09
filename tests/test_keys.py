"""key とファイル名の変換がパスの逸脱を起こさないことを検証する。"""

from __future__ import annotations

import unittest

from devtrend.keys import KeyError_, filename_to_key, key_to_filename, key_to_html_id, validate_key


class KeyToFilenameTest(unittest.TestCase):
    def test_slash_becomes_separator(self) -> None:
        self.assertEqual(key_to_filename("owner/repo/pr-7"), "owner__repo__pr-7")

    def test_underscore_is_encoded_so_separator_is_unambiguous(self) -> None:
        name = key_to_filename("sample-user/vrc_sabatools/pr-12")
        self.assertEqual(name, "sample-user__vrc%5Fsabatools__pr-12")
        self.assertEqual(filename_to_key(name), "sample-user/vrc_sabatools/pr-12")

    def test_round_trip(self) -> None:
        for key in ("a/b/c", "owner/repo/branch-feat.x-1", "o/r/local-exp-scratch"):
            self.assertEqual(filename_to_key(key_to_filename(key)), key)

    def test_filename_has_no_path_separator(self) -> None:
        name = key_to_filename("owner/repo/branch-a.b")
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        self.assertFalse(name.startswith("."))


class RejectionTest(unittest.TestCase):
    def test_rejects_traversal_segments(self) -> None:
        for key in ("owner/../pr-1", "owner/repo/..", "./repo/pr-1", "owner//pr-1", "/owner/repo/pr-1"):
            with self.subTest(key=key), self.assertRaises(KeyError_):
                validate_key(key)

    def test_rejects_unexpected_characters(self) -> None:
        for key in ("owner/repo/pr 1", "owner/repo/pr\n1", "owner/repo/pr%2e", "owner/repo/日本語"):
            with self.subTest(key=key), self.assertRaises(KeyError_):
                validate_key(key)

    def test_rejects_too_few_segments(self) -> None:
        with self.assertRaises(KeyError_):
            validate_key("owner/repo")

    def test_filename_to_key_rejects_paths(self) -> None:
        for name in ("../etc__passwd", "a/b__c", "%2E%2E__repo__pr-1", "owner__..__pr-1"):
            with self.subTest(name=name), self.assertRaises(KeyError_):
                filename_to_key(name)


class HtmlIdTest(unittest.TestCase):
    def test_id_is_attribute_safe(self) -> None:
        html_id = key_to_html_id("sample-user/vrc_sabatools/pr-12")
        self.assertEqual(html_id, "item-sample-user__vrc_5Fsabatools__pr-12")
        self.assertRegex(html_id, r"^[A-Za-z][A-Za-z0-9_-]*$")


if __name__ == "__main__":
    unittest.main()
