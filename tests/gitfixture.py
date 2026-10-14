"""テスト用の一時 git リポジトリ。ローカル clone の collector と統合の検証に使う。

構成 (日付は author / committer 共通):

- origin (bare) に main と feat/tiling を push 済み
- main: 09-01、09-02、09-10 の 3 コミットを push、09-20 の 1 コミットは未 push
- feat/tiling: 09-02 の main から分岐。09-05 を push、09-06 は未 push
- exp/local-only: 09-15 の 1 コミット。tracking branch なし
- old/stale: 06-01 の 1 コミット。期間外
- feat/merged: 09-11 の 1 コミットの後、09-12 に main を merge (merge commit を含む)。tracking branch なし
- main の 09-10 のコミットは author date 09-10、committer date 10-20 (rebase 相当)
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _git(cwd: Path, *args: str, when: str | None = None, authored: str | None = None) -> str:
    """`when` は committer date、`authored` は author date (省略時は when と同じ)。"""
    env = {
        **os.environ,
        "HOME": str(cwd),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "LC_ALL": "C",
    }
    if when:
        env["GIT_AUTHOR_DATE"] = f"{authored or when}T12:00:00+00:00"
        env["GIT_COMMITTER_DATE"] = f"{when}T12:00:00+00:00"
    result = subprocess.run(
        [
            "git",
            "-c", "user.name=tester",
            "-c", "user.email=tester@example.com",
            "-c", "init.defaultBranch=main",
            "-c", "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def _commit(repo: Path, path: str, text: str, subject: str, when: str, committed: str | None = None) -> None:
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", subject, when=committed or when, authored=when)


def build_clone(root: Path, remote_url: str | None) -> Path:
    """`root/work` に clone を作り、そのパスを返す。`remote_url` を与えると origin の URL を差し替える。"""
    root.mkdir(parents=True, exist_ok=True)
    bare = root / "origin.git"
    work = root / "work" if remote_url is not None else root
    if work != root:
        work.mkdir(exist_ok=True)
    _git(root, "init", "-q", "--bare", str(bare))
    _git(work, "init", "-q")
    _git(work, "remote", "add", "origin", str(bare))

    _commit(work, "README.md", "a\n", "docs: readme", "2026-09-01")
    _commit(work, "src/noise/fbm.py", "x = 1\n", "feat: fbm noise node", "2026-09-02")
    _git(work, "checkout", "-q", "-b", "feat/tiling")
    _commit(work, "src/tiling/noise.py", "t = 1\n", "feat: tileable noise output", "2026-09-05")
    _git(work, "checkout", "-q", "main")
    _commit(work, "src/noise/fbm.py", "x = 2\n", "fix: seed handling", "2026-09-10", committed="2026-10-20")
    _git(work, "push", "-q", "origin", "main", "feat/tiling")
    _git(work, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    # 未 push のコミットと、tracking の無い branch、期間外の branch。
    _commit(work, "docs/notes.md", "n\n", "docs: local notes", "2026-09-20")
    _git(work, "checkout", "-q", "feat/tiling")
    _commit(work, "src/tiling/seam.py", "s = 1\n", "feat: seam blending", "2026-09-06")
    _git(work, "checkout", "-q", "-b", "exp/local-only", "origin/main")
    _commit(work, "src/scratch.py", "z\n", "wip scratch", "2026-09-15")
    _git(work, "checkout", "-q", "-b", "old/stale", "origin/main")
    _commit(work, "old.txt", "o\n", "old experiment", "2026-06-01")
    _git(work, "checkout", "-q", "-b", "feat/merged", "feat/tiling")
    _commit(work, "src/merged.py", "m\n", "feat: before merge", "2026-09-11")
    _git(work, "merge", "-q", "--no-ff", "-m", "Merge main into feat/merged", "origin/main", when="2026-09-12")
    _git(work, "checkout", "-q", "main")

    if remote_url is not None:
        _git(work, "remote", "set-url", "origin", remote_url)
    else:
        _git(work, "remote", "remove", "origin")
        # remote が無い clone では origin/* が消えるため、local の main を基準にする。
    return work
