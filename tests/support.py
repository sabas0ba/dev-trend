"""テスト間で共有する fixture の読み込みと期待値ファイルの比較。"""

from __future__ import annotations

import copy
import json
import os
import unittest
from pathlib import Path
from typing import Any

from devtrend.model import Report, report_from_dict
from devtrend.summary import Summary

TESTS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = TESTS_DIR / "fixtures"
EXPECTED_DIR = TESTS_DIR / "expected"

# 期待値ファイルを更新する場合に設定する。通常の実行では比較のみを行う。
UPDATE_EXPECTED_ENV = "DEVTREND_UPDATE_EXPECTED"


def load_fixture_dict(name: str = "sample.json") -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def load_fixture(name: str = "sample.json") -> Report:
    return report_from_dict(load_fixture_dict(name))


def mutated_fixture(mutate) -> dict[str, Any]:
    """fixture の複製に `mutate(data)` を適用して返す。検証エラーのケースを作るために使う。"""
    data = copy.deepcopy(load_fixture_dict())
    mutate(data)
    return data


class ExpectedFileMixin(unittest.TestCase):
    def assert_matches_expected(self, actual: str, name: str) -> None:
        path = EXPECTED_DIR / name
        if os.environ.get(UPDATE_EXPECTED_ENV) == "1":
            path.write_text(actual, encoding="utf-8")
        self.assertTrue(path.is_file(), f"期待値ファイルがない: {path} ({UPDATE_EXPECTED_ENV}=1 で生成する)")
        expected = path.read_text(encoding="utf-8")
        if actual != expected:
            self.assertEqual(actual.splitlines(), expected.splitlines(), f"{name} が期待値と一致しない")
            self.assertEqual(actual, expected, f"{name} が期待値と一致しない (改行の差)")


def sample_summaries() -> dict[str, Summary]:
    """fixture の一部の項目に付ける要約。要約の無い項目が混在する状態を再現する。"""
    return {
        "sample-user/vrc_sabatools/pr-15": Summary(
            key="sample-user/vrc_sabatools/pr-15",
            input_hash="1111111111111111111111111111111111111111111111111111111111111115",
            development="ワールド用ライトベイク設定の一括適用を追加。Editor/Bake 配下が中心。",
            discussion="既存設定を上書きするかの扱いが未決。dry-run 追加の提案あり (コメント 5 件)。",
            generated_by="agent-sample",
        ),
        "sample-user/texloom/pr-7": Summary(
            key="sample-user/texloom/pr-7",
            input_hash="2222222222222222222222222222222222222222222222222222222222222207",
            development="タイリング可能なノイズ出力を追加。src/tiling 配下が中心。",
            discussion="境界の補間方式が未決。",
        ),
    }


class RecordedTransport:
    """記録済みの応答で GitHub API を模す。未知の URL は失敗させ、取得した URL を記録する。"""

    def __init__(self, recording: dict[str, Any]) -> None:
        self.recording = recording
        self.requests: list[Any] = []

    @staticmethod
    def from_fixture(name: str) -> "RecordedTransport":
        return RecordedTransport(json.loads((FIXTURES_DIR / "github" / name).read_text(encoding="utf-8")))

    def __call__(self, request: Any) -> Any:
        from devtrend.github.client import Response

        self.requests.append(request)
        url = request.full_url
        if url not in self.recording:
            raise AssertionError(f"記録にない要求: {url}")
        entry = self.recording[url]
        body = entry.get("body", {})
        raw = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
        return Response(entry.get("status", 200), entry.get("headers", {}), raw)

    def urls(self) -> list[str]:
        return [r.full_url for r in self.requests]


def unrelated_history_transport(*, open_pr: bool = False) -> RecordedTransport:
    """独立した履歴と通常の branch が混在する、実在の記録に依存しない応答を使う。"""
    transport = RecordedTransport.from_fixture("unrelated.json")
    if open_pr:
        root = "https://api.github.com/repos/example/project"
        sha = "2" * 40
        transport.recording[f"{root}/pulls?direction=desc&per_page=100&sort=updated&state=all"]["body"] = [
            {
                "number": 1,
                "title": "Synthetic example",
                "body": "Synthetic discussion.",
                "head": {"ref": "feature/active", "sha": sha},
                "base": {"ref": "main"},
                "created_at": "2026-09-01T00:00:00Z",
                "updated_at": "2026-09-02T00:00:00Z",
            }
        ]
        compare = transport.recording[f"{root}/compare/main...feature/active?per_page=100"]["body"]
        transport.recording[f"{root}/pulls/1/commits?per_page=100"] = {"body": compare["commits"]}
        transport.recording[f"{root}/compare/main...{sha}?per_page=100"] = {
            "status": 404,
            "body": {"message": f"No common ancestor between main and {sha}."},
        }
        for path in ("issues/1/comments", "pulls/1/comments", "pulls/1/reviews"):
            transport.recording[f"{root}/{path}?per_page=100"] = {"body": []}
        transport.recording[f"{root}/issues/1/comments?per_page=100"]["body"] = [
            {
                "user": {"login": "example-reviewer"},
                "created_at": "2026-09-02T01:00:00Z",
                "body": "Synthetic review comment.",
            }
        ]
    return transport
