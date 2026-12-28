# Frontend data builders

The [daily refresh](../.github/workflows/data-refresh.yml) runs these builders against the [data workspace](../data/README.md). From the repository root, `npm run data:frontend` rebuilds the calendar, screener and symbol files with [build_frontend_data.py](build_frontend_data.py).

| Stage | Implementation |
| --- | --- |
| Load earnings and market history | [DuckDB views and events](build_earnings_events.py) · [Baseline math](math_baseline.py) |
| Resolve the displayed forecast | [Method selection](frontend_data/display_forecast.py) · [Provenance checks](frontend_data/display_payloads.py) |
| Reconcile outcomes | [Realized moves](frontend_data/realized_moves.py) · [TwelveData fallback](twelvedata_basic.py) |
| Rank tickers | [Market caps](pull_market_caps.py) · [Popularity weights](build_popular_weights.py) |
| Prepare research evidence | [Historical universe](build_research_history.py) · [Model validation](build_public_validation.py) · [Control snapshot](build_control_plane_snapshot.py) |
| Check publication | [Contract validation](validate_public_contracts.py) · [Schemas](../schemas/README.md) |

Keep reusable transformations in [frontend_data/](frontend_data/), deterministic inputs in [fixtures/](fixtures/) and [tests](tests/) beside the builders. Run `python -m pytest tools/tests -q` in the [pipeline environment](../CONTRIBUTING.md#data-and-forecasts).

## TwelveData quota

Environment variables such as `DATA_DIR` and `DUCKDB_PATH` live in `config/.env.local`; see [`.env.example`](../.env.example). TwelveData fallback requires `TWELVEDATA_API_KEY` in the environment that runs `build_frontend_data.py`. Optional tuning variables include `TWELVEDATA_DAILY_CREDIT_LIMIT` (default `792`), `TWELVEDATA_BATCH_SIZE` (default `8`), `TWELVEDATA_BATCH_DELAY_SEC` (default `61`), and `TWELVEDATA_LEDGER_PATH` (default `data/twelvedata_usage_ledger.json`).

By default, TwelveData credits are also mirrored into the shared provider ledger (`data/provider_usage_ledger.json`) so press-release/enrichment usage and realized-move fallback usage share one daily cap. Set `TWELVEDATA_SHARE_PROVIDER_LEDGER=0` only for isolated local tests. After realized moves and historical averages, leftover credits may run a small local-vs-TwelveData validation sample controlled by `TWELVEDATA_VALIDATION_SAMPLE_SIZE` (default `8`) and `TWELVEDATA_VALIDATION_DELTA_PCT` (default `0.005`).

Preview planned credits without spending them:

```bash
python tools/build_frontend_data.py --twelvedata-dry-run
```
