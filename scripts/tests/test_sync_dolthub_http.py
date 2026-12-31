import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pyarrow.parquet as pq
import pytest

from scripts import sync_dolthub as dolt


@pytest.fixture
def stocks_api(tmp_path, monkeypatch):
    replies = []
    requests = []
    closed = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            requests.append((self.client_address, parse_qs(urlsplit(self.path).query)["q"][0]))
            status, headers, body = replies.pop(0)
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

        def finish(self):
            super().finish()
            closed.set()

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(sys, "argv", ["sync_dolthub.py", "--ohlcv", "--days", "0"])
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setattr(dolt, "STOCKS_API", f"http://127.0.0.1:{server.server_port}/stocks")
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield replies, requests, closed
        finally:
            server.shutdown()
            thread.join()


def test_ohlcv_cli_reuses_connection_across_pages_and_preserves_pacing(stocks_api, monkeypatch, tmp_path):
    replies, requests, closed = stocks_api
    date = "2026-10-09"
    row = {"date": date, "act_symbol": "AAA", "open": 1, "high": 3, "low": 1, "close": 2, "volume": 7}
    replies.extend([
        (200, {}, {"query_execution_status": "Success", "rows": [{"date": date}]}),
        (200, {}, {"query_execution_status": "RowLimit", "rows": [row]}),
        (200, {}, {"query_execution_status": "Success", "rows": []}),
    ])
    waits = []
    monkeypatch.setattr(dolt, "ROW_LIMIT", 1)
    monkeypatch.setattr(dolt.time, "sleep", waits.append)

    dolt.main()

    assert len(requests) == 3
    assert len({address for address, _ in requests}) == 1
    assert closed.wait(timeout=1)
    assert "act_symbol > 'AAA'" in requests[2][1]
    assert waits == [0.3, 0.3]
    partition = next(tmp_path.rglob("*.parquet"))
    assert pq.ParquetFile(partition).read().column("act_symbol").to_pylist() == ["AAA"]


def test_query_reports_each_attempt_without_retry_time_or_sensitive_data(stocks_api, monkeypatch, capsys):
    replies, requests, closed = stocks_api
    replies.extend([
        (429, {"Retry-After": "9"}, {}),
        (503, {"Retry-After": "1"}, {}),
        (200, {}, {"query_execution_status": "RowLimit", "rows": [{"date": "2026-10-09"}]}),
        (200, {}, {"query_execution_status": "Success", "rows": []}),
    ])
    waits = []
    ticks = iter([0, 0.125, 9.125, 9.375, 13.375, 13.875, 14, 14.125])
    monkeypatch.setattr(dolt.time, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(dolt.time, "sleep", waits.append)

    dolt.main()

    assert waits == [9, 4]
    assert requests[0] == requests[1] == requests[2]
    assert closed.wait(timeout=1)
    log = capsys.readouterr().out
    assert "SELECT" not in log and "127.0.0.1" not in log
    metrics = [dict(part.split("=") for part in line.split()[1:])
               for line in log.splitlines() if line.startswith("[dolthub]")]
    assert [(item["repo"], item["attempt"], item["status"], item["rows"],
             float(item["elapsed_ms"]), float(item["retry_s"])) for item in metrics] == [
        ("stocks", "1", "HTTP429", "0", 125, 9),
        ("stocks", "2", "HTTP503", "0", 250, 4),
        ("stocks", "3", "RowLimit", "1", 500, 0),
        ("stocks", "1", "Success", "0", 125, 0),
    ]


def test_cli_closes_session_on_retry_exhaustion_and_does_not_advance_cursor(stocks_api, monkeypatch, capsys):
    replies, requests, closed = stocks_api
    replies.extend([(429, {}, {})] * 3)
    waits = []
    monkeypatch.setattr(dolt.time, "sleep", waits.append)

    with pytest.raises(RuntimeError, match="HTTP429") as failure:
        dolt.main()

    failure_message = str(failure.value)
    del failure
    assert len(requests) == 3
    assert waits == [2, 4]
    assert closed.wait(timeout=1)
    assert not dolt.metadata_path().exists()
    log = capsys.readouterr().out + failure_message
    assert "SELECT" not in log and "127.0.0.1" not in log
    assert "attempt=3 status=HTTP429" in log


def test_provider_deadline_is_identifiable_without_logging_the_query(stocks_api, monkeypatch, capsys):
    replies, requests, _ = stocks_api
    replies.extend([
        (200, {}, {"query_execution_status": "Error",
                   "query_execution_message": "query error: context deadline exceeded SELECT private"}),
        (200, {}, {"query_execution_status": "Success", "rows": [{"date": "2026-10-09"}]}),
        (200, {}, {"query_execution_status": "Success", "rows": []}),
    ])
    waits = []
    monkeypatch.setattr(dolt.time, "sleep", waits.append)
    dolt.main()
    assert waits == [2]
    assert requests[0] == requests[1]
    log = capsys.readouterr().out
    assert "status=QueryDeadline" in log
    assert "SELECT" not in log
