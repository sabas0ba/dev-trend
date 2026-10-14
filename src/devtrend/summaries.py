"""要約結果 (summaries/<key>.json) の読み込みと検証。

外部エージェントが書いたファイルは信頼しない。スキーマ、ファイル名と key の一致、
正規化 JSON の項目との一致、input_hash の一致、文字数上限を検査し、不適合は採用しない。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from devtrend.keys import KeyError_, filename_to_key, key_to_filename
from devtrend.model import Report
from devtrend.summary import Summary

SCHEMA_VERSION: Final = 1
SUMMARIES_DIR: Final = "summaries"

_ALLOWED_KEYS: Final = frozenset({"schema_version", "key", "input_hash", "development", "discussion", "generated_by"})


@dataclass(frozen=True)
class SummaryProblem:
    path: Path
    key: str | None
    reason: str

    def __str__(self) -> str:
        who = self.key or self.path.name
        return f"{who}: {self.reason}"


@dataclass(frozen=True)
class SummaryLoad:
    valid: dict[str, Summary]
    problems: list[SummaryProblem]
    # 項目はあるが結果ファイルが無い key。prepare が依頼に載せる。
    missing: list[str]
    # 結果はあるが input_hash が現在の項目と一致しない key。再依頼の対象になる。
    stale: list[str]


def summary_path(directory: Path, key: str) -> Path:
    return directory / f"{key_to_filename(key)}.json"


def parse_summary(data: Any, max_chars: int) -> Summary:
    """スキーマに適合しない場合は ValueError にする。"""
    if not isinstance(data, Mapping):
        raise ValueError("object が必要")
    unknown = sorted(set(data) - _ALLOWED_KEYS)
    if unknown:
        raise ValueError(f"未知のフィールド: {', '.join(unknown)}")
    version = data.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != SCHEMA_VERSION:
        raise ValueError(f"schema_version は {SCHEMA_VERSION} が必要")
    key = data.get("key")
    input_hash = data.get("input_hash")
    development = data.get("development")
    if not isinstance(key, str) or not key:
        raise ValueError("key は空でない文字列が必要")
    if not isinstance(input_hash, str) or len(input_hash) != 64:
        raise ValueError("input_hash は 64 桁の文字列が必要")
    if not isinstance(development, str) or not development.strip():
        raise ValueError("development は空でない文字列が必要")
    if len(development) > max_chars:
        raise ValueError(f"development が上限 {max_chars} 文字を超える ({len(development)} 文字)")
    discussion = data.get("discussion")
    if discussion is not None:
        if not isinstance(discussion, str):
            raise ValueError("discussion は文字列が必要")
        if len(discussion) > max_chars:
            raise ValueError(f"discussion が上限 {max_chars} 文字を超える ({len(discussion)} 文字)")
        if not discussion.strip():
            discussion = None
    generated_by = data.get("generated_by")
    if generated_by is not None and not isinstance(generated_by, str):
        raise ValueError("generated_by は文字列が必要")
    return Summary(key=key, input_hash=input_hash, development=development, discussion=discussion, generated_by=generated_by)


def load_summaries(directory: Path, report: Report, max_chars: int) -> SummaryLoad:
    """ディレクトリ内の結果を検証し、採用できるものと問題の一覧を返す。ディレクトリが無ければ全項目が missing。"""
    items = {item.key: item for _repo, item in report.items()}
    valid: dict[str, Summary] = {}
    problems: list[SummaryProblem] = []
    stale: list[str] = []

    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            try:
                key = filename_to_key(path.stem)
            except KeyError_ as error:
                problems.append(SummaryProblem(path, None, f"ファイル名を key に戻せない: {error}"))
                continue
            # 正準でない名前 (`%2D` のような不要な符号化) は、同じ key の別名になり valid と stale が
            # 同時に立ちうるため拒否する。正準名は key ごとに 1 つなので重複も起きない。
            if path.stem != key_to_filename(key):
                problems.append(SummaryProblem(path, key, f"ファイル名が正準でない (期待: {key_to_filename(key)}.json)"))
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                summary = parse_summary(data, max_chars)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
                problems.append(SummaryProblem(path, key, f"不適合: {error}"))
                continue
            if summary.key != key:
                problems.append(SummaryProblem(path, key, f"key がファイル名と一致しない: {summary.key!r}"))
                continue
            item = items.get(key)
            if item is None:
                problems.append(SummaryProblem(path, key, "正規化 JSON に対応する項目がない"))
                continue
            if summary.input_hash != item.input_hash:
                stale.append(key)
                continue
            valid[key] = summary

    missing = [key for key in items if key not in valid and key not in stale]
    return SummaryLoad(valid=valid, problems=problems, missing=missing, stale=stale)
