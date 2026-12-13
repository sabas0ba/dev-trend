"""3 形式の出力を期待値ファイルと比較し、エスケープと縮尺の規則を検証する。

期待値の更新: DEVTREND_UPDATE_EXPECTED=1 make test
"""

from __future__ import annotations

import json
import math
import re
import unittest
from datetime import date

from devtrend.model import DateRange, report_from_dict
from devtrend.render import OUTPUT_FILES, ReportView, render_all
from devtrend.render.ascii import MAX_COLUMNS, choose_days_per_char, render_ascii
from devtrend.render.common import Person, count_text, display_width, truncate_to_width
from devtrend.render.html import TOOL_REPO_URL, github_commit_url, github_repo_url, github_user_url, render_html
from devtrend.render.mermaid import gantt_text, markdown_text, render_mermaid
from devtrend.summary import Summary
from tests.support import ExpectedFileMixin, load_fixture, mutated_fixture, sample_summaries

HOSTILE = "</title><script>alert(1)</script> #x: y; %% `z` *b* _i_ [l](u) <b>&amp;"


def hostile_report():
    def mutate(data):
        item = data["repos"][1]["items"][2]
        item["branch"] = "feat/" + HOSTILE
        item["pr"]["title"] = HOSTILE
        item["pr"]["author"] = HOSTILE
        item["pr"]["reviewers"] = [HOSTILE]
        item["pr"]["review_decision"] = "X\n<y>"
        item["extract"]["top_paths"] = ["src/<evil>", "a|b"]
        item["commits"][0]["subject"] = "subject </script>\r\n next"
        item["commits"][0]["author"] = HOSTILE
        data["repos"][1]["id"] = "sample-user/tex<loom>"

    return report_from_dict(mutated_fixture(mutate))


def hostile_summaries() -> dict[str, Summary]:
    return {
        "sample-user/texloom/pr-7": Summary(
            key="sample-user/texloom/pr-7",
            input_hash="x",
            development=HOSTILE + "\n改行\x00制御",
            discussion="議論 </a><a href='x'>",
        )
    }


class ExpectedOutputTest(ExpectedFileMixin):
    def setUp(self) -> None:
        self.outputs = render_all(load_fixture(), OUTPUT_FILES.keys(), sample_summaries())

    def test_ascii(self) -> None:
        self.assert_matches_expected(self.outputs["ascii"], "sample.txt")

    def test_mermaid(self) -> None:
        self.assert_matches_expected(self.outputs["mermaid"], "sample.md")

    def test_html(self) -> None:
        self.assert_matches_expected(self.outputs["html"], "sample.html")

    def test_outputs_are_deterministic(self) -> None:
        again = render_all(load_fixture(), OUTPUT_FILES.keys(), sample_summaries())
        self.assertEqual(again, self.outputs)


class AsciiTest(unittest.TestCase):
    def test_days_per_char_grows_with_range(self) -> None:
        self.assertEqual(choose_days_per_char(56), 1)
        self.assertEqual(choose_days_per_char(MAX_COLUMNS), 1)
        self.assertEqual(choose_days_per_char(MAX_COLUMNS + 1), 2)
        self.assertEqual(choose_days_per_char(365), 7)

    def test_days_per_char_stays_bounded_for_long_ranges(self) -> None:
        for days in (588, 589, 1000, 3650):
            with self.subTest(days=days):
                scale = choose_days_per_char(days)
                self.assertEqual(scale % 7, 0)
                self.assertLessEqual(math.ceil(days / scale), MAX_COLUMNS)
        self.assertEqual(choose_days_per_char(588), 7)
        self.assertEqual(choose_days_per_char(589), 14)

    def test_lane_width_is_bounded(self) -> None:
        report = load_fixture()
        wide = report_from_dict(
            mutated_fixture(lambda d: d["range"].update(start="2025-10-06"))
        )
        text = render_ascii(ReportView.build(wide, {}))
        figure = text.split("\nweekly commits")[0]
        self.assertLessEqual(max(display_width(line) for line in figure.splitlines()), 40 + MAX_COLUMNS)
        self.assertEqual(wide.range.days, 365)

    def test_symbols_distinguish_states(self) -> None:
        text = render_ascii(ReportView.build(load_fixture(), {}))
        self.assertIn("=============M", text)
        self.assertIn("=====X", text)
        self.assertIn("~~>", text)
        self.assertIn("~===L...", text)
        self.assertIn("=============....", text)

    def test_hostile_strings_are_single_line(self) -> None:
        text = render_ascii(ReportView.build(hostile_report(), hostile_summaries()))
        self.assertNotIn("\x00", text)
        self.assertNotIn("\r", text)
        self.assertIn("改行 制御", text)

    def test_truncate_counts_east_asian_width(self) -> None:
        self.assertEqual(truncate_to_width("あいうえお", 6), "あい…")
        self.assertEqual(truncate_to_width("abc", 6), "abc")


