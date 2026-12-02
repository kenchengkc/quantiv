import json
import sys
from unittest.mock import Mock

from provider_probes import probe_alphavantage_voi as probe


def test_probe_stops_on_quota_without_recording_or_printing_the_key(monkeypatch, tmp_path, capsys):
    key = "synthetic-options-probe-key"
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", key)
    output = tmp_path / "probe.json"
    older_result = {
        "symbol": "IBM",
        "function": probe.HISTORICAL_FUNCTION,
        "ok": False,
        "error": "Premium API access is required for synthetic-older-key",
    }
    output.write_text(json.dumps({"results": [older_result]}))
    monkeypatch.setattr(sys, "argv", [
        "probe", "--output", str(output), "--universe", "manual", "--symbols", "MSFT,AAPL",
    ])
    payload = {"Information": f"Daily rate limit for your API key {key}"}
    response = Mock(ok=True)
    response.json.return_value = payload
    monkeypatch.setattr(probe.requests, "get", Mock(return_value=response))

    assert probe.main() == 0

    contents = output.read_text()
    report = json.loads(contents)
    assert report["calls_made"] == 1
    assert report["stopped_reason"] == "quota_limited"
    assert next(r for r in report["results"] if r["symbol"] == "IBM")["error"] == "entitlement_denied"
    assert "synthetic-older-key" not in contents
    assert key not in contents
    assert key not in capsys.readouterr().out


def test_probe_transport_failure_does_not_print_the_request_url(monkeypatch, tmp_path, capsys):
    key = "synthetic-options-probe-key"
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", key)
    output = tmp_path / "probe.json"
    monkeypatch.setattr(sys, "argv", [
        "probe", "--output", str(output), "--universe", "manual", "--symbols", "MSFT",
    ])
    get = Mock(side_effect=probe.requests.ConnectionError(f"https://example.test/?apikey={key}"))
    monkeypatch.setattr(probe.requests, "get", get)

    assert probe.main() == 1

    captured = capsys.readouterr()
    assert "ConnectionError" in captured.err
    assert key not in captured.err + captured.out
    assert not output.exists()
