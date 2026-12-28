# Data contracts

[Public research contracts](../docs/PUBLIC_DATA_CONTRACTS.md) define what clients can infer from each field, including timing and decision scope. Keep secrets and administrative data out of public payloads. Version changes to required fields or consumer-visible meaning. Add optional fields only where the schema allows them.

| Schema | Artifact or endpoint |
| --- | --- |
| [`quantiv.screener.v1`](quantiv.screener.v1.schema.json) | `apps/frontend/public/screener.json` |
| [`quantiv.symbol-research.v1`](quantiv.symbol-research.v1.schema.json) | `apps/frontend/public/symbols/<TICKER>.json` |
| [`quantiv.dashboard-evidence.v1`](quantiv.dashboard-evidence.v1.schema.json) | `apps/frontend/public/evidence/forecast.json` |
| [`quantiv.control-plane.v2`](quantiv.control-plane.v2.schema.json) | `apps/frontend/public/control-plane.json` |
| [`quantiv.public-model-validation.v1`](quantiv.public-model-validation.v1.schema.json) | `apps/frontend/public/evidence/model-validation.json` |
| [`quantiv.historical-event-universe.v1`](quantiv.historical-event-universe.v1.schema.json) | source-level `apps/frontend/public/research-history.json` |
| [`quantiv.historical-event-universe.preview.v1`](quantiv.historical-event-universe.preview.v1.schema.json) | display-limited migration `research-history.json` |
| [`quantiv.historical-cohort.v1`](quantiv.historical-cohort.v1.schema.json) | `/api/research/cohort` |
| [`quantiv.research-snapshot.v1`](quantiv.research-snapshot.v1.schema.json) | `/api/research/screener-snapshot` and `/api/research/symbol-snapshot` |
| [`quantiv.independent-test-reservation.v1`](quantiv.independent-test-reservation.v1.schema.json) | [Independent evaluation](../scripts/research/independent_model_evaluation.py) test reservation |
| [`quantiv.independent-model-evaluation.v1`](quantiv.independent-model-evaluation.v1.schema.json) | [Independent evaluation](../docs/INDEPENDENT_MODEL_EVALUATION.md) report |

[CI](../.github/workflows/ci.yml) checks schema metadata and [semantic invariants](../tools/validate_public_contracts.py) against the restored release. [Contract tests](../tools/tests/test_validate_public_contracts.py) exercise the validator. Dynamic snapshots have separate frontend API and browser tests. These checks cover selected invariants and do not run full Draft 2020-12 validation on every response.
