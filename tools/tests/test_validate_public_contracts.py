from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import tools.validate_public_contracts as contracts

EMPTY_ROWS_SHA256 = "sha256:4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"


def test_committed_public_contracts_validate() -> None:
    # research-history.json is a materialized/generated artifact and is not
    # guaranteed to exist in a clean source checkout. Baseline CI validates the
    # committed corpus here; generated-history fixtures below exercise the
    # strict research-history gate directly.
    checks = [
        contracts.validate_schema_documents,
        contracts.validate_screener,
        contracts.validate_symbol_payloads,
        contracts.validate_forecast_surface_parity,
        contracts.validate_dashboard_evidence,
        contracts.validate_control_plane,
        contracts.validate_model_validation,
    ]
    for check in checks:
        check()


def test_validate_repo_skips_missing_materialized_research_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    public.mkdir()

    monkeypatch.setattr(contracts, "PUBLIC", public)

    called: list[str] = []
    monkeypatch.setattr(contracts, "validate_schema_documents", lambda: called.append("schema"))
    monkeypatch.setattr(contracts, "validate_screener", lambda: called.append("screener"))
    monkeypatch.setattr(contracts, "validate_symbol_payloads", lambda: called.append("symbols"))
    monkeypatch.setattr(contracts, "validate_forecast_surface_parity", lambda: called.append("parity"))
    monkeypatch.setattr(contracts, "validate_dashboard_evidence", lambda: called.append("evidence"))
    monkeypatch.setattr(contracts, "validate_control_plane", lambda: called.append("control"))
    monkeypatch.setattr(contracts, "validate_model_validation", lambda: called.append("model"))
    monkeypatch.setattr(
        contracts,
        "validate_research_history",
        lambda: (_ for _ in ()).throw(AssertionError("research history should be skipped")),
    )

    passed = contracts.validate_repo()

    assert "research history" not in passed
    assert called == ["schema", "screener", "symbols", "parity", "evidence", "control", "model"]


def test_screener_contract_fails_closed_on_count_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    public = tmp_path / "public"
    public.mkdir()
    (public / "screener.json").write_text(
        json.dumps(
            {
                "metadata": {
                    "version": "v1",
                    "as_of_date": "2026-09-01",
                    "generated_at": "2026-09-02T00:00:00Z",
                    "event_count": 2,
                },
                "events": [
                    {
                        "ticker": "AAPL",
                        "earnings_date": "2026-10-01",
                        "as_of_date": "2026-09-01",
                        "em_method": "ml_lightgbm",
                    }
                ],
            }
        )
    )
    monkeypatch.setattr(contracts, "PUBLIC", public)

    with pytest.raises(contracts.ContractError, match="event_count"):
        contracts.validate_screener()



def _write_forecast_surface_fixture(
    public: Path,
    *,
    calendar_forecast: dict,
    symbol_forecast: dict,
    artifact_as_of: str = "2026-09-18",
) -> None:
    weeks = public / "weeks"
    symbols = public / "symbols"
    weeks.mkdir(parents=True)
    symbols.mkdir(parents=True)
    (weeks / "2026-09-14.json").write_text(
        json.dumps(
            {
                "metadata": {"as_of_date": artifact_as_of},
                "events": [
                    {
                        "ticker": "FDX",
                        "earnings_date": "2026-09-16",
                        "timing": "after_market_close",
                        **calendar_forecast,
                    }
                ]
            }
        )
    )
    (symbols / "FDX.json").write_text(
        json.dumps(
            {
                "symbol": "FDX",
                "as_of_date": "2026-09-18",
                "straddle_features": [],
                "earnings_history": [],
                "expected_move": {
                    "earnings_date": "2026-09-16",
                    **symbol_forecast,
                },
            }
        )
    )


