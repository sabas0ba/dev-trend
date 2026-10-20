from __future__ import annotations

import unittest
from pathlib import Path

from devtrend.config import Config, ConfigError, config_from_dict, load_config


class ConfigTest(unittest.TestCase):
    def test_defaults(self) -> None:
        config = config_from_dict({})
        self.assertEqual(config, Config())
        self.assertEqual(config.range.weeks, 8)
        self.assertEqual(config.summary.max_chars, 200)
        self.assertEqual(config.output.formats, ("html", "ascii", "mermaid"))

    def test_values(self) -> None:
        config = config_from_dict(
            {
                "targets": {"owners": ["sabas0ba"], "repos": ["a/b"], "exclude": ["a/c"], "local": ["/x"]},
                "range": {"weeks": 12},
                "snapshot": {"enabled": True, "keep_weeks": 10},
                "summary": {"language": "en", "max_chars": 100, "disable_for": ["a/b"]},
                "output": {"formats": ["ascii"], "publish_local": True},
            }
        )
        self.assertEqual(config.targets.owners, ("sabas0ba",))
        self.assertEqual(config.range.weeks, 12)
        self.assertTrue(config.snapshot.enabled)
        self.assertEqual(config.output.formats, ("ascii",))

    def test_rejections(self) -> None:
        cases = [
            {"unknown": {}},
            {"targets": {"owner": ["x"]}},
            {"targets": {"repos": ["no-slash"]}},
            {"range": {"weeks": 0}},
            {"range": {"weeks": True}},
            {"summary": {"language": ""}},
            {"output": {"formats": ["pdf"]}},
            {"output": {"publish_local": "yes"}},
        ]
        for data in cases:
            with self.subTest(data=data), self.assertRaises(ConfigError):
                config_from_dict(data)

    def test_example_config_is_valid(self) -> None:
        # 利用側に配布する例が、現在のスキーマで読めることを担保する。
        config = load_config(Path(__file__).resolve().parents[1] / "dev-trend.example.toml")
        self.assertEqual(config.targets.owners, ("sabas0ba",))
        self.assertTrue(config.snapshot.enabled)

    def test_load_missing_file_uses_defaults(self) -> None:
        self.assertEqual(load_config(Path(".work/does-not-exist.toml")), Config())
        self.assertEqual(load_config(None), Config())


if __name__ == "__main__":
    unittest.main()
