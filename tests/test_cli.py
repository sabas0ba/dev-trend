"""CLI の引数体系が docs/spec.md と一致することを検証する。"""

from __future__ import annotations

import contextlib
import io
import unittest

from devtrend import __version__, cli


class ParserTest(unittest.TestCase):
    def setUp(self) -> None:
        self.parser = cli.build_parser()

    def test_subcommands_match_spec(self) -> None:
        subparsers = next(
            action for action in self.parser._actions if isinstance(action, cli.argparse._SubParsersAction)
        )
        self.assertEqual(tuple(subparsers.choices), cli.SUBCOMMANDS)

    def test_global_defaults(self) -> None:
        args = self.parser.parse_args(["check"])
        self.assertEqual(args.config, cli.DEFAULT_CONFIG)
        self.assertEqual(args.out, cli.DEFAULT_OUT)
        self.assertTrue(args.out.startswith(".work/"))

    def test_collect_accumulates_targets(self) -> None:
        args = self.parser.parse_args(
            [
                "collect",
                "--repo", "a/b",
                "--repo", "c/d",
                "--owner", "sabas0ba",
                "--local", "/path/to/clone",
                "--since", "2026-08-10",
                "--until", "2026-10-05",
            ]
        )
        self.assertEqual(args.repo, ["a/b", "c/d"])
        self.assertEqual(args.owner, ["sabas0ba"])
        self.assertEqual(args.local, ["/path/to/clone"])
        self.assertEqual((args.since, args.until), ("2026-08-10", "2026-10-05"))

    def test_prepare_flags(self) -> None:
        args = self.parser.parse_args(["prepare", "--only", "a/b/pr-7", "--force", "--dry-run"])
        self.assertEqual(args.only, ["a/b/pr-7"])
        self.assertTrue(args.force)
        self.assertTrue(args.dry_run)

    def test_render_default_formats(self) -> None:
        args = self.parser.parse_args(["render"])
        self.assertEqual(args.formats, ["html", "ascii", "mermaid"])

    def test_render_format_subset(self) -> None:
        args = self.parser.parse_args(["render", "--format", "ascii,html"])
        self.assertEqual(args.formats, ["ascii", "html"])

    def test_render_unknown_format_is_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            self.parser.parse_args(["render", "--format", "pdf"])
        self.assertEqual(raised.exception.code, cli.EXIT_USAGE)

    def test_missing_subcommand_is_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            self.parser.parse_args([])
        self.assertEqual(raised.exception.code, cli.EXIT_USAGE)


class ParseFormatsTest(unittest.TestCase):
    def test_deduplicates_and_ignores_blank(self) -> None:
        self.assertEqual(cli.parse_formats("html, ,html,mermaid"), ["html", "mermaid"])

    def test_empty_is_error(self) -> None:
        with self.assertRaises(cli.argparse.ArgumentTypeError):
            cli.parse_formats(",")


class MainTest(unittest.TestCase):
    def test_version(self) -> None:
        stdout = io.StringIO()
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stdout(stdout):
            cli.main(["--version"])
        self.assertEqual(raised.exception.code, cli.EXIT_OK)
        self.assertEqual(stdout.getvalue().strip(), f"devtrend {__version__}")

    def test_unimplemented_subcommand_fails_explicitly(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.main(["check"])
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("未実装", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()


class RenderCommandTest(unittest.TestCase):
    def test_render_writes_requested_formats(self) -> None:
        import tempfile
        from pathlib import Path

        from tests.support import FIXTURES_DIR

        # 一時ファイルはリポジトリ内の .work/ に置く (docs/development.md)。
        work_dir = Path(__file__).resolve().parents[1] / ".work"
        work_dir.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = cli.main(
                    [
                        "--out", tmp,
                        "render",
                        "--data", str(FIXTURES_DIR / "sample.json"),
                        "--format", "ascii,mermaid",
                        "--since", "2026-09-01",
                    ]
                )
            self.assertEqual(code, cli.EXIT_OK)
            self.assertTrue((Path(tmp) / "report.txt").is_file())
            self.assertTrue((Path(tmp) / "report.md").is_file())
            self.assertFalse((Path(tmp) / "report.html").exists())
            self.assertIn("2026-09-01 .. 2026-10-05", (Path(tmp) / "report.txt").read_text(encoding="utf-8"))

    def test_render_missing_data_fails(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.main(["--out", ".work/none", "render", "--data", ".work/does-not-exist.json"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("正規化 JSON がない", stderr.getvalue())
