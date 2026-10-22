"""GitHub API client と collector を、記録済みの応答でネットワークなしに検証する。"""

from __future__ import annotations

import json
import unittest
import urllib.request
from datetime import date, datetime, timezone

from devtrend.github.client import (
    GitHubClient,
    GitHubError,
    RateLimitError,
    Response,
    TransportError,
    next_page_url,
    parse_next_link,
    urllib_transport,
)
from devtrend.github.collector import (
    CollectError,
    CollectOptions,
    branch_key_segment,
    collect_repo,
    list_owner_repos,
    parse_closing_issues,
)
from devtrend.model import DateRange, State, report_to_dict, Report
from tests.support import ExpectedFileMixin, RecordedTransport

RANGE = DateRange(date(2026, 8, 31), date(2026, 10, 5))


def _client(transport, token="secret-token"):
    return GitHubClient(token=token, transport=transport, sleep=lambda _s: None)


class LinkHeaderTest(unittest.TestCase):
    def test_parse_next_link(self) -> None:
        header = '<https://api.github.com/x?page=2>; rel="next", <https://api.github.com/x?page=5>; rel="last"'
        self.assertEqual(parse_next_link(header), "https://api.github.com/x?page=2")
        self.assertIsNone(parse_next_link('<https://api.github.com/x?page=1>; rel="prev"'))
        self.assertIsNone(parse_next_link(None))


class NextPageTest(unittest.TestCase):
    def test_keeps_original_path_and_takes_page(self) -> None:
        current = "https://api.github.com/repos/o/r/commits?per_page=100&sha=main"
        link = '<https://api.github.com/repositories/42/commits?page=2&per_page=100&sha=main>; rel="next"'
        self.assertEqual(next_page_url(current, link), "https://api.github.com/repos/o/r/commits?page=2&per_page=100&sha=main")
        self.assertIsNone(next_page_url(current, None))

    def test_falls_back_to_link_without_page(self) -> None:
        link = '<https://api.github.com/repos/o/r/commits?cursor=abc>; rel="next"'
        self.assertEqual(next_page_url("https://api.github.com/repos/o/r/commits", link), "https://api.github.com/repos/o/r/commits?cursor=abc")