class MermaidTest(unittest.TestCase):
    def test_gantt_text_removes_syntax_characters(self) -> None:
        self.assertEqual(gantt_text("a#b:c;d%%e\nf<g>h"), "a b c d e f g h")
        self.assertEqual(gantt_text("###"), "-")

    def test_markdown_text_escapes(self) -> None:
        self.assertEqual(markdown_text("*a* _b_ <c> |d| `e`"), r"\*a\* \_b\_ \<c\> \|d\| \`e\`")

    def test_hostile_report_keeps_gantt_grammar(self) -> None:
        text = render_mermaid(ReportView.build(hostile_report(), hostile_summaries()))
        gantt = text.split("```mermaid\n", 1)[1].split("```", 1)[0]
        for line in gantt.splitlines()[4:]:
            if line.startswith("    section"):
                self.assertNotRegex(line, r"[#:;%]")
            else:
                self.assertEqual(line.count(":"), 1, line)
                self.assertNotRegex(line, r"[#;%]")
        self.assertNotIn("<script>", text)
        self.assertNotIn("<b>", text)

    def test_states_map_to_tags(self) -> None:
        text = render_mermaid(ReportView.build(load_fixture(), {}))
        self.assertIn("merged :done,", text)
        self.assertIn("open :active,", text)
        self.assertIn("closed :crit,", text)
        self.assertIn("exp/gpu-skin branch :2026-08-18, 13d", text)
        self.assertIn("exp/scratch local :2026-09-28, 5d", text)


