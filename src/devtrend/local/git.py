"""git コマンドの実行と出力の解析。

使うのは参照系の subcommand (rev-parse、remote get-url、symbolic-ref、for-each-ref、merge-base、
rev-list、log) だけである。fetch、checkout など refs と作業ツリーを変更する操作は行わない。
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Final

# ログの区切り。件名に現れない制御文字を使う。
_FIELD: Final = "\x1f"
_RECORD: Final = "\x1e"

# GitHub の remote URL。https、ssh (scp 形式と URL 形式) に対応する。
_GITHUB_URL: Final = re.compile(
    r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)(?P<owner>[A-Za-z0-9_.-]+)/(?P<name>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class LogEntry:
    sha: str
    date: date
    subject: str
    additions: int
    deletions: int
    files: tuple[tuple[str, int], ...]
    author: str | None = None


class Git:
    """1 つの clone に対する読み取り。`path` は clone 内の任意のディレクトリでよい。"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def run(self, *args: str) -> str:
        env = {
            **os.environ,
            "LC_ALL": "C",
            # ユーザや system の設定 (alias、pager、hook 等) に依存しない。
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_PAGER": "cat",
            "GIT_TERMINAL_PROMPT": "0",
        }
        try:
            result = subprocess.run(
                ["git", "-C", str(self.path), "--no-optional-locks", *args],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
        except FileNotFoundError as error:
            raise GitError("git コマンドが見つからない") from error
        if result.returncode != 0:
            message = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else f"exit {result.returncode}"
            raise GitError(f"git {' '.join(args)}: {message}")
        return result.stdout

    def try_run(self, *args: str) -> str | None:
        try:
            return self.run(*args)
        except GitError:
            return None

    def toplevel(self) -> Path:
        return Path(self.run("rev-parse", "--show-toplevel").strip())

    def remote_url(self, remote: str = "origin") -> str | None:
        output = self.try_run("remote", "get-url", remote)
        return None if output is None else output.strip()

    def ref_exists(self, ref: str) -> bool:
        return self.try_run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") is not None

    def rev_parse(self, ref: str) -> str:
        return self.run("rev-parse", "--verify", f"{ref}^{{commit}}").strip()

    def local_branches(self) -> list[tuple[str, str]]:
        """(branch 名, head SHA) の一覧。"""
        output = self.run("for-each-ref", "refs/heads", "--format=%(refname:short)%09%(objectname)")
        branches: list[tuple[str, str]] = []
        for line in output.splitlines():
            name, _, sha = line.partition("\t")
            if name and sha:
                branches.append((name, sha))
        return branches

    def default_branch(self) -> str | None:
        """origin/HEAD が指す branch。無ければ main、master の順に存在する local branch。"""
        output = self.try_run("symbolic-ref", "-q", "refs/remotes/origin/HEAD")
        if output:
            return output.strip().removeprefix("refs/remotes/origin/")
        for candidate in ("main", "master"):
            if self.ref_exists(f"refs/heads/{candidate}"):
                return candidate
        return None

    def ahead_behind(self, base: str, branch: str) -> tuple[int, int]:
        output = self.run("rev-list", "--left-right", "--count", f"{base}...{branch}")
        behind, ahead = (int(v) for v in output.split())
        return ahead, behind

    def rev_list(self, spec: str) -> list[str]:
        return [line.strip() for line in self.run("rev-list", spec).splitlines() if line.strip()]

    def log(self, spec: str, *extra: str) -> list[LogEntry]:
        """コミットごとの日付、件名、作成者、numstat。merge commit の差分は 1 親目に対するもの。"""
        output = self.run(
            "log",
            f"--format={_RECORD}%H{_FIELD}%aI{_FIELD}%s{_FIELD}%an",
            "--numstat",
            "--no-renames",
            # 既定では merge commit に numstat が付かないため、1 親目との差分を明示する。
            "--diff-merges=first-parent",
            spec,
            *extra,
        )
        entries: list[LogEntry] = []
        for record in output.split(_RECORD):
            if not record.strip():
                continue
            header, _, body = record.partition("\n")
            sha, raw_date, subject, raw_author = (header.split(_FIELD) + ["", "", ""])[:4]
            files: list[tuple[str, int]] = []
            additions = deletions = 0
            for line in body.splitlines():
                parts = line.split("\t")
                if len(parts) != 3:
                    continue
                added, deleted, path = parts
                # バイナリは `-` で示される。行数に数えないがパスは変更ファイルとして残す。
                add = int(added) if added.isdigit() else 0
                delete = int(deleted) if deleted.isdigit() else 0
                additions += add
                deletions += delete
                files.append((path, add + delete))
            entries.append(
                LogEntry(
                    sha=sha.strip(),
                    date=_parse_date(raw_date.strip()),
                    subject=subject.strip(),
                    additions=additions,
                    deletions=deletions,
                    files=tuple(files),
                    author=raw_author.strip() or None,
                )
            )
        return entries


def _parse_date(text: str) -> date:
    try:
        return datetime.fromisoformat(text).date()
    except ValueError as error:
        raise GitError(f"日付の形式が不正: {text!r}") from error


def parse_github_remote(url: str) -> str | None:
    """remote URL から `owner/name` を取り出す。GitHub 以外は None。"""
    match = _GITHUB_URL.match(url.strip())
    if match is None:
        return None
    return f"{match.group('owner')}/{match.group('name')}"
