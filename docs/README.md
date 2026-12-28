# Quantiv documentation

Start with the [benchmark replay](../README.md#how-much-does-the-baseline-matter), [local setup](../CONTRIBUTING.md) or [system architecture](ARCHITECTURE.md).

## Forecasts and evaluation

| Question | Guides |
| --- | --- |
| What did the model beat? | [Matched forecasts and calibrated baselines](PAIRED_BENCHMARKS.md) · [Development experiments](research/earnings-experiments.md) · [Preregistered study](research/optionless-t1/README.md) |
| What information was available? | [Forecast coverage](ML_FORECAST_COVERAGE.md) · [Decision scope](DECISION_SCOPE.md) · [Forecast retention](forecast-retention.md) |
| Which models can serve predictions? | [ML package](../apps/ml/README.md) · [Independent evaluation](INDEPENDENT_MODEL_EVALUATION.md) · [Historical admission](HISTORICAL_ML_ADMISSION.md) · [Model promotion](MODEL_CONTROL_PLANE.md) |
| How do I run my own study? | [Research commands](../scripts/research/README.md) · [Research Lab](RESEARCH_LAB.md) · [Snapshots](RESEARCH_SNAPSHOTS.md) · [Retained releases](RETAINED_RESEARCH_RELEASES.md) |

## Pipeline and application

- **Data sources.** [Pipeline commands](../scripts/README.md) · [DuckDB and Parquet](DUCKDB_ARCHITECTURE.md) · [Backfills](EVENT_DATA_BACKFILL.md) · [Provider signals](PROVIDER_SIGNAL_POLICY.md)
- **Publication.** [Reconciliation](RECONCILIATION_CONTROL_PLANE.md) · [Calendar publication](INDEPENDENT_CALENDAR_PUBLICATION.md) · [Frontend builders](../tools/README.md) · [Evidence receipts](EVIDENCE_RECEIPTS.md)
- **Public data.** [Trace a number to the UI](NUMBER_TO_UI.md) · [Data contracts](PUBLIC_DATA_CONTRACTS.md) · [JSON schemas](../schemas/README.md) · [Forecast validation](VALIDATION_SURFACE.md)
- **Frontend.** [Performance](PERFORMANCE.md) · [Typography](TYPOGRAPHY.md)
- **Storage.** [Local data](../data/README.md) · [Repository state policy](REPOSITORY_STATE_POLICY.md) · [Architecture decisions](adr/README.md)

## Deployment and recovery

- [Runbooks](runbooks/README.md) · [Monitoring and alerts](SLOS.md) · [Model provenance recovery](PROVENANCE_MODEL_RECOVERY.md)
- [R2 setup](R2_SETUP.md) · [Railway setup](RAILWAY_SETUP.md) · [Runtime security](RAILWAY_RUNTIME_SECURITY.md) · [Signed ML proxy](HMAC_PROXY.md)
- [Quote worker](../workers/refresh-prices/README.md) · [Refresh scheduler](../workers/daily-refresh-scheduler/README.md)

## Historical plans

The [data strategy](archive/DATA_STRATEGY.md), [provider roadmap](archive/EXTENDED_HOURS_AND_OPTIONS_DATA_PLAN.md) and [hardening plan](archive/PRODUCTION_HARDENING_PLAN.md) describe earlier designs. Their commands and paths may have changed.