def test_forecast_surface_parity_rejects_fdx_style_split_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    _write_forecast_surface_fixture(
        public,
        calendar_forecast={"hist_move_avg_4q": 0.009487},
        symbol_forecast={
            "display_forecast_pct": 0.036898,
            "display_forecast_method": "ml",
        },
    )
    monkeypatch.setattr(contracts, "PUBLIC", public)

    with pytest.raises(contracts.ContractError, match="calendar is missing resolved headline forecast"):
        contracts.validate_forecast_surface_parity()


@pytest.mark.parametrize(("week_session", "symbol_session", "expected_error"), [
    ("after_market_close", "bmo", "cannot resolve a headline forecast"),
    ("bmo", "amc", "calendar is missing resolved headline forecast"),
    ("bmo", "before_open", None),
])
def test_surface_parity_compares_only_forecasts_for_the_published_session(
    tmp_path, monkeypatch, week_session, symbol_session, expected_error,
):
    _write_forecast_surface_fixture(
        tmp_path, calendar_forecast={"timing": week_session, "em_iv_pct": 0.06},
        symbol_forecast={"timing": symbol_session, "iv_pct": 0.06},
    )
    (tmp_path / "calendar-reference.json").write_text(json.dumps({
        "release_id": "test", "window": {"start": "2026-09-14", "end": "2026-09-18"},
        "events": [{"ticker": "FDX", "earnings_date": "2026-09-16", "timing": "amc"}],
    }))
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    if expected_error:
        with pytest.raises(contracts.ContractError, match=expected_error):
            contracts.validate_forecast_surface_parity()
    else:
        contracts.validate_forecast_surface_parity()


def test_reported_calendar_mean_cannot_replace_a_missing_median(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = {
        "ml_publication_status": "held", "display_forecast_method": "ml",
        "display_forecast_pct": 0.061995, "em_ml_pct": 0.061995,
        "hist_move_med_4q": None,
    }
    _write_forecast_surface_fixture(
        tmp_path, calendar_forecast={**held, "hist_move_avg_4q": 0.11},
        symbol_forecast=held,
    )
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path)
    contracts.validate_forecast_surface_parity()


def test_forecast_surface_parity_accepts_same_ml_headline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    forecast = {
        "display_forecast_pct": 0.036898,
        "display_forecast_method": "ml",
    }
    _write_forecast_surface_fixture(
        public,
        calendar_forecast=forecast,
        symbol_forecast=forecast,
    )
    monkeypatch.setattr(contracts, "PUBLIC", public)

    contracts.validate_forecast_surface_parity()


@pytest.mark.parametrize("component_only", [False, True], ids=["headline", "hover"])
@pytest.mark.parametrize(
    ("calendar_iv", "accepted"),
    [(0.115667, True), (0.1156670001, False), (0.115668, False)],
)
def test_forecast_surface_parity_decimal_tolerance_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    component_only: bool, calendar_iv: float, accepted: bool,
) -> None:
    # The failed ISRG refresh compared 0.115667 to 0.115666. Their decimal
    # difference is exactly the existing 1e-6 tolerance, although subtracting
    # their binary floats yields 1.000000000001e-6.
    public = tmp_path / "public"
    ml = {"em_ml_pct": 0.07} if component_only else {}
    _write_forecast_surface_fixture(
        public,
        calendar_forecast={**ml, "em_iv_pct": calendar_iv},
        symbol_forecast={**ml, "iv_pct": 0.115666},
    )
    monkeypatch.setattr(contracts, "PUBLIC", public)

    if accepted:
        contracts.validate_forecast_surface_parity()
    else:
        with pytest.raises(contracts.ContractError, match="mismatch"):
            contracts.validate_forecast_surface_parity()


def test_forecast_surface_parity_still_rejects_different_methods_at_equal_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    public = tmp_path / "public"
    _write_forecast_surface_fixture(
        public,
        calendar_forecast={"em_iv_pct": 0.115666},
        symbol_forecast={"em_ml_pct": 0.115666},
    )
    monkeypatch.setattr(contracts, "PUBLIC", public)
    with pytest.raises(contracts.ContractError, match="resolved headline mismatch"):
        contracts.validate_forecast_surface_parity()




