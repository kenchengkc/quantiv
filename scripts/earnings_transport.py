"""Bounded downloads for public issuer announcements and SEC filings."""

import re
import time
from urllib.parse import urlsplit

import requests


MAX_BYTES = 4 * 1024 * 1024
# Allowed hosts, request budget, minimum seconds between starts, total seconds.
ISSUER_LIMITS = (32, 1.0, 90)
PROVIDERS = {
    "sec_filing": ({"www.sec.gov", "data.sec.gov"}, 120, 0.5, 180),
    "issuer_press_release": ({"www.globenewswire.com"}, *ISSUER_LIMITS),
    "financialcontent": ({"markets.financialcontent.com"}, *ISSUER_LIMITS),
}


class _DirectSession(requests.Session):
    def get_redirect_target(self, resp):
        # Even with redirects disabled, requests buffers redirect bodies to
        # prepare Response.next. Decline the target before it reads any bytes.
        return None


class BoundedFetch:
    """Share one session and one budget across the index, feeds and documents."""

    def __init__(self, provider: str):
        self._hosts, self._limit, self._spacing, seconds = PROVIDERS[provider]
        self._session = _DirectSession()
        self._session.trust_env = False  # Ignore ambient proxies and .netrc credentials.
        self._session.headers["User-Agent"] = "Quantiv earnings calendar (ken@quantiv.app)"
        self._start = self._next = time.monotonic()
        self._deadline = self._start + seconds
        self._end = None
        self._requests = self._failures = self._consecutive = 0
        self._reason = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._end = time.monotonic()
        self._session.close()

    @property
    def stopped(self) -> bool:
        return self._reason is not None

    @property
    def stats(self) -> dict:
        end = self._end if self._end is not None else time.monotonic()
        return {
            "requests": self._requests, "limit": self._limit, "failures": self._failures,
            "stop_reason": self._reason, "elapsed_seconds": round(end - self._start, 3),
        }

    def __call__(self, url: str) -> bytes | None:
        if self.stopped or self._end is not None:
            return None
        try:
            target = urlsplit(url)
        except ValueError:
            return None
        if target.scheme != "https" or target.netloc not in self._hosts or target.fragment:
            return None
        if target.query and not (
            target.netloc == "markets.financialcontent.com" and target.path == "/stocks/news/provider/gnwcq"
            and re.fullmatch(r"CurrentPage=[1-7]", target.query)
        ):
            return None

        delay = self._next - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        started = time.monotonic()
        if started >= self._deadline:
            self._reason = "time_limit"
            return None
        self._requests += 1
        self._next = started + self._spacing
        try:
            body = self._download(url, started)
        except requests.RequestException:
            body = None
        finally:
            self._session.cookies.clear()
        if body is None:
            self._failures += 1
            self._consecutive += 1
        else:
            self._consecutive = 0
        if not self.stopped:
            if self._consecutive >= 3:
                self._reason = "consecutive_failures"
            elif self._requests >= self._limit:
                self._reason = "request_limit"
            elif self._next >= self._deadline or time.monotonic() >= self._deadline:
                self._reason = "time_limit"
        return body

    def _download(self, url: str, started: float) -> bytes | None:
        with self._session.get(url, timeout=(5, 10), stream=True, allow_redirects=False) as response:
            if response.status_code in {403, 429}:
                self._reason = f"HTTP {response.status_code}"
                return None
            if "Retry-After" in response.headers:
                self._reason = "Retry-After"
                return None
            if response.status_code != 200:
                return None
            body = bytearray()
            for chunk in response.iter_content(65536):
                if len(body) + len(chunk) > MAX_BYTES or time.monotonic() - started > 20:
                    return None
                body.extend(chunk)
            return bytes(body) if body else None
