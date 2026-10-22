"""GitHub REST API の最小クライアント。

標準ライブラリの urllib だけを使う。通信の差し替え (テストの記録済み応答) のために
`transport` を注入できる。トークンはログと例外に含めない。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Final

API_ROOT: Final = "https://api.github.com"
USER_AGENT: Final = "dev-trend (https://github.com/sabas0ba/dev-trend)"
PER_PAGE: Final = 100

# 一時的な障害に限って再試行する。認証や権限の誤りは即座に失敗させる。
RETRY_STATUSES: Final = frozenset({500, 502, 503, 504})
MAX_RETRIES: Final = 3


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]
    body: bytes


Transport = Callable[[urllib.request.Request], Response]


class GitHubError(RuntimeError):
    def __init__(self, status: int, path: str, message: str) -> None:
        super().__init__(f"GitHub API {status} {path}: {message}")
        self.status = status
        self.path = path
        # API の応答本文の message。同じ status でも原因を区別したい呼び出し側が参照する。
        self.message = message


class TransportError(GitHubError):
    """接続や名前解決の失敗など、HTTP 応答に至らなかった通信エラー。"""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(0, path, f"通信に失敗: {reason}")


class RateLimitError(GitHubError):
    def __init__(self, path: str, reset_at: int | None) -> None:
        when = "" if reset_at is None else f" (reset at epoch {reset_at})"
        super().__init__(403, path, f"rate limit exceeded{when}")
        self.reset_at = reset_at


def urllib_transport(request: urllib.request.Request) -> Response:
    try:
        with urllib.request.urlopen(request, timeout=30) as raw:
            return Response(raw.status, dict(raw.headers.items()), raw.read())
    except urllib.error.HTTPError as error:
        return Response(error.code, dict(error.headers.items()), error.read())
    except (urllib.error.URLError, OSError) as error:
        # 要求ヘッダ (トークンを含む) を例外に載せず、理由だけを伝える。
        reason = getattr(error, "reason", None) or error
        raise TransportError(urllib.parse.urlsplit(request.full_url).path, str(reason)) from None


def next_page_url(current_url: str, link_header: str | None) -> str | None:
    """次ページの URL を、現在の URL のパスとクエリに `page` だけを付け替えて作る。

    GitHub の `Link` は `/repositories/<数値 ID>/...` 形式の URL を返すことがあり、owner/name
    形式しか通さない経路 (proxy) で失敗する。ページ番号だけを借り、要求先は変えない。
    """
    next_url = parse_next_link(link_header)
    if next_url is None:
        return None
    page = urllib.parse.parse_qs(urllib.parse.urlsplit(next_url).query).get("page")
    if not page:
        return next_url
    parts = urllib.parse.urlsplit(current_url)
    params = dict(urllib.parse.parse_qsl(parts.query))
    params["page"] = page[0]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(sorted(params.items()))))


def parse_next_link(link_header: str | None) -> str | None:
    """`Link` ヘッダから rel="next" の URL を取り出す。"""
    if not link_header:
        return None
    for part in link_header.split(","):
        section = part.split(";")
        if len(section) < 2:
            continue
        url = section[0].strip().strip("<>")
        if any(p.strip() == 'rel="next"' for p in section[1:]):
            return url
    return None


class GitHubClient:
    def __init__(
        self,
        token: str | None,
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token
        self._transport = transport
        self._sleep = sleep
        self.request_count = 0

    @property
    def authenticated(self) -> bool:
        return bool(self._token)

    def _request(self, url: str) -> Response:
        request = urllib.request.Request(url, method="GET")
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        request.add_header("User-Agent", USER_AGENT)
        if self._token:
            request.add_header("Authorization", f"Bearer {self._token}")
        return self._transport(request)

    def get_url(self, url: str) -> tuple[Any, Mapping[str, str]]:
        path = urllib.parse.urlsplit(url).path
        for attempt in range(MAX_RETRIES + 1):
            self.request_count += 1
            response = self._request(url)
            if response.status in RETRY_STATUSES and attempt < MAX_RETRIES:
                self._sleep(2.0**attempt)
                continue
            break
        if response.status in (403, 429) and response.headers.get("X-RateLimit-Remaining") == "0":
            reset = response.headers.get("X-RateLimit-Reset")
            raise RateLimitError(path, int(reset) if reset and reset.isdigit() else None)
        if response.status >= 400:
            raise GitHubError(response.status, path, _error_message(response.body))
        try:
            return json.loads(response.body.decode("utf-8")), response.headers
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise GitHubError(response.status, path, f"JSON の解析に失敗: {error}") from error

    def get(self, path: str, params: Mapping[str, str] | None = None) -> Any:
        return self.get_url(_url(path, params))[0]

    def get_optional(self, path: str, params: Mapping[str, str] | None = None) -> Any | None:
        """404 を None として返す。削除済みの Issue など、無いことが正常な参照に使う。"""
        try:
            return self.get(path, params)
        except GitHubError as error:
            if error.status == 404:
                return None
            raise

    def paginate(self, path: str, params: Mapping[str, str] | None = None) -> Iterator[Any]:
        """配列を返す endpoint を `Link` ヘッダに従って最後まで辿る。"""
        merged = {"per_page": str(PER_PAGE), **(params or {})}
        url: str | None = _url(path, merged)
        while url:
            body, headers = self.get_url(url)
            if not isinstance(body, list):
                raise GitHubError(200, path, "配列の応答を期待した")
            yield from body
            url = next_page_url(url, headers.get("Link"))


def _url(path: str, params: Mapping[str, str] | None) -> str:
    url = API_ROOT + path
    if params:
        url += "?" + urllib.parse.urlencode(sorted(params.items()))
    return url


def _error_message(body: bytes) -> str:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return body[:200].decode("utf-8", errors="replace")
    if isinstance(data, Mapping) and isinstance(data.get("message"), str):
        return data["message"]
    return "unknown error"