def test_forecast_surface_parity_resolves_legacy_symbol_iv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    _write_forecast_surface_fixture(
        public,
        calendar_forecast={
            "display_forecast_pct": 0.042778,
            "display_forecast_method": "historical",
            "hist_move_med_4q": 0.050543,
        },
        symbol_forecast={
            "earnings_date": "2026-09-16",
            "iv_pct": 0.133805,
            "straddle_pct": 0.0755,
        },
    )
    # Fixture helper writes FDX; rename it to ABM and align identities.
    week_path = public / "weeks" / "2026-09-14.json"
    week = json.loads(week_path.read_text())
    week["events"][0]["ticker"] = "ABM"
    week_path.write_text(json.dumps(week))
    symbol_path = public / "symbols" / "FDX.json"
    symbol = json.loads(symbol_path.read_text())
    symbol["symbol"] = "ABM"
    symbol["expected_move"]["earnings_date"] = "2026-09-16"
    (public / "symbols" / "ABM.json").write_text(json.dumps(symbol))
    symbol_path.unlink()
    monkeypatch.setattr(contracts, "PUBLIC", public)

    with pytest.raises(contracts.ContractError, match="resolved headline mismatch"):
        contracts.validate_forecast_surface_parity()


def test_forecast_surface_parity_does_not_age_pre_event_snapshot_into_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    forecast = {
        "display_forecast_pct": 0.07,
        "display_forecast_method": "ml",
        "em_ml_pct": 0.07,
    }
    _write_forecast_surface_fixture(
        public,
        calendar_forecast=forecast,
        symbol_forecast={
            **forecast,
            "iv_pct": 0.15,
            "straddle_pct": 0.13,
        },
        artifact_as_of="2026-09-15",
    )
    symbol_path = public / "symbols" / "FDX.json"
    symbol = json.loads(symbol_path.read_text())
    symbol["earnings_history"] = [
        {"date": "2026-06-01", "actual": 0.04},
        {"date": "2026-03-01", "actual": -0.06},
        {"date": "2025-12-01", "actual": 0.05},
        {"date": "2025-09-01", "actual": -0.07},
    ]
    symbol_path.write_text(json.dumps(symbol))
    monkeypatch.setattr(contracts, "PUBLIC", public)

    # The event is 2026-09-16, but this committed artifact was captured on
    # 2026-09-15. Missing reported-only hover components must not become a
    # failure later just because the CI runner's wall clock advances.
    contracts.validate_forecast_surface_parity()


