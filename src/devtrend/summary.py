"""外部エージェントが生成する要約結果のデータモデル。

読み込みと検証 (スキーマ、key、input_hash、文字数上限) は実装段階 4 で追加する。
renderer は検証済みの Summary だけを受け取る。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Summary:
    key: str
    input_hash: str
    development: str
    discussion: str | None = None
    generated_by: str | None = None