class ClientTest(unittest.TestCase):
    def test_sends_headers_and_token(self) -> None:
        transport = RecordedTransport({"https://api.github.com/repos/a/b": {"body": {"ok": True}}})
        client = _client(transport)
        self.assertEqual(client.get("/repos/a/b"), {"ok": True})
        request = transport.requests[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-token")
        self.assertEqual(request.get_header("Accept"), "application/vnd.github+json")
        self.assertIn("dev-trend", request.get_header("User-agent"))

    def test_no_token_sends_no_authorization(self) -> None:
        transport = RecordedTransport({"https://api.github.com/repos/a/b": {"body": {}}})
        client = _client(transport, token=None)
        client.get("/repos/a/b")
        self.assertFalse(client.authenticated)
        self.assertIsNone(transport.requests[0].get_header("Authorization"))

    def test_rate_limit_error_without_token_in_message(self) -> None:
        transport = RecordedTransport(
            {
                "https://api.github.com/repos/a/b": {
                    "status": 403,
                    "headers": {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1700000000"},
                    "body": {"message": "API rate limit exceeded"},
                }
            }
        )
        with self.assertRaises(RateLimitError) as raised:
            _client(transport).get("/repos/a/b")
        self.assertEqual(raised.exception.reset_at, 1700000000)
        self.assertNotIn("secret-token", str(raised.exception))

    def test_retries_server_errors_then_succeeds(self) -> None:
        responses = iter(
            [
                Response(502, {}, b"bad gateway"),
                Response(503, {}, b""),
                Response(200, {}, b'{"ok": 1}'),
            ]
        )
        sleeps: list[float] = []
        client = GitHubClient(token=None, transport=lambda _r: next(responses), sleep=sleeps.append)
        self.assertEqual(client.get("/x"), {"ok": 1})
        self.assertEqual(sleeps, [1.0, 2.0])
        self.assertEqual(client.request_count, 3)

    def test_client_error_is_not_retried(self) -> None:
        transport = RecordedTransport({"https://api.github.com/x": {"status": 401, "body": {"message": "Bad credentials"}}})
        client = _client(transport)
        with self.assertRaises(GitHubError) as raised:
            client.get("/x")
        self.assertEqual(raised.exception.status, 401)
        self.assertIn("Bad credentials", str(raised.exception))
        self.assertEqual(len(transport.requests), 1)

    def test_transport_error_hides_request_headers(self) -> None:
        request = urllib.request.Request("http://127.0.0.1:9/unreachable")
        request.add_header("Authorization", "Bearer secret-token")
        with self.assertRaises(TransportError) as raised:
            urllib_transport(request)
        self.assertNotIn("secret-token", str(raised.exception))
        self.assertIn("/unreachable", str(raised.exception))

    def test_get_optional_returns_none_on_404(self) -> None:
        transport = RecordedTransport({"https://api.github.com/x": {"status": 404, "body": {"message": "Not Found"}}})
        self.assertIsNone(_client(transport).get_optional("/x"))

    def test_paginate_follows_link_header(self) -> None:
        transport = RecordedTransport.from_fixture("texloom.json")
        client = _client(transport)
        params = {"sha": "main", "since": "2026-08-31T00:00:00Z", "until": "2026-10-05T23:59:59Z"}
        shas = [c["sha"][-4:] for c in client.paginate("/repos/sample-user/texloom/commits", params)]
        self.assertEqual(shas, ["9003", "9002", "9001", "9004"])
        self.assertEqual(len(transport.requests), 2)


class CollectorTest(ExpectedFileMixin):
    def setUp(self) -> None:
        self.transport = RecordedTransport.from_fixture("texloom.json")
        self.client = _client(self.transport)
        self.options = CollectOptions(range=RANGE, language="ja")

    def test_collect_repo_matches_expected(self) -> None:
        repo = collect_repo(self.client, "sample-user/texloom", self.options)
        report = Report(generated_at=datetime(2026, 10, 5, tzinfo=timezone.utc), range=RANGE, repos=(repo,))
        actual = json.dumps(report_to_dict(report), ensure_ascii=False, indent=2) + "\n"
        self.assert_matches_expected(actual, "texloom-collect.json")

    def test_items_and_states(self) -> None:
        repo = collect_repo(self.client, "sample-user/texloom", self.options)
        by_key = {item.key: item for item in repo.items}
        self.assertEqual(
            list(by_key),
            ["sample-user/texloom/pr-4", "sample-user/texloom/branch-exp-2Fgpu--skin", "sample-user/texloom/pr-7"],
        )
        pr7 = by_key["sample-user/texloom/pr-7"]
        self.assertEqual(pr7.state, State.OPEN)
        self.assertEqual((pr7.start, pr7.end), (date(2026, 9, 24), date(2026, 9, 30)))
        self.assertEqual((pr7.ahead, pr7.behind), (3, 1))
        assert pr7.pr is not None and pr7.discussion is not None
        self.assertEqual(pr7.pr.review_decision, "CHANGES_REQUESTED")
        self.assertEqual(pr7.pr.comment_count, 3)
        self.assertEqual(pr7.pr.closing_issues, (12,))
        self.assertEqual([c.kind for c in pr7.discussion.comments], ["issue", "issue", "review", "review_summary"])
        self.assertEqual(pr7.extract.commit_types, {"feat": 2, "fix": 1})
        self.assertEqual(pr7.extract.top_paths, ("src/tiling", "tests"))

        pr4 = by_key["sample-user/texloom/pr-4"]
        self.assertEqual(pr4.state, State.MERGED)
        self.assertEqual((pr4.start, pr4.end), (date(2026, 8, 31), date(2026, 9, 10)))
        self.assertIsNone(pr4.ahead)
        assert pr4.pr is not None
        self.assertEqual(pr4.pr.review_decision, "APPROVED")
        # Fixes #3 は PR を指すため closing_issues に含めない。
        self.assertEqual(pr4.pr.closing_issues, ())

        branch = by_key["sample-user/texloom/branch-exp-2Fgpu--skin"]
        self.assertEqual(branch.state, State.BRANCH)
        self.assertEqual((branch.ahead, branch.behind), (2, 5))
        self.assertIsNone(branch.discussion)
        self.assertEqual(branch.extract.commit_types, {"other": 2})

    def test_weekly_commits_from_default_branch(self) -> None:
        repo = collect_repo(self.client, "sample-user/texloom", self.options)
        self.assertEqual([(w.week.isoformat(), w.count) for w in repo.weekly_commits], [("2026-08-31", 2), ("2026-09-07", 1), ("2026-09-28", 1)])

    def test_skips_stale_branches_and_old_pull_requests_without_detail_requests(self) -> None:
        collect_repo(self.client, "sample-user/texloom", self.options)
        urls = self.transport.urls()
        self.assertFalse(any(url.endswith("/commits/0000000000000000000000000000000000003001") for url in urls))
        self.assertFalse(any("/pulls/2/" in url for url in urls))
        # 同じコミットの詳細は 1 回だけ取得する。
        detail_urls = [u for u in urls if "/commits/0000" in u]
        self.assertEqual(len(detail_urls), len(set(detail_urls)))

    def test_paged_compare_and_commit_files_are_merged(self) -> None:
        repo = collect_repo(self.client, "sample-user/texloom", self.options)
        by_key = {item.key: item for item in repo.items}
        branch = by_key["sample-user/texloom/branch-exp-2Fgpu--skin"]
        self.assertEqual([c.sha[-4:] for c in branch.commits], ["2001", "2002"])
        pr7 = by_key["sample-user/texloom/pr-7"]
        # コミット 0701 の 2 ページ目にある tests/ が top_paths に含まれる。
        self.assertEqual(pr7.extract.top_paths, ("src/tiling", "tests"))

    def test_compare_refs_are_percent_encoded(self) -> None:
        from devtrend.github.collector import _ref_path

        self.assertEqual(_ref_path("feat/x"), "feat/x")
        self.assertEqual(_ref_path("topic#1 x"), "topic%231%20x")
        self.assertEqual(_ref_path("日本語"), "%E6%97%A5%E6%9C%AC%E8%AA%9E")

    def test_orphan_branch_without_common_ancestor_is_skipped(self) -> None:
        # gh-pages のような orphan branch は compare が 404 を返す。収集を止めず、項目にもしない。
        repo = collect_repo(self.client, "sample-user/texloom", self.options)
        self.assertNotIn("gh-pages", [i.branch for i in repo.items])
        self.assertTrue(any("/compare/main...gh-pages" in url for url in self.transport.urls()))

    def test_other_compare_404_is_an_error(self) -> None:
        # 共通の祖先が無い場合以外の 404 (ref の消失など) は読み飛ばさず失敗にする。
        import copy

        recording = copy.deepcopy(self.transport.recording)
        url = "https://api.github.com/repos/sample-user/texloom/compare/main...gh-pages?per_page=100"
        recording[url] = {"status": 404, "body": {"message": "Not Found"}}
        with self.assertRaises(GitHubError):
            collect_repo(_client(RecordedTransport(recording)), "sample-user/texloom", self.options)

    def test_empty_repository_yields_empty_repo(self) -> None:
        repo = collect_repo(self.client, "sample-user/empty", self.options)
        self.assertEqual(repo.items, ())
        self.assertEqual(repo.weekly_commits, ())

    def test_private_repo_is_rejected(self) -> None:
        with self.assertRaises(CollectError):
            collect_repo(self.client, "sample-user/secret", self.options)

    def test_list_owner_repos_filters(self) -> None:
        self.assertEqual(list_owner_repos(self.client, "sample-user"), ["sample-user/texloom", "sample-user/vrc_sabatools"])
        self.assertIn("sample-user/forked", list_owner_repos(self.client, "sample-user", include_forks=True))

    def test_input_hash_is_stable_and_input_sensitive(self) -> None:
        first = collect_repo(self.client, "sample-user/texloom", self.options)
        second = collect_repo(_client(RecordedTransport.from_fixture("texloom.json")), "sample-user/texloom", self.options)
        self.assertEqual([i.input_hash for i in first.items], [i.input_hash for i in second.items])
        other = collect_repo(
            _client(RecordedTransport.from_fixture("texloom.json")),
            "sample-user/texloom",
            CollectOptions(range=RANGE, language="en"),
        )
        self.assertNotEqual(first.items[0].input_hash, other.items[0].input_hash)


class HelpersTest(unittest.TestCase):
    def test_branch_key_segment_is_injective(self) -> None:
        from devtrend.keys import validate_key

        self.assertEqual(branch_key_segment("feat/tiling"), "branch-feat-2Ftiling")
        self.assertEqual(branch_key_segment("feat-x"), "branch-feat--x")
        self.assertEqual(branch_key_segment("release/v1.2.3"), "branch-release-2Fv1.2.3")
        names = ["feat/x", "feat-x", "feat_x", "feat x", "feat#x", "日本語/x", "a--b", "a-2Fb"]
        segments = {branch_key_segment(n) for n in names}
        self.assertEqual(len(segments), len(names))
        for segment in segments:
            validate_key(f"owner/repo/{segment}")

    def test_parse_closing_issues(self) -> None:
        self.assertEqual(parse_closing_issues("Closes #12, fixes #3 and resolved: #12"), (12, 3))
        self.assertEqual(parse_closing_issues("see #9"), ())


if __name__ == "__main__":
    unittest.main()
