"""リポジトリの構成が開発規約 (docs/development.md) を満たすことを検証する。

固定の重複や外部 action の未固定は、人手の確認では見落としやすいため検査で担保する。
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# `uses: owner/repo@<40 桁 SHA> # vX.Y.Z` の形だけを許容する。タグは再割り当てが可能で固定にならない。
PINNED_USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)@([0-9a-f]{40})\s*#\s*v\d+(?:\.\d+)*\s*$")
ANY_USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)\s*(?:#.*)?$")
NIXPKGS_URL = re.compile(r'nixpkgs\.url\s*=\s*"github:NixOS/nixpkgs/([0-9a-f]{40})"')


def workflow_files() -> list[Path]:
    return sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def action_files() -> list[Path]:
    # 利用側から呼ばれる composite action。直下と 1 階層下の action.yml を対象にする。
    return sorted([ROOT / "action.yml", *ROOT.glob("*/action.yml")])


class PythonVersionTest(unittest.TestCase):
    def test_python_version_file_is_exact_patch(self) -> None:
        version = (ROOT / ".python-version").read_text(encoding="utf-8")
        self.assertRegex(version, r"^\d+\.\d+\.\d+\n$")

    def test_workflows_use_python_version_file(self) -> None:
        # 版を workflow に書くと .python-version との二重管理になるため、ファイル参照に限る。
        for path in workflow_files():
            text = path.read_text(encoding="utf-8")
            if "actions/setup-python@" not in text:
                continue
            with self.subTest(workflow=path.name):
                self.assertNotIn("python-version:", text)
                self.assertIn("python-version-file: .python-version", text)

    def test_actions_use_python_version_file(self) -> None:
        # composite action は利用側リポジトリで動くため、ツール側のファイルを action_path 経由で参照する。
        for path in action_files():
            text = path.read_text(encoding="utf-8")
            if "actions/setup-python@" not in text:
                continue
            with self.subTest(action=path.relative_to(ROOT)):
                self.assertNotIn("python-version:", text)
                self.assertIn("python-version-file: ${{ github.action_path }}/.python-version", text)


class ActionPinTest(unittest.TestCase):
    def test_workflows_exist(self) -> None:
        self.assertTrue(workflow_files())

    def test_composite_actions_exist(self) -> None:
        names = [str(p.relative_to(ROOT)) for p in action_files()]
        self.assertEqual(names, ["action.yml", "data-branch/action.yml"])
        for path in action_files():
            with self.subTest(action=path.name):
                self.assertIn("using: composite", path.read_text(encoding="utf-8"))

    def test_every_action_is_pinned_to_commit_sha(self) -> None:
        for path in [*workflow_files(), *action_files()]:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if not ANY_USES.match(line):
                    continue
                with self.subTest(workflow=path.name, line=number):
                    self.assertRegex(line, PINNED_USES)


class FlakePinTest(unittest.TestCase):
    def test_flake_input_matches_lock(self) -> None:
        flake = (ROOT / "flake.nix").read_text(encoding="utf-8")
        match = NIXPKGS_URL.search(flake)
        self.assertIsNotNone(match, "flake.nix の nixpkgs.url が 40 桁の rev で固定されていない")
        lock = json.loads((ROOT / "flake.lock").read_text(encoding="utf-8"))
        locked = lock["nodes"]["nixpkgs"]["locked"]
        self.assertEqual(locked["rev"], match.group(1))
        self.assertEqual(lock["nodes"]["root"]["inputs"], {"nixpkgs": "nixpkgs"})


class ScriptTest(unittest.TestCase):
    def test_scripts_are_strict_and_executable(self) -> None:
        scripts = sorted((ROOT / "scripts").glob("*.sh"))
        self.assertTrue(scripts)
        for path in scripts:
            with self.subTest(script=path.name):
                lines = path.read_text(encoding="utf-8").splitlines()
                self.assertEqual(lines[0], "#!/usr/bin/env bash")
                self.assertIn("set -euo pipefail", lines)
                self.assertTrue(path.stat().st_mode & 0o100, "実行権限がない")


class LayoutTest(unittest.TestCase):
    def test_work_directory_is_ignored(self) -> None:
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".work/", ignored)

    def test_agent_instructions_entry_points(self) -> None:
        # CLAUDE.md は AGENTS.md を参照する入口に限り、独自の指示を持たない。
        claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("@AGENTS.md", claude)
        self.assertTrue((ROOT / "AGENTS.md").is_file())


if __name__ == "__main__":
    unittest.main()