class HtmlTest(unittest.TestCase):
    def test_escapes_every_untrusted_string(self) -> None:
        html = render_html(ReportView.build(hostile_report(), hostile_summaries()))
        self.assertNotIn("<script>", html)
        self.assertNotIn("</title><", html.split("</head>")[0].replace("</title>\n", ""))
        self.assertNotIn("<evil>", html)
        self.assertNotIn("<y>", html)
        self.assertNotIn("<a href='x'>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;evil&gt;", html)
        self.assertNotIn("\x00", html)

        match = re.search(r'<script type="application/json" id="devtrend-data">(.*?)</script>', html)
        self.assertIsNotNone(match)
        raw_json = match.group(1)
        self.assertNotIn("<", raw_json)
        self.assertNotIn(">", raw_json)
        payload = json.loads(raw_json)
        # 不正文字を含むリポジトリ ID には外部リンクを生成しない。
        self.assertIsNone(payload["repos"][1]["url"])

    def test_single_file_without_external_resources(self) -> None:
        html = render_html(ReportView.build(load_fixture(), sample_summaries()))
        self.assertNotRegex(html, r"<(link|img|iframe)\b")
        self.assertNotRegex(html, r"<script\b[^>]*\bsrc\s*=")
        self.assertNotIn("url(", html)
        self.assertNotIn("http://", html)
        urls = re.findall(r"https://[^\s\"'<>]+", html)
        self.assertTrue(urls)
        for url in urls:
            self.assertTrue(url.startswith("https://github.com/"), url)
        self.assertIn("prefers-color-scheme: dark", html)
        self.assertIn("<svg", html)

    def test_github_links_and_tool_attribution(self) -> None:
        html = render_html(ReportView.build(load_fixture(), sample_summaries()))
        self.assertIn(f'href="{TOOL_REPO_URL}"', html)
        self.assertIn('href="https://github.com/sample-user/vrc_sabatools"', html)
        self.assertIn('href="https://github.com/sample-user/texloom"', html)
        self.assertIn('href="https://github.com/sample-user/vrc_sabatools/pull/12"', html)
        self.assertIn('href="https://github.com/sample-user/texloom/pull/7"', html)
        self.assertIn('href="https://github.com/sample-user/vrc_sabatools/tree/exp/gpu-skin"', html)
        self.assertIn('href="https://github.com/alice"', html)
        self.assertIn('href="https://github.com/bob"', html)
        self.assertIn("@alice", html)
        self.assertIn("Alice Dev", html)
        self.assertNotIn("@Alice Dev", html)
        self.assertIn('id="dt-user"', html)
        self.assertIsNone(github_repo_url("local/my-repo"))
        self.assertIsNone(github_commit_url("sample-user/texloom", "a" * 40, pushed=False))
        self.assertIsNone(github_user_url(Person("Alice Dev", False), "sample-user/texloom"))
        self.assertIsNone(github_user_url(Person("alice", True), "local/my-repo"))
        self.assertEqual(github_user_url(Person("alice", True), "sample-user/texloom"), "https://github.com/alice")

    def test_author_name_is_not_treated_as_login(self) -> None:
        # Git の author 名は 1 語でも login と確認できないため、@ を付けずリンクもしない。
        self.assertIsNone(github_user_url(Person("dana", False), "sample-user/texloom"))
        html = render_html(ReportView.build(load_fixture(), sample_summaries()))
        self.assertNotIn("github.com/dana", html)
        self.assertNotIn("@dana", html)
        self.assertIn("dana", html)
        self.assertIn('<option value="dana">dana (1)</option>', html)
        match = re.search(r'<script type="application/json" id="devtrend-data">(.*?)</script>', html)
        payload = json.loads(match.group(1))
        pr7 = next(i for r in payload["repos"] for i in r["items"] if i["key"] == "sample-user/texloom/pr-7")
        self.assertEqual(pr7["authors"], ["@alice", "dana", "Alice Dev"])
        self.assertEqual([c["author"] for c in pr7["commits"]], ["@alice", "@alice", "dana", "Alice Dev", "Alice Dev"])

    def test_same_text_login_and_name_stay_distinct(self) -> None:
        def mutate(data):
            commits = data["repos"][1]["items"][2]["commits"]
            commits[2]["author"] = "alice"

        view = ReportView.build(report_from_dict(mutated_fixture(mutate)), {})
        pr7 = next(i for i in view.all_items() if i.key == "sample-user/texloom/pr-7")
        self.assertEqual([p.label for p in pr7.authors], ["@alice", "alice", "Alice Dev"])
        html = render_html(view)
        self.assertEqual(html.count('href="https://github.com/alice"'), html.count(">@alice</a>"))

    def test_count_units_are_singular_for_one(self) -> None:
        self.assertEqual(count_text(1, "commit"), "1 commit")
        self.assertEqual(count_text(0, "commit"), "0 commits")
        self.assertEqual(count_text(2, "repo"), "2 repos")
        html = render_html(ReportView.build(load_fixture(), sample_summaries()))
        # PR #13 はコミット 1 件。狭い画面のカードは data-unit を単位として表示する。
        self.assertIn('<td data-col="commits" class="num" data-unit="commit">1</td>', html)
        self.assertIn('<td data-col="commits" class="num" data-unit="commits">5</td>', html)
        self.assertNotIn(" 1 commits", html)
        self.assertIn('content: " " attr(data-unit)', html)
        self.assertNotIn('content: " commits"', html)

    def test_interactive_controls_collapse_and_commit_tooltips(self) -> None:
        html = render_html(ReportView.build(load_fixture(), sample_summaries()))
        # リポジトリ単位の折りたたみ (スイムレーンと詳細の双方)。
        lane_groups = re.findall(r'<details class="repo-card" open data-repo="([^"]+)"', html)
        detail_groups = re.findall(r'<details class="repo-card repo-details-group" open data-repo="([^"]+)"', html)
        self.assertEqual(lane_groups, ["sample-user/vrc_sabatools", "sample-user/texloom"])
        self.assertEqual(detail_groups, ["sample-user/vrc_sabatools", "sample-user/texloom"])
        # 検索、状態絞り込み、期間変更 UI。
        for control_id in ("dt-search", "dt-states", "dt-presets", "dt-since", "dt-until", "dt-brush", "dt-tooltip"):
            self.assertIn(f'id="{control_id}"', html)
        # タイムライン上のコミット点ホバーデータとフォールバック title。
        commit_nodes = re.findall(r'<g class="commit-node" data-item-key="([^"]+)" data-date="(\d{4}-\d{2}-\d{2})">', html)
        self.assertTrue(commit_nodes)
        match = re.search(r'<script type="application/json" id="devtrend-data">(.*?)</script>', html)
        payload = json.loads(match.group(1))
        self.assertEqual(payload["range"], {"start": "2026-08-10", "end": "2026-10-05"})
        self.assertEqual(len(payload["repos"]), 2)
        first_item = payload["repos"][0]["items"][0]
        self.assertTrue(first_item["commits"])
        self.assertIn("vrc_sabatools", first_item["searchText"])

    def test_mobile_user_select_does_not_widen_page(self) -> None:
        # レイアウトは単体テストで評価できないため、横はみ出しを防ぐ指定が狭い画面の規則に残っていることを確認する。
        html = render_html(ReportView.build(load_fixture(), {}))
        mobile = html[html.index("@media (max-width: 680px)") :]
        rule = re.search(r"^\s*\.user-select \{([^}]*)\}", mobile, re.MULTILINE)
        self.assertIsNotNone(rule)
        self.assertIn("min-width: 0", rule.group(1))

    def test_lane_links_to_detail_section(self) -> None:
        html = render_html(ReportView.build(load_fixture(), {}))
        ids = re.findall(r'<section class="item" id="([^"]+)"', html)
        self.assertEqual(len(ids), 8)
        self.assertEqual(len(set(ids)), 8)
        for html_id in ids:
            self.assertIn(f'href="#{html_id}"', html)

    def test_states_use_symbols_as_well_as_color(self) -> None:
        html = render_html(ReportView.build(load_fixture(), {}))
        for symbol in ("M", "X", "&gt;", ".", "L"):
            self.assertIn(f'<text class="marker"', html)
            self.assertIn(f">{symbol}</text>", html)
        self.assertIn('class="commit unpushed"', html)
        self.assertIn('class="lane local"', html)


class ViewTest(unittest.TestCase):
    def test_items_outside_range_are_dropped(self) -> None:
        report = load_fixture()
        narrowed = report_from_dict(mutated_fixture(lambda d: d["range"].update(start="2026-09-01")))
        view = ReportView.build(narrowed, {})
        keys = [item.key for item in view.all_items()]
        self.assertNotIn("sample-user/vrc_sabatools/pr-12", keys)
        self.assertNotIn("sample-user/vrc_sabatools/pr-13", keys)
        self.assertIn("sample-user/texloom/pr-4", keys)
        self.assertEqual(view.range, DateRange(date(2026, 9, 1), date(2026, 10, 5)))

    def test_scope_for_multiple_owners(self) -> None:
        report = report_from_dict(mutated_fixture(lambda d: d["repos"][1].update(id="other/texloom")))
        view = ReportView.build(report, {})
        self.assertEqual(view.scope, "other/*, sample-user/*")
        self.assertEqual([r.label for r in view.repos], ["sample-user/vrc_sabatools", "other/texloom"])


if __name__ == "__main__":
    unittest.main()
