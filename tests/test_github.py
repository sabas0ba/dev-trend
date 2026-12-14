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
from tests.support import ExpectedFileMixin, RecordedTransport, unrelated_history_transport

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
        self.assertEqual(raised.exception.message, "Bad credentials")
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
        self.assertEqual(pr7.pr.author, "alice")
        # 紐づけのあるコミットは login、無いものは Git の author 名 (login ではない)、どちらも無ければ空。
        self.assertEqual(
            [(c.author, c.author_is_login) for c in pr7.commits],
            [("alice", True), ("dana", False), (None, False)],
        )
        self.assertEqual(pr7.pr.reviewers, ("carol", "bob"))
        self.assertEqual(pr7.pr.commenters, ("bob",))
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


class UnrelatedHistoryTest(unittest.TestCase):
    ROOT = "https://api.github.com/repos/example/project"
    COMPARE = f"{ROOT}/compare/main...archive/history?per_page=100"

    def _collect(self, transport, warnings=None, excluded_keys=None):
        return collect_repo(
            _client(transport), "example/project", CollectOptions(range=RANGE), warnings=warnings, excluded_keys=excluded_keys
        )

    def test_skips_only_unrelated_branch_and_keeps_weekly_counts(self) -> None:
        transport = unrelated_history_transport()
        warnings: list[str] = []
        repo = self._collect(transport, warnings)
        self.assertEqual([item.branch for item in repo.items], ["feature/active"])
        self.assertEqual((repo.items[0].ahead, repo.items[0].behind), (1, 0))
        self.assertEqual(sum(week.count for week in repo.weekly_commits), 1)
        self.assertEqual(len(warnings), 1)
        self.assertIn("archive/history", warnings[0])
        self.assertIn("共通祖先がない", warnings[0])
        self.assertIn("省略", warnings[0])
        self.assertFalse(any("/commits/" + "3" * 40 in url for url in transport.urls()))
        self.assertNotIn("secret-token", warnings[0])
        self.assertNotIn("https://", warnings[0])

    def test_excluded_keys_accumulate_across_repositories(self) -> None:
        transport = unrelated_history_transport()
        transport.recording.update({
            url.replace("/example/project", "/example/second"): response
            for url, response in list(transport.recording.items())
        })
        excluded: set[str] = set()
        for repo_id in ("example/project", "example/second"):
            collect_repo(_client(transport), repo_id, CollectOptions(range=RANGE), excluded_keys=excluded)
        self.assertEqual(excluded, {
            "example/project/branch-archive-2Fhistory",
            "example/second/branch-archive-2Fhistory",
        })

    def test_keeps_open_pr_with_unknown_counts_and_discussion(self) -> None:
        warnings: list[str] = []
        excluded: set[str] = set()
        repo = self._collect(unrelated_history_transport(open_pr=True), warnings, excluded)
        self.assertEqual(len(repo.items), 1)
        item = repo.items[0]
        self.assertEqual(item.state, State.OPEN)
        self.assertEqual(item.pr.number, 1)
        self.assertIsNotNone(item.discussion)
        self.assertEqual(item.discussion.body, "Synthetic discussion.")
        self.assertEqual(item.discussion.comments[0].body, "Synthetic review comment.")
        self.assertEqual(item.pr.comment_count, 1)
        self.assertEqual(len(item.commits), 1)
        self.assertEqual((item.ahead, item.behind), (None, None))
        self.assertEqual(len(warnings), 2)
        self.assertIn("PR #1", warnings[0])
        self.assertIn("ahead/behind", warnings[0])
        self.assertEqual(excluded, {"example/project/branch-archive-2Fhistory"})

    def test_other_compare_errors_are_not_hidden(self) -> None:
        cases = [
            (404, "Not Found"),
            (401, "Bad credentials"),
            (403, "No common ancestor between main and archive/history."),
            (409, "Git Repository is empty."),
            (422, "No common ancestor between main and archive/history."),
            (500, "No common ancestor between main and archive/history."),
        ]
        for open_pr in (False, True):
            for status, message in cases:
                with self.subTest(open_pr=open_pr, status=status):
                    transport = unrelated_history_transport(open_pr=open_pr)
                    url = f"{self.ROOT}/compare/main...{'2' * 40}?per_page=100" if open_pr else self.COMPARE
                    transport.recording[url] = {"status": status, "body": {"message": message}}
                    with self.assertRaises(GitHubError) as raised:
                        self._collect(transport)
                    self.assertEqual(raised.exception.status, status)
                    self.assertEqual(raised.exception.message, message)

    def test_compare_rate_limit_is_not_hidden(self) -> None:
        transport = unrelated_history_transport()
        transport.recording[self.COMPARE] = {
            "status": 403,
            "headers": {"X-RateLimit-Remaining": "0"},
            "body": {"message": "No common ancestor between main and archive/history."},
        }
        with self.assertRaises(RateLimitError):
            self._collect(transport)

    def test_no_common_ancestor_from_commit_detail_is_not_hidden(self) -> None:
        transport = unrelated_history_transport()
        url = f"{self.ROOT}/commits/{'2' * 40}?per_page=100"
        transport.recording[url] = transport.recording[self.COMPARE]
        with self.assertRaises(GitHubError):
            self._collect(transport)

    def test_later_compare_page_does_not_leave_partial_comparison(self) -> None:
        for open_pr in (False, True):
            with self.subTest(open_pr=open_pr):
                transport = unrelated_history_transport(open_pr=open_pr)
                head = "2" * 40 if open_pr else "archive/history"
                first = f"{self.ROOT}/compare/main...{head}?per_page=100"
                second = f"{self.ROOT}/compare/main...{head}?page=2&per_page=100"
                transport.recording[second] = transport.recording[first]
                transport.recording[first] = {
                    "headers": {"Link": f'<{second}>; rel="next"'},
                    "body": transport.recording[f"{self.ROOT}/compare/main...feature/active?per_page=100"]["body"],
                }
                repo = self._collect(transport)
                self.assertEqual([item.branch for item in repo.items], ["feature/active"])
                expected = (None, None) if open_pr else (1, 0)
                self.assertEqual((repo.items[0].ahead, repo.items[0].behind), expected)
                self.assertIn(second, transport.urls())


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
