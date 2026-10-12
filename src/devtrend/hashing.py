"""要約の再生成要否を決める input_hash。collect と prepare が同じ関数を使う。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Final

# 指示書 (requests/INSTRUCTIONS.md) の版。文面を変えたら上げ、全項目を再依頼の対象にする。
INSTRUCTIONS_VERSION: Final = 1


def compute_input_hash(
    head_sha: str,
    body: str,
    updated_at: datetime | None,
    language: str,
    instructions_version: int = INSTRUCTIONS_VERSION,
) -> str:
    material = {
        "head_sha": head_sha,
        "body": body,
        "updated_at": None if updated_at is None else updated_at.astimezone(timezone.utc).isoformat(),
        "language": language,
        "instructions_version": instructions_version,
    }
    canonical = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
