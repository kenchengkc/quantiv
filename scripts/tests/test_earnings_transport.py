"""Exercise request preparation, pacing and response limits without network I/O."""

from io import BytesIO
from types import SimpleNamespace

import pytest
import requests

import earnings_transport as transport


SEC = "https://www.sec.gov/files/company_tickers.json"
DATA = "https://data.sec.gov/submissions/CIK0000001234.json"
WIRE = "https://www.globenewswire.com/RssFeed/announcements"


@pytest.fixture
def http(monkeypatch):
    state = SimpleNamespace(now=0.0, calls=[], replies=[])
    monkeypatch.setattr(transport, "time", SimpleNamespace(
        monotonic=lambda: state.now, sleep=lambda seconds: setattr(state, "now", state.now + seconds),
    ))

    def send(session, request, **kwargs):
        state.calls.append((state.now, request))
        assert not session.trust_env
        assert not kwargs["allow_redirects"] and kwargs["stream"]
        assert all(0 < n <= 15 for n in kwargs["timeout"])
        assert session.get_adapter(request.url).max_retries.total == 0
        assert "Authorization" not in request.headers and "Cookie" not in request.headers
        session.cookies.set("id", "secret")
        reply = state.replies.pop(0) if state.replies else (200, {}, b"ok")
        if isinstance(reply, Exception):
            raise reply
        response = requests.Response()
        response.status_code, headers, content = reply
        response.headers.update(headers)
        response.raw = BytesIO(content)
        return response

    monkeypatch.setattr(requests.Session, "send", send)
    return state


@pytest.mark.parametrize("provider,url,limit,spacing", [
    ("sec_filing", SEC, 120, 0.5), ("issuer_press_release", WIRE, 32, 1.0),
])
def test_budget_includes_initial_lookups_and_never_sends_credentials(http, provider, url, limit, spacing):
    with transport.BoundedFetch(provider) as fetch:
        assert fetch(url) == b"ok"
        for _ in range(limit - 1):
            assert fetch(DATA if provider == "sec_filing" else url) == b"ok"
        assert fetch.stopped and fetch(url) is None
    assert [at for at, _ in http.calls] == [index * spacing for index in range(limit)]
    assert fetch.stats == {"requests": limit, "limit": limit, "failures": 0,
                           "stop_reason": "request_limit", "elapsed_seconds": (limit - 1) * spacing}
    assert http.calls[0][1].headers["User-Agent"] == "Quantiv earnings calendar (ken@quantiv.app)"


@pytest.mark.parametrize("provider,url,seconds", [
    ("sec_filing", SEC, 180), ("issuer_press_release", WIRE, 90),
])
def test_deadline_applies_even_when_pacing_would_cross_it(http, provider, url, seconds):
    with transport.BoundedFetch(provider) as fetch:
        http.now = seconds - 0.1
        assert fetch(url) == b"ok"
        assert fetch(url) is None and fetch.stopped
    assert len(http.calls) == 1
    assert fetch.stats["stop_reason"] == "time_limit"


def test_only_exact_credential_free_provider_hosts_can_be_requested(http):
    with transport.BoundedFetch("sec_filing") as fetch:
        for url in [WIRE, "http://www.sec.gov/", "https://user@www.sec.gov/",
                    "https://www.sec.gov:9000/", "https://www.sec.gov.example.com/",
                    "https://www.sec.gov/?apikey=secret", "https://[bad", "//data.sec.gov/"]:
            assert fetch(url) is None
    with transport.BoundedFetch("issuer_press_release") as fetch:
        assert fetch(SEC) is None and fetch(DATA) is None
    assert not http.calls


@pytest.mark.parametrize("code,headers,reason", [
    (403, {}, "HTTP 403"), (429, {"Retry-After": "60"}, "HTTP 429"),
    (503, {"retry-after": "60"}, "Retry-After"),
])
def test_backoff_stops_the_whole_provider_without_retaining_error_text(http, code, headers, reason):
    http.replies.append((code, headers, b"private response"))
    with transport.BoundedFetch("sec_filing") as fetch:
        assert fetch(SEC) is None and fetch.stopped and fetch(DATA) is None
    assert len(http.calls) == 1
    assert fetch.stats["stop_reason"] == reason
    assert fetch.stats["failures"] == 1
    assert "private" not in str(fetch.stats)


def test_size_cap_includes_the_last_chunk_and_success_resets_failure_streak(http):
    maximum = b"x" * (4 * 1024 * 1024)
    http.replies.extend([
        (302, {"Location": DATA}, b""), (200, {}, maximum + b"x"), (200, {}, maximum),
        requests.Timeout(), (500, {}, b""), requests.ConnectionError(),
    ])
    with transport.BoundedFetch("sec_filing") as fetch:
        assert fetch(SEC) is None and fetch(SEC) is None
        assert fetch(SEC) == maximum
        assert fetch(SEC) is None and fetch(SEC) is None and not fetch.stopped
        assert fetch(SEC) is None and fetch.stopped and fetch(SEC) is None
    assert len(http.calls) == 6
    assert fetch.stats["failures"] == 5
    assert fetch.stats["stop_reason"] == "consecutive_failures"


def test_redirect_body_is_never_buffered_by_the_session(monkeypatch):
    class UnreadBody(BytesIO):
        def read(self, *args, **kwargs):
            pytest.fail("Redirect response body was read")

    def redirect(adapter, request, **kwargs):
        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = DATA
        response.raw = UnreadBody(b"not a submission")
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", redirect)
    with transport.BoundedFetch("sec_filing") as fetch:
        assert fetch(SEC) is None
    assert fetch.stats["failures"] == 1


@pytest.mark.parametrize("response, requests_sent, items, code", [
    ((403, {}, b"private denial"), 1, [None, None], 1),
    ((200, {}, b"<html>private denial</html>"), 2, [None, 1], 1),
    ((200, {}, b"<rss><channel/></rss>"), 2, [0, 1], 0),
])
def test_issuer_feed_check_uses_production_client_without_article_fetches(http, capsys, response,
                                                                        requests_sent, items, code):
    import json
    import earnings_issuer

    http.replies.extend([response, (200, {}, b"<rss><channel><item/></channel></rss>")])
    assert earnings_issuer.check_feeds() == code
    result = json.loads(capsys.readouterr().out)
    assert [req.url for _, req in http.calls] == list(earnings_issuer.ISSUER_FEEDS[:requests_sent])
    assert result["requests"] == requests_sent and result["feed_items"] == items
    assert "private" not in json.dumps(result)
    if code and requests_sent == 1:
        assert result["stop_reason"] == "HTTP 403"


def test_partner_uses_same_budget_but_never_fetches_globenewswire_or_arbitrary_query_strings(http):
    url = "https://markets.financialcontent.com/stocks/news/provider/gnwcq"
    http.replies.extend([(200, {}, b"ok"), (429, {}, b"stop")])
    with transport.BoundedFetch("financialcontent") as fetch:
        assert fetch(WIRE) is None
        assert fetch(url + "?CurrentPage=1&other=2") is None
        assert fetch(url + "?CurrentPage=8") is None
        assert fetch(url + "?token=secret") is None
        assert fetch(url) == b"ok"
        assert fetch(url + "?CurrentPage=1") is None and fetch.stopped
        assert fetch(url + "?CurrentPage=2") is None
    assert fetch.stats["limit"] == 32 and fetch.stats["requests"] == 2
    assert [at for at, _ in http.calls] == [0.0, 1.0]
