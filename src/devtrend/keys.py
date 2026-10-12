"""項目 key とファイル名・識別子の相互変換。

key は `owner/name/pr-7` のように `/` を含む。ファイル名と HTML の id に使うため、
パスの逸脱 (`..`、先頭 `/`) が起きない 1 対 1 の変換を定める。
"""

from __future__ import annotations

import re
from typing import Final

# key に許容する文字。GitHub の owner / repo / branch 名に現れる範囲に `/` を加えたもの。
_KEY_PATTERN: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")

# ファイル名にそのまま残す文字。これ以外は `%XX` に符号化する。
_SAFE_CHARS: Final = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.")

# `/` の置換。`_` 自体は `%5F` に符号化するため、`__` が元の key に由来することはない。
_SEPARATOR: Final = "__"


class KeyError_(ValueError):
    """key が仕様に適合しない場合に送出する。"""


def validate_key(key: str) -> str:
    if not _KEY_PATTERN.match(key):
        raise KeyError_(f"key に使えない文字を含む: {key!r}")
    segments = key.split("/")
    if len(segments) < 3:
        raise KeyError_(f"key は owner/name/item の 3 要素以上が必要: {key!r}")
    if any(segment in ("", ".", "..") for segment in segments):
        raise KeyError_(f"key に空または相対参照の要素を含む: {key!r}")
    return key


def key_to_filename(key: str) -> str:
    """key を単一のファイル名 (拡張子なし) に変換する。ディレクトリ区切りを含まない。"""
    validate_key(key)
    parts: list[str] = []
    for segment in key.split("/"):
        encoded = "".join(
            char if (char in _SAFE_CHARS and char != "_") else f"%{ord(char):02X}" for char in segment
        )
        parts.append(encoded)
    return _SEPARATOR.join(parts)


def filename_to_key(name: str) -> str:
    """`key_to_filename` の逆変換。`/` や `..` を含む入力は復元後の検証で拒否する。"""
    if "/" in name or "\\" in name:
        raise KeyError_(f"ファイル名にパス区切りを含む: {name!r}")
    segments = []
    for part in name.split(_SEPARATOR):
        segments.append(re.sub(r"%([0-9A-F]{2})", lambda m: chr(int(m.group(1), 16)), part))
    return validate_key("/".join(segments))


def key_to_html_id(key: str) -> str:
    """HTML の id 属性に使う。空白と引用符を含まず、数字で始まらない。"""
    return "item-" + key_to_filename(key).replace("%", "_")
