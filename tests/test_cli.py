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

    def test_missing_data_is_reported(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.main(["--out", ".work/none", "check"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("正規化 JSON がない", stderr.getvalue())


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


class CollectCommandTest(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile
        from pathlib import Path

        work_dir = Path(__file__).resolve().parents[1] / ".work"
        work_dir.mkdir(exist_ok=True)
        self._tmp = tempfile.TemporaryDirectory(dir=work_dir)
        self.out = Path(self._tmp.name)
        # リポジトリ直下の dev-trend.toml (実運用の対象設定) を読まないよう、空の設定を明示する。
        self.empty_config = self.out / "empty.toml"
        self.empty_config.write_text("", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, argv, transport=None):
        from datetime import date, datetime, timezone

        from devtrend.github.client import GitHubClient
        from tests.support import RecordedTransport

        transport = transport or RecordedTransport.from_fixture("texloom.json")
        factory = lambda token: GitHubClient(token=token, transport=transport, sleep=lambda _s: None)  # noqa: E731
        if "--config" not in argv:
            argv = ["--config", str(self.empty_config), *argv]
        args = cli.build_parser().parse_args(["--out", str(self.out), *argv])
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.run_collect(
                args,
                client_factory=factory,
                today=date(2026, 10, 5),
                now=datetime(2026, 10, 5, 1, 2, 3, tzinfo=timezone.utc),
            )
        return code, stderr.getvalue(), transport

    def test_collect_writes_data_json(self) -> None:
        import json

        code, log, _ = self._run(["collect", "--repo", "sample-user/texloom", "--since", "2026-08-31"])
        self.assertEqual(code, cli.EXIT_OK, log)
        data = json.loads((self.out / "data.json").read_text(encoding="utf-8"))
        self.assertEqual(data["range"], {"start": "2026-08-31", "end": "2026-10-05"})
        self.assertEqual([r["id"] for r in data["repos"]], ["sample-user/texloom"])
        self.assertEqual(len(data["repos"][0]["items"]), 3)
        self.assertIn("collect sample-user/texloom: 3 items", log)
        self.assertNotIn("secret", log)

    def test_unrelated_histories_allow_collect_prepare_and_render(self) -> None:
        from devtrend.model import load_report
        from tests.support import unrelated_history_transport

        code, log, _ = self._run(
            ["collect", "--repo", "example/project", "--since", "2026-08-31"],
            transport=unrelated_history_transport(open_pr=True),
        )
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertIn("warning:", log)
        self.assertIn("archive/history", log)
        self.assertIn("PR #1", log)
        report = load_report(self.out / "data.json")
        self.assertEqual(len(report.items()), 1)
        item = report.repos[0].items[0]
        self.assertEqual((item.ahead, item.behind), (None, None))
        self.assertNotIn("warning:", (self.out / "data.json").read_text(encoding="utf-8"))
        for command in ("prepare", "render"):
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    cli.main(["--config", str(self.empty_config), "--out", str(self.out), command]),
                    cli.EXIT_OK,
                )
        self.assertTrue((self.out / "requests" / "manifest.json").is_file())
        for name in ("report.html", "report.txt", "report.md"):
            self.assertTrue((self.out / name).is_file())

    def test_default_range_is_recent_weeks(self) -> None:
        from datetime import date

        bounds = cli.default_range(8, date(2026, 10, 5))
        self.assertEqual((bounds.start, bounds.end), (date(2026, 8, 17), date(2026, 10, 5)))
        bounds = cli.default_range(1, date(2026, 10, 7))
        self.assertEqual((bounds.start, bounds.end), (date(2026, 10, 5), date(2026, 10, 7)))

    def test_owner_targets_and_exclude_from_config(self) -> None:
        (self.out / "dev-trend.toml").write_text(
            '[targets]\nowners = ["sample-user"]\nexclude = ["sample-user/vrc_sabatools"]\n', encoding="utf-8"
        )
        code, log, transport = self._run(
            ["--config", str(self.out / "dev-trend.toml"), "collect", "--since", "2026-08-31"]
        )
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertFalse(any("vrc_sabatools" in url for url in transport.urls()))

    def test_no_targets_is_error(self) -> None:
        code, log, _ = self._run(["collect"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("対象がない", log)

    def test_local_only_collection(self) -> None:
        import json

        from tests.gitfixture import build_clone

        clone = build_clone(self.out / "clone", remote_url=None)
        code, log, transport = self._run(["collect", "--local", str(clone), "--since", "2026-08-31"])
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertEqual(transport.requests, [])
        data = json.loads((self.out / "data.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in data["repos"]], ["local/clone"])
        self.assertTrue(all(i["state"] == "local" for i in data["repos"][0]["items"]))

    def test_github_and_local_are_merged(self) -> None:
        import json

        from tests.gitfixture import build_clone

        clone = build_clone(self.out / "clone", remote_url="https://github.com/sample-user/texloom.git")
        code, log, _ = self._run(
            ["collect", "--repo", "sample-user/texloom", "--local", str(clone), "--since", "2026-08-31"]
        )
        self.assertEqual(code, cli.EXIT_OK, log)
        data = json.loads((self.out / "data.json").read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in data["repos"]], ["sample-user/texloom"])
        by_key = {i["key"]: i for i in data["repos"][0]["items"]}
        # 記録済み応答の PR 7 とローカルの feat/tiling はコミットを共有しないため、別項目として残る。
        self.assertEqual(by_key["sample-user/texloom/pr-7"]["sources"], ["github"])
        self.assertEqual(by_key["sample-user/texloom/branch-feat-2Ftiling"]["state"], "local")
        self.assertEqual(by_key["sample-user/texloom/branch-exp-2Flocal--only"]["state"], "local")
        self.assertEqual(data["repos"][0]["weekly_commits"][0], {"week": "2026-08-31", "count": 2})

    def test_nonexistent_local_path_is_error(self) -> None:
        code, log, _ = self._run(["collect", "--local", str(self.out / "nope")])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("nope", log)

    def test_missing_explicit_config_is_error(self) -> None:
        code, log, _ = self._run(["--config", str(self.out / "nope.toml"), "collect", "--repo", "a/b"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("設定ファイルがない", log)

    def test_private_repo_error_is_reported(self) -> None:
        code, log, _ = self._run(["collect", "--repo", "sample-user/secret", "--since", "2026-08-31"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("private", log)


class PrepareAndCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path

        from tests.support import FIXTURES_DIR

        work_dir = Path(__file__).resolve().parents[1] / ".work"
        work_dir.mkdir(exist_ok=True)
        self._tmp = tempfile.TemporaryDirectory(dir=work_dir)
        self.out = Path(self._tmp.name)
        shutil.copy(FIXTURES_DIR / "sample.json", self.out / "data.json")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(["--out", str(self.out), *argv])
        return code, stdout.getvalue(), stderr.getvalue()

    def _write_summary(self, key: str, **overrides) -> None:
        import json

        from devtrend.summaries import summary_path

        item = next(i for _r, i in __import__("devtrend.model", fromlist=["load_report"]).load_report(self.out / "data.json").items() if i.key == key)
        data = {"schema_version": 1, "key": key, "input_hash": item.input_hash, "development": "開発の要約。"}
        data.update(overrides)
        (self.out / "summaries").mkdir(exist_ok=True)
        summary_path(self.out / "summaries", key).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_prepare_dry_run_lists_without_writing(self) -> None:
        code, out, err = self._run(["prepare", "--dry-run"])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(out.count("missing "), 8)
        self.assertFalse((self.out / "requests").exists())

    def test_prepare_writes_bundle_and_render_adopts_summary(self) -> None:
        self._write_summary("sample-user/texloom/pr-7", discussion="議論の要約。")
        code, out, err = self._run(["prepare"])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertIn("(7 件)", err)
        self.assertTrue((self.out / "requests" / "manifest.json").is_file())
        self.assertFalse((self.out / "requests" / "context" / "sample-user__texloom__pr-7.md").exists())

        code, out, err = self._run(["render", "--format", "ascii"])
        self.assertEqual(code, cli.EXIT_OK, err)
        text = (self.out / "report.txt").read_text(encoding="utf-8")
        self.assertIn("開発: 開発の要約。", text)
        self.assertIn("議論: 議論の要約。", text)

    def test_invalid_summary_is_reported_and_not_adopted(self) -> None:
        self._write_summary("sample-user/texloom/pr-7", development="x" * 500)
        code, out, err = self._run(["render", "--format", "ascii"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIn("warning: 要約結果を採用しない", err)
        self.assertNotIn("開発: x", (self.out / "report.txt").read_text(encoding="utf-8"))

        code, out, err = self._run(["check"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("invalid: 1", out)

        code, out, err = self._run(["prepare", "--dry-run"])
        self.assertIn("invalid  sample-user/texloom/pr-7", out)

    def test_prepare_honors_summaries_dir(self) -> None:
        import json

        cache = self.out / "cache"
        code, out, err = self._run(["prepare", "--summaries", str(cache), "--only", "sample-user/texloom/pr-7"])
        self.assertEqual(code, cli.EXIT_OK, err)
        manifest = json.loads((self.out / "requests" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["items"][0]["output"], str(cache / "sample-user__texloom__pr-7.json"))
        self.assertTrue((self.out / "requests" / "context" / "sample-user__texloom__pr-7.md").is_file())
        self.assertTrue(cache.is_dir())

    def test_check_passes_when_all_files_are_valid(self) -> None:
        self._write_summary("sample-user/texloom/pr-7")
        code, out, err = self._run(["check"])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertIn("valid: 1 / 8", out)
        self.assertIn("missing  sample-user/texloom/pr-4", out)


class SnapshotCommandTest(CollectCommandTest):
    def test_unrelated_branch_is_not_restored_from_snapshots(self) -> None:
        import copy
        from dataclasses import replace
        from datetime import date, datetime, timezone

        from devtrend.github.client import GitHubClient
        from devtrend.github.collector import CollectOptions, collect_repo
        from devtrend.model import DateRange, Report, load_report
        from devtrend.snapshot import write_snapshot
        from tests.support import unrelated_history_transport

        root = "https://api.github.com/repos/example/project"
        key = "example/project/branch-archive-2Fhistory"
        bounds = DateRange(date(2026, 8, 31), date(2026, 10, 5))
        previous = unrelated_history_transport()
        response = copy.deepcopy(previous.recording[f"{root}/compare/main...feature/active?per_page=100"])
        response["body"]["commits"][0]["sha"] = "3" * 40
        response["body"]["behind_by"] = 4
        previous.recording[f"{root}/compare/main...archive/history?per_page=100"] = response
        previous.recording[f"{root}/commits/{'3' * 40}?per_page=100"] = previous.recording[
            f"{root}/commits/{'2' * 40}?per_page=100"
        ]
        repo = collect_repo(GitHubClient(token=None, transport=previous), "example/project", CollectOptions(range=bounds))
        skipped = next(item for item in repo.items if item.key == key)
        deleted = replace(skipped, key="example/project/branch-feature-2Fdeleted", branch="feature/deleted")
        repo = replace(repo, items=repo.items + (deleted,))
        old = Report(generated_at=datetime(2026, 9, 28, tzinfo=timezone.utc), range=bounds, repos=(repo,))

        for read_only, week in ((False, date(2026, 9, 28)), (True, date(2026, 9, 28)), (True, date(2026, 10, 5))):
            with self.subTest(read_only=read_only, week=week):
                directory = self.out / f"snap-{read_only}-{week}"
                path = write_snapshot(directory, old, week)
                before = path.read_bytes()
                args = [
                    "collect", "--repo", "example/project", "--since", "2026-08-31",
                    "--snapshots", str(directory),
                ]
                if read_only:
                    args.append("--snapshots-read-only")
                current = unrelated_history_transport()
                branches = current.recording[f"{root}/branches?per_page=100"]["body"]
                next(branch for branch in branches if branch["name"] == "archive/history")["commit"]["sha"] = "4" * 40
                code, log, _ = self._run(args, transport=current)
                self.assertEqual(code, cli.EXIT_OK, log)
                self.assertIn("archive/history", log)
                result = load_report(self.out / "data.json")
                self.assertIsNone(result.find_item(key))
                self.assertIsNotNone(result.find_item("example/project/branch-feature-2Factive"))
                recovered = result.find_item(deleted.key)
                self.assertIsNotNone(recovered)
                self.assertEqual((recovered.commits, recovered.ahead, recovered.behind), (deleted.commits, deleted.ahead, deleted.behind))
                self.assertEqual(result.repos[0].weekly_commits, repo.weekly_commits)
                self.assertEqual(path.read_bytes(), before)
                if read_only:
                    self.assertEqual(list(directory.glob("*.json")), [path])
                else:
                    saved = load_report(directory / "2026-10-05.json")
                    self.assertIsNone(saved.find_item(key))

    def test_snapshots_accumulate_across_runs(self) -> None:
        import json
        from datetime import date

        (self.out / "dev-trend.toml").write_text("[snapshot]\nenabled = true\nkeep_weeks = 4\n", encoding="utf-8")
        # 記録済み応答は 2026-10-05 までの期間に対するものなので、期間を固定し today だけを進める。
        argv = [
            "--config", str(self.out / "dev-trend.toml"),
            "collect", "--repo", "sample-user/texloom", "--since", "2026-08-31", "--until", "2026-10-05",
        ]
        code, log, _ = self._run(argv)
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertIn("snapshot -> ", log)
        names = sorted(p.name for p in (self.out / "snapshots").glob("*.json"))
        self.assertEqual(names, ["2026-10-05.json"])

        # 翌週の実行は前週のスナップショットを統合し、open PR の推移が 2 点になる。
        from datetime import datetime, timezone

        from devtrend.github.client import GitHubClient
        from tests.support import RecordedTransport

        transport = RecordedTransport.from_fixture("texloom.json")
        args = cli.build_parser().parse_args(["--out", str(self.out), *argv])
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.run_collect(
                args,
                client_factory=lambda token: GitHubClient(token=token, transport=transport, sleep=lambda _s: None),
                today=date(2026, 10, 12),
                now=datetime(2026, 10, 12, tzinfo=timezone.utc),
            )
        self.assertEqual(code, cli.EXIT_OK, stderr.getvalue())
        self.assertIn("snapshots: 1 件を統合", stderr.getvalue())
        data = json.loads((self.out / "data.json").read_text(encoding="utf-8"))
        pr7 = next(i for i in data["repos"][0]["items"] if i["key"] == "sample-user/texloom/pr-7")
        self.assertEqual([h["date"] for h in pr7["history"]], ["2026-10-05", "2026-10-12"])
        names = sorted(p.name for p in (self.out / "snapshots").glob("*.json"))
        self.assertEqual(names, ["2026-10-05.json", "2026-10-12.json"])

    def test_read_only_does_not_write(self) -> None:
        code, log, _ = self._run(
            ["collect", "--repo", "sample-user/texloom", "--since", "2026-08-31", "--snapshots", str(self.out / "snap"), "--snapshots-read-only"]
        )
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertFalse((self.out / "snap").exists())
        self.assertNotIn("snapshot -> ", log)

    def test_read_only_reads_current_week_file(self) -> None:
        import json
        from dataclasses import replace
        from datetime import date

        from devtrend.snapshot import write_snapshot
        from tests.support import load_fixture

        # data ブランチ相当のディレクトリに、今週の記録として消えた branch を含む fixture を置く。
        recorded = load_fixture()
        gone = replace(recorded.repos[1], items=tuple(i for i in recorded.repos[1].items if i.key == "sample-user/texloom/pr-4"))
        write_snapshot(self.out / "snap", replace(recorded, repos=(gone,)), date(2026, 10, 5))
        code, log, _ = self._run(
            ["collect", "--repo", "sample-user/texloom", "--since", "2026-08-31", "--snapshots", str(self.out / "snap"), "--snapshots-read-only"]
        )
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertIn("snapshots: 1 件を統合", log)
        data = json.loads((self.out / "data.json").read_text(encoding="utf-8"))
        keys = {i["key"] for i in data["repos"][0]["items"]}
        self.assertIn("sample-user/texloom/pr-4", keys)
        pr7 = next(i for i in data["repos"][0]["items"] if i["key"] == "sample-user/texloom/pr-7")
        # 今週の記録と現在の値は同じ週なので 1 点にまとまる。
        self.assertEqual([h["date"] for h in pr7["history"]], ["2026-10-05"])

    def test_local_only_run_does_not_touch_snapshots(self) -> None:
        from tests.gitfixture import build_clone

        clone = build_clone(self.out / "clone", remote_url=None)
        snap = self.out / "snap"
        snap.mkdir()
        (snap / "2026-10-05.json").write_text("{}", encoding="utf-8")
        code, log, _ = self._run(["collect", "--local", str(clone), "--since", "2026-08-31", "--snapshots", str(snap)])
        self.assertEqual(code, cli.EXIT_OK, log)
        self.assertEqual((snap / "2026-10-05.json").read_text(encoding="utf-8"), "{}")
        self.assertIn("スナップショットの保存と統合を行わない", log)