def test_forecast_surface_parity_requires_reported_hover_components(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    forecast = {
        "display_forecast_pct": 0.07,
        "display_forecast_method": "ml",
        "em_ml_pct": 0.07,
    }
    _write_forecast_surface_fixture(
        public,
        calendar_forecast=forecast,
        symbol_forecast={
            **forecast,
            "iv_pct": 0.15,
            "straddle_pct": 0.13,
        },
    )
    # Give the ticker page enough prior realized history to expose a median.
    symbol_path = public / "symbols" / "FDX.json"
    symbol = json.loads(symbol_path.read_text())
    symbol["earnings_history"] = [
        {"date": "2026-06-01", "actual": 0.04},
        {"date": "2026-03-01", "actual": -0.06},
        {"date": "2025-12-01", "actual": 0.05},
        {"date": "2025-09-01", "actual": -0.07},
    ]
    symbol_path.write_text(json.dumps(symbol))
    monkeypatch.setattr(contracts, "PUBLIC", public)

    with pytest.raises(contracts.ContractError, match="hover component mismatch"):
        contracts.validate_forecast_surface_parity()


def test_model_validation_preserves_decision_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evidence = tmp_path / "public" / "evidence"
    evidence.mkdir(parents=True)
    (evidence / "model-validation.json").write_text(
        json.dumps(
            {
                "schema": "quantiv.public-model-validation.v1",
                "generated_at": "2026-09-02T00:00:00Z",
                "model_source": {
                    "kind": "baked_fallback",
                    "bundle_id": None,
                    "artifact_sha256": None,
                },
                "summary": {
                    "supported_horizons": [1],
                    "validation_row_observations": 10,
                    "weighted_model_mae": 0.04,
                    "weighted_straddle_mae": 0.06,
                    "weighted_relative_mae_improvement": 0.33,
                    "weighted_coverage": {},
                },
                "horizons": [{"horizon_days": 1}],
                "validation_protocol": {
                    "decision_scope": "live_execution",
                    "live_trading_eligible": True,
                },
                "current_evidence": {},
            }
        )
    )
    monkeypatch.setattr(contracts, "PUBLIC", tmp_path / "public")

    with pytest.raises(contracts.ContractError, match="research-only"):
        contracts.validate_model_validation()


def test_preview_research_history_must_be_display_limited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    public.mkdir()
    (public / "research-history.json").write_text(
        json.dumps(
            {
                "schema": contracts.PREVIEW_UNIVERSE_SCHEMA,
                "source": {
                    "kind": "display_payload_fallback",
                    "completeness": "source_level",
                    "symbol_payloads": 1,
                    "as_of_min": "2026-09-01",
                    "as_of_max": "2026-09-01",
                },
                "evidence_rule": "preview",
                "decision_scope": "end_of_day_research",
                "live_trading_eligible": False,
                "event_count": 0,
                "events": [],
            }
        )
    )
    monkeypatch.setattr(contracts, "PUBLIC", public)

    with pytest.raises(contracts.ContractError, match="display_limited"):
        contracts.validate_research_history()


def _retired_membership() -> dict:
    empty = {
        "rows": [],
        "row_count": 0,
        "pages": 0,
        "sha256": EMPTY_ROWS_SHA256,
    }
    return {
        "status": "verified",
        "method": "bounded_provider_query_for_explicit_retirement_ledger",
        "configured_tickers": [],
        "earnings": dict(empty),
        "corporate_actions": {
            "splits": dict(empty),
            "dividends": dict(empty),
        },
        "missing_earnings_tickers": [],
        "installed_event_rows": 0,
        "corporate_action_control": {
            "receipt_id": "fixture",
            "source_options_date": "2026-09-10",
            "split_rows": 0,
            "dividend_rows": 0,
            "retired_split_rows": 0,
            "retired_dividend_rows": 0,
        },
    }


def _seal_source_level_history(payload: dict) -> dict:
    identity = {
        key: value
        for key, value in payload.items()
        if key not in {"universe_id", "generated_at"}
    }
    encoded = json.dumps(
        identity,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    payload["universe_id"] = "sha256:" + hashlib.sha256(encoded).hexdigest()
    return payload


def _source_level_history() -> dict:
    payload = {
        "schema": contracts.SOURCE_UNIVERSE_SCHEMA,
        "source": {
            "kind": "analytical_duckdb",
            "completeness": "source_level",
            "as_of_date": "2026-09-10",
            "retired_membership": _retired_membership(),
        },
        "evidence_rule": "fixture",
        "decision_scope": "end_of_day_research",
        "live_trading_eligible": False,
        "event_count": 1,
        "audit": {
            "candidate_event_count": 1,
            "eligible_event_count": 1,
            "excluded_event_count": 0,
            "source_duplicate_rows_collapsed": 0,
            "exclusion_counts": {},
            "exclusions": [],
        },
        "events": [
            {
                "ticker": "AAPL",
                "date": "2026-08-01",
                "timing": "before_market_open",
                "actual": 0.10,
                "realized_abs": 0.10,
                "implied": 0.08,
                "implied_as_of": "2026-07-31",
                "implied_expiration": "2026-08-01",
                "implied_quality_status": "decision_eligible_eod",
                "edge": 0.02,
                "ratio": 1.25,
                "outside_implied": True,
                "realized_window": {
                    "pre_date": "2026-07-31",
                    "pre_price": 100.0,
                    "post_date": "2026-08-01",
                    "post_price_adjusted": 110.0,
                },
            }
        ],
        "generated_at": "2026-09-10T00:00:00+00:00",
    }
    return _seal_source_level_history(payload)


def _write_research_history(
    public: Path,
    payload: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    public.mkdir()
    (public / "research-history.json").write_text(json.dumps(payload))
    monkeypatch.setattr(contracts, "PUBLIC", public)


def test_source_level_research_history_accepts_sealed_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_research_history(tmp_path / "public", _source_level_history(), monkeypatch)
    contracts.validate_research_history()


@pytest.mark.parametrize("closed", ["2026-07-03", "2026-07-25"])
def test_research_rejects_options_observed_on_closed_days(tmp_path, monkeypatch, closed):
    payload = _source_level_history()
    payload["events"][0]["implied_as_of"] = closed
    _write_research_history(tmp_path / "public", _seal_source_level_history(payload), monkeypatch)
    with pytest.raises(contracts.ContractError, match="option observation.*session"):
        contracts.validate_research_history()


def test_source_level_research_history_checks_event_arithmetic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    payload["events"][0]["ratio"] = 99.0
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="ratio arithmetic"):
        contracts.validate_research_history()


def test_source_level_research_history_rejects_live_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    payload["live_trading_eligible"] = True
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="live-trading"):
        contracts.validate_research_history()


def test_source_level_research_history_requires_retired_membership_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    del payload["source"]["retired_membership"]
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="retired_membership"):
        contracts.validate_research_history()


