"""抽出要約。ツールが決定的に生成し、文章要約が無くてもレポートを成立させる。"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from typing import Final

from devtrend.model import Extract

# Conventional Commits の type。これ以外の接頭辞と接頭辞なしは other に数える。
COMMIT_TYPES: Final = frozenset(
    {"feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert"}
)
_SUBJECT: Final = re.compile(r"^(?P<type>[a-z]+)(\([^)]*\))?!?:\s")

# 変更量の多いディレクトリの上位をこの数まで出す。
TOP_PATHS: Final = 3

# ディレクトリをこの深さで丸める。`src/tiling/noise.py` は `src/tiling` に数える。
PATH_DEPTH: Final = 2


def classify_subject(subject: str) -> str:
    match = _SUBJECT.match(subject.strip())
    if match and match.group("type") in COMMIT_TYPES:
        return match.group("type")
    return "other"


def directory_of(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    directory = parts[:-1][:PATH_DEPTH]
    return "/".join(directory) if directory else "."


def build_extract(subjects: Iterable[str], changed_files: Iterable[tuple[str, int]]) -> Extract:
    """`changed_files` は (パス, 変更行数) の列。同じパスは加算する。"""
    types = Counter(classify_subject(s) for s in subjects)
    by_directory: Counter[str] = Counter()
    for path, changes in changed_files:
        by_directory[directory_of(path)] += changes
    ranked = sorted(by_directory.items(), key=lambda kv: (-kv[1], kv[0]))
    return Extract(
        commit_types=dict(sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))),
        top_paths=tuple(name for name, _ in ranked[:TOP_PATHS]),
    )
