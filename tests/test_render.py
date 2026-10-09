"""3 形式の出力を期待値ファイルと比較し、エスケープと縮尺の規則を検証する。

期待値の更新: DEVTREND_UPDATE_EXPECTED=1 make test
"""

from __future__ import annotations

import math
import re
import unittest
from datetime import date

from devtrend.model import DateRange, report_from_dict
from devtrend.render import OUTPUT_FILES, ReportView, render_all
from devtrend.render.ascii import MAX_COLUMNS, choose_days_per_char, render_ascii
from devtrend.render.common import display_width, truncate_to_width
from devtrend.render.html import render_html
from devtrend.render.mermaid import gantt_text, markdown_text, render_mermaid
from devtrend.summary import Summary
from tests.support import ExpectedFileMixin, load_fixture, mutated_fixture, sample_summaries

HOSTILE = "</title><script>alert(1)</script> #x: y; %% `z` *b* _i_ [l](u) <b>&amp;"


def hostile_report():
    def mutate(data):
        item = data["repos"][1]["items"][2]
        item["branch"] = "feat/" + HOSTILE
        item["pr"]["title"] = HOSTILE
        item["pr"]["review_decision"] = "X\n<y>"
        item["extract"]["top_paths"] = ["src/<evil>", "a|b"]
        item["commits"][0]["subject"] = "subject </script>\r\n next"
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

    def test_single_file_without_external_resources(self) -> None:
        html = render_html(ReportView.build(load_fixture(), sample_summaries()))
        self.assertNotRegex(html, r"<(script|link|img|iframe)\b")
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertIn("prefers-color-scheme: dark", html)
        self.assertIn("<svg", html)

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