def test_source_level_research_history_rejects_tampered_membership_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    payload["source"]["retired_membership"]["earnings"]["sha256"] = "sha256:" + "b" * 64
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="digest"):
        contracts.validate_research_history()


def test_source_level_research_history_rejects_stale_universe_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    payload["source"]["source_revision"] = "tampered-after-sealing"
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="canonical content"):
        contracts.validate_research_history()


def test_source_level_research_history_rejects_resealed_post_cutoff_price(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    payload["events"][0]["realized_window"]["post_date"] = "2026-09-11"
    _seal_source_level_history(payload)
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="extends after source as-of"):
        contracts.validate_research_history()


def test_source_level_research_history_rejects_future_action_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    payload["source"]["retired_membership"]["corporate_action_control"]["source_options_date"] = "2026-09-11"
    _seal_source_level_history(payload)
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="corporate-action source date"):
        contracts.validate_research_history()


def test_source_level_research_history_rejects_future_retired_earnings_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    public = tmp_path / "public"
    payload = _source_level_history()
    row = {
        "ticker": "OLD",
        "date": "2026-09-10",
        "timing": "before_market_open",
    }
    membership = payload["source"]["retired_membership"]
    membership["configured_tickers"] = ["OLD"]
    membership["earnings"] = {
        "rows": [row],
        "row_count": 1,
        "pages": 1,
        "sha256": "sha256:" + hashlib.sha256(
            json.dumps([row], sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest(),
    }
    membership["missing_earnings_tickers"] = []
    _seal_source_level_history(payload)
    _write_research_history(public, payload, monkeypatch)

    with pytest.raises(contracts.ContractError, match="event on/after source as-of"):
        contracts.validate_research_history()


@pytest.mark.parametrize("method", ["historical", "historical_prior", "options_math", "options_indicative"])
def test_upcoming_signature_prefers_iv_over_independent_history(method):
    assert contracts._resolved_forecast_signature({
        "earnings_date": "2099-10-21", "display_forecast_pct": 0.08,
        "display_forecast_method": method, "em_iv_pct": 0.12,
        "hist_move_med_4q": 0.09,
    }, historical_fallback=0.10) == ("options_math", 0.12)


def test_upcoming_signature_requires_eligible_ml_and_preserves_reported_history():
    event = {"earnings_date": "2099-10-21", "em_ml_pct": 0.07,
             "display_forecast_pct": 0.08, "display_forecast_method": "historical"}
    assert contracts._resolved_forecast_signature({**event, "ml_publication_status": "held"}) == ("historical", 0.08)
    assert contracts._resolved_forecast_signature({**event, "ml_publication_status": "eligible"}) == ("ml", 0.07)
    assert contracts._resolved_forecast_signature({**event, "em_ml_pct": None, "eps_actual": 0}) == ("historical", 0.08)


def test_upcoming_symbol_signature_uses_prior_historical_median():
    symbol = {"expected_move": {}, "earnings_history": [
        {"date": "2026-07-16", "actual": 0.09},
        {"date": "2026-04-16", "actual": -0.07},
    ]}
    assert contracts._symbol_page_signature(symbol, "2099-10-21")[0] == ("historical", 0.08)


@pytest.mark.parametrize(("overrides", "headline"), [
    ({}, ("ml", 0.103453)),
    ({"ml_publication_status": "held"}, ("historical", 0.20)),
    ({"forecast_frozen_eligible": False}, ("historical", 0.20)),
    ({"ml_snapshot_date": "2026-11-05"}, ("historical", 0.20)),
    ({"ml_publication_status": "held", "implied_as_of": "2026-11-04", "implied": 0.08},
     ("straddle_implied", 0.08)),
])
def test_rolled_symbol_headline_respects_historical_ml_publication(overrides, headline):
    row = {
        "date": "2026-11-05", "em_ml_pct": 0.103453, "ml_snapshot_date": "2026-10-16",
        "display_forecast_method": "ml", "display_forecast_pct": 0.103453,
        "forecast_frozen_eligible": True, **overrides,
    }
    symbol = {
        "expected_move": {"earnings_date": "2026-11-16", "em_ml_pct": 0.40, "ml_publication_status": "eligible"},
        "earnings_history": [row, {"date": "2026-08-05", "actual": 0.20}, {"date": "2026-05-05", "actual": -0.20}],
    }
    assert contracts._symbol_page_signature(symbol, row["date"])[0] == headline


@pytest.mark.parametrize("mutation", [
    {"display_forecast_pct": 0.08}, {"ml_status": "available"},
    {"ml_publication_status": "eligible"}, {"em_ml_pct": 0.07},
])
def test_explicit_unavailable_public_contract_rejects_a_forecast_value(tmp_path, monkeypatch, mutation):
    public = tmp_path / "public"
    public.mkdir()
    event = {
        "ticker": "TEST", "earnings_date": "2099-10-21", "as_of_date": "2026-10-15",
        "em_method": "ml_unavailable", "display_forecast_method": "ml_unavailable",
        "display_forecast_pct": None, "display_forecast_as_of": "2026-10-15",
        "ml_status": "unavailable_model", "ml_publication_status": "held", **mutation,
    }
    (public / "screener.json").write_text(json.dumps({
        "metadata": {"version": "v1", "as_of_date": "2026-10-15", "generated_at": "2026-10-15", "event_count": 1},
        "events": [event],
    }))
    monkeypatch.setattr(contracts, "PUBLIC", public)
    with pytest.raises(contracts.ContractError, match="ML unavailable"):
        contracts.validate_screener()


def test_explicit_unavailable_signature_never_recovers_stale_eligible_raw_ml():
    assert contracts._resolved_forecast_signature({
        "display_forecast_method": "ml_unavailable", "display_forecast_pct": None,
        "em_ml_pct": 0.07, "ml_publication_status": "eligible",
    }) is None
