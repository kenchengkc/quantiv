# Pipeline commands

The [daily refresh](../.github/workflows/data-refresh.yml) and [model retrain](../.github/workflows/model-retrain.yml) workflows define the execution order. Keep commands called by those workflows or [npm](../package.json) at their existing paths. Run them from the repository root with the [Python environment](../CONTRIBUTING.md#data-and-forecasts).

| Task | Entry points |
| --- | --- |
| Ingest prices and earnings | `npm run data:sync`, `npm run data:earnings:finnhub`, `npm run data:earnings:fmp` |
| Reconcile and query data | [Reconciliation](build_data_reconciliation.py) · `npm run data:views` · [Freshness check](check_duckdb_freshness.py) |
| Score and validate forecasts | `npm run ml:score` · [Pipeline validation](validate_ml_pipeline.py) · [Walk-forward validation](validate_walk_forward.py) |
| Publish a release | [Frontend builders](../tools/README.md) · [Release verifier](frontend_release.py) · [Model controls](model_control_plane.py) |
| Investigate a hypothesis | [Research commands](research/README.md) · [Walk-forward reports](../docs/INDEPENDENT_MODEL_EVALUATION.md#inspect-historical-walk-forward-results) |

## Manual work

[Provider probes](provider_probes/) inspect entitlements and response formats. [Provider policy](../docs/PROVIDER_SIGNAL_POLICY.md) requires paired evidence before experimental signals can enter production. Preview the planned requests with these commands.

```bash
npm run data:probe:providers -- --dry-run --max-calls 35
npm run data:probe:alphavantage-voi -- --dry-run
python scripts/sync_provider_enrichments.py --research-override --dry-run --max-symbols 8
```

[Maintenance](maintenance/) holds one-time tools for [database migrations](maintenance/migrate.mjs), [volatility history conversion](maintenance/csv_to_parquet_volhist.py) and [R2 bootstrap](../docs/R2_SETUP.md). Keep research and probe output under [data/research/](../data/README.md).

## Cross-run state

[Runtime state](runtime_state.py) groups restart files, cursors and caches into an immutable release. [r2_pull.sh](r2_pull.sh) verifies and restores it. `bash scripts/r2_push.sh --runtime-state-only` uploads the objects and verifies remote copies before promoting `runtime-state/current.json`.

Use [config/.env.local](../.env.example) for local settings. The [test suite](tests/) covers operational and research commands. See [Python checks](../CONTRIBUTING.md#python-checks) for the CI import paths.
