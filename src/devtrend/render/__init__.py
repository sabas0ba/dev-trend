"""正規化 JSON と要約結果から 3 形式の出力を生成する。

ASCII と Mermaid は HTML の縮約版であり、同じ `ReportView` から描画する。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final

from devtrend.model import Report
from devtrend.render.ascii import render_ascii
from devtrend.render.common import ReportView
from devtrend.render.html import render_html
from devtrend.render.mermaid import render_mermaid
from devtrend.summary import Summary

# 形式名と出力ファイル名の対応。CLI と文書 (docs/spec.md) で同じ名前を使う。
OUTPUT_FILES: Final[Mapping[str, str]] = {
    "html": "report.html",
    "ascii": "report.txt",
    "mermaid": "report.md",
}

_RENDERERS = {
    "html": render_html,
    "ascii": render_ascii,
    "mermaid": render_mermaid,
}


def render_all(
    report: Report,
    formats: Iterable[str],
    summaries: Mapping[str, Summary] | None = None,
) -> dict[str, str]:
    """形式名から出力文字列への対応を返す。未知の形式は KeyError にする。"""
    view = ReportView.build(report, summaries or {})
    return {name: _RENDERERS[name](view) for name in formats}


__all__ = ["OUTPUT_FILES", "ReportView", "render_all", "render_ascii", "render_html", "render_mermaid"]
