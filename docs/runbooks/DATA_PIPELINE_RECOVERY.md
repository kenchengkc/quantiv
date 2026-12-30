# Data Pipeline Recovery

Use this runbook for failed/stale daily refreshes, rejected options candidates, provider gaps, and forecast-to-Neon import failures.

## Model drift publication holds

Daily refresh and saved-data publication recovery verify the signed monitoring
report against the exact scored forecast and active champion. Monitoring selects
events that pass individual quote, freshness, feature and forecast checks, then
applies the unchanged rolling model checks independently to each horizon/cohort.
Its signed event eligibility binds the exact subset, forecast IDs and event keys.
The full validator, Neon importer and public builder consume that subset. A
`partial` monitoring result publishes the eligible forecasts and holds the rest;
zero eligible rows skip forecast uploads and imports while independent calendar,
IV and historical estimates can publish. Retained public files and prediction
proxies enforce the same allowlist. Reported forecasts keep their original values
and dates. Signature, digest and source-integrity failures still stop the workflow.

The hold path snapshots the durable forecast archive before scoring and never
uses newly scored rows as reported-event evidence. Monitoring reports, signed
receipts and the ledger are uploaded as workflow evidence even on failure. A
successful data publication with held ML is not evidence that a new model was
promoted or that options became decision-safe. Retraining and model promotion
retain their existing gates.

When options are accepted, live scoring uses same-date prices and qualifying
quotes from the latest completed market session with the existing signed
champion. Check that the current forecast contains only that session, that its
recorded feature vectors contain the accepted quote inputs, and that its cohort
is supported by the bundle. Historical exact-horizon snapshots belong in the
retained prediction ledger, not a newly scored current batch. Unsupported rows
are withheld rather than changing the model's cohort support. Upcoming events
without an eligible current forecast use independent estimates; an older ledger
row cannot release their ML hold. Scoring does not select a nearest head or shift
a quote's source date.

Accepted options do not by themselves release an ML publication hold. The
authenticated monitoring report must identify each eligible event and bind the
selected artifact. Its current snapshot, feature, cohort and rolling evidence
checks still apply. The 100-row drift minimum and every model
activation/promotion gate remain in force. A healthy daily forecast uses the
current champion without requiring another retrain or promotion.

The scoring step emits its exact forecast path and row count for downstream
steps. An empty current batch skips nonempty forecast validation and receives
a signed `no_eligible_current_forecasts` insufficient-data hold. Inspect that
current artifact and monitoring receipt; do not validate an older file as the
new score. Independent calendar, IV and historical publication can continue
while new forecast imports and uploads remain withheld.

Options-only catch-up also restores matching volatility history. Its latest
partition must match the source count, schema and unique symbol/date keys. The
acceptance receipt records its digest and is checked again immediately before
R2 promotion. Previously completed recovery receipts without that evidence
cannot be reused for another promotion.

## Trigger symptoms

- `Daily data refresh` fails or exceeds its normal completion window.
- `data_reconciliation.json` fails strict freshness/reconciliation checks.
- `options_snapshot_status.json` says the candidate cannot score or is held/degraded.
- `daily_forecasts.json` validation fails.
- Neon import fails while the R2 data/forecast publication succeeds.
- The public control snapshot shows stale data, degraded forecast publication, or a mismatched provider state.

## Establish current state

Before rerunning anything, preserve/record:

- failing workflow run URL, head SHA, start/end time;
- `data/validation/data_reconciliation.json` artifact;
- `data/validation/options_snapshot_status.json` and quarantined candidate artifact;
- `data/validation/daily_forecasts.json`, if produced;
- current R2 runtime-state/data pointer identities;
- last successful data-refresh run and its production control snapshot;
- current model champion bundle ID;
- provider request/quota status if the failure involves Finnhub/FMP/TwelveData/DoltHub.

Do not delete a quarantined candidate before identifying why it was rejected.

## Refresh scheduling and provider cutoff

The provider-backed daily refresh still has the same hard market-session boundary:
normal runs are rejected if they start at or after 09:00 Eastern on a trading day,
and every admitted shell step is terminated at 09:35 Eastern. Optional non-price
Finnhub enrichment still skips from 09:25 Eastern to reserve live-quote capacity.
Do not add `--allow-market-hours` to a normal refresh.

The primary clock is the Cloudflare Worker under
`workers/daily-refresh-scheduler/`. It dispatches the existing GitHub workflow
at 02:00 America/New_York and checks again at 02:10. The native GitHub
`schedule` remains enabled at 02:17 Eastern as a backup because GitHub scheduled
workflows can be delayed or dropped; the off-minute backup also avoids the
platform's documented top-of-hour congestion window. A workflow-level daily claim selects the earliest normal
run on `main` for each Eastern calendar date. Later dispatched or scheduled
runs skip before provider work begins. Actual refresh/recovery jobs use
a separate execution lock so publication writes cannot overlap.

The 09:35 cutoff is intentionally not moved to compensate for dispatch jitter.
The scheduler fixes the clock source; the market-data budget boundary remains the
same.

## Provider-free recovery after an interrupted refresh

A provider-free recovery is the only deliberate exception to the whole-job 09:35
deadline. Use it only when a normal run already completed provider ingestion,
promoted an atomic R2 data release, and then failed during scoring/publication.

The recovery mode:

- requires the exact promoted `data-release` ID and reconciliation
  `manifest_id` from the interrupted run as inputs;
- materializes that release from R2 and verifies every file digest;
- materializes the last Git-pinned, verified frontend release so generated
  artifacts that are intentionally absent from a clean checkout (including
  `research-history.json`) have a trusted baseline;
- restores the saved reconciliation/options decision and the independently
  published calendar-reference release;
- matches the reconciliation ID, source dates and options file digest to the
  restored release. An accepted snapshot requires zero critical exceptions.
  A fallback requires its own verification against the restored data and
  permission to refresh with strict candidate scoring disabled.
- rechecks the R2 release ID before publishing recovered forecasts. If the
  release changed, stop and inspect the newer release before retrying.
- removes all market-data provider credentials from child commands;
- disables TwelveData fallback even if a key exists in the runner environment;
- preserves an existing source-level `research-history.json` only when its
  source as-of date matches the recovered active options snapshot; otherwise it
  reconstructs the explicit display-limited preview from recovered symbol
  payloads, never by re-querying retired-symbol providers;
- reruns scoring, forecast validation, Neon import, frontend generation,
  forecast publication receipts, runtime-state publication, and public-contract
  validation from the saved data.

It does **not** rerun DoltHub/Finnhub/FMP/Alpha Vantage/TwelveData/Polygon/Alpaca
market-data fetches, does not refresh market caps, and does not rebuild research
history from upstream sources.

Dispatch `Daily data refresh` manually with:

- `refresh_mode = provider-free-recovery`
- `recovery_release_id = <exact promoted release id>`
- `recovery_manifest_id = <exact reconciliation manifest id>`

If exact release identity or saved decision evidence cannot be verified, recovery
fails closed. In that case wait for the next provider-safe window rather than
loosening freshness or market-hours controls.


1. Determine whether the provider failure is optional/degradable or required for the downstream contract.
2. Confirm the workflow used the intended fallback/hold path rather than continuing with a partial candidate as if it were fresh.
3. If a retry is safe and provider quotas permit it, prefer `workflow_dispatch` of the owning workflow rather than manually copying files.
4. Do not relax freshness thresholds merely to make the retry pass.
5. If the provider remains unavailable, retain the last validated state and surface stale/degraded status according to the existing contract.

A substitute provider must not be introduced during an incident unless field semantics, timestamp/as-of behavior, and reconciliation rules are already defined and tested.

## Rejected/stale options candidate

The options resilience path is intentionally allowed to reject a candidate and restore a previously validated baseline.

Aggregate upcoming-event coverage below 65% and aggregate event quote rejection
are serving warnings: they do not discard a fresh, reconciled source or suppress
individually eligible forecasts. Individual quote rules, latest-session
freshness and source integrity remain mandatory. The separate per-horizon
coverage warning remains at 70%. The original aggregate limits still block model
activation, recorded separately in `quality.model_activation_eligible` and checked
again from the underlying evidence. Model promotion and rollback retain every
existing gate. See the
[September 2026 policy evaluation](../research/OPTIONS_COVERAGE_POLICY_2026_09_28.md)
for the historical comparison and its model-performance limitations. A policy
change requires a new normal reconciliation run; never relabel an old held receipt.

1. Inspect the reconciliation manifest and candidate quarantine.
2. Confirm whether rejection was caused by sync failure, row/freshness controls, or candidate timestamp evidence.
3. Verify the fallback baseline itself passes the fallback verification path and was created before the current run's candidate.
4. If scoring is held, leave scoring held. Do not copy the rejected candidate into the live Parquet location.
5. Re-run only after correcting the source/provider condition or control bug.

Recovery is successful when the next candidate passes strict reconciliation or the system remains intentionally degraded against a verified prior release.

## Earnings calendar/source failure

1. Preserve current DoltHub/Finnhub/FMP source-evidence metadata and the prior calendar reference.
2. Confirm the current run recorded fresh source-fetch evidence rather than reusing a previous run's metadata.
3. Run the calendar-integrity gate against the prior retained release.
4. If the source is unavailable, keep the previous independently published calendar reference when the publication contract permits it; do not invent current-run evidence.
5. Verify the frontend calendar identity matches the promoted calendar release before closing the incident.

## Forecast validation failure

If `daily_score.py` completes but forecast validation fails:

- do not publish/import the failed candidate as production evidence;
- inspect model bundle identity, required columns, quantile ordering/calibration/schema controls, and candidate input freshness;
- rerun from a verified input/model state rather than editing the forecast file in place;
- preserve the validation report as incident evidence.

## Neon import failure

Neon is downstream of validated forecast production; an import failure does not make the R2 forecast artifact invalid.

1. Record the exact forecast path and model bundle ID intended for import.
2. Confirm the forecast artifact passed validation and still references the expected champion.
3. Diagnose database connectivity/schema/migration/credential issues.
4. Retry the importer with the **exact validated forecast file** and expected bundle identity; do not import a different "latest" file.
5. Require/import a receipt where the production workflow supports one.

Do not rerun training merely because the database import failed.

## Verification

After recovery:

- strict freshness and reconciliation pass, or the control snapshot explicitly declares an intentional degraded/held state;
- R2 readback/pointer state matches the candidate that passed verification;
- published forecasts reference the expected model bundle;
- Neon contains the exact intended forecast identity when import is required;
- frontend/public control state is internally consistent;
- production smoke passes.

## Evidence to retain

Keep the failed reconciliation/options/forecast reports, relevant workflow logs/artifacts, release/pointer identities, provider evidence, and the successful recovery run. Open a regression issue if a bad candidate advanced farther than the intended control boundary.

## Frontend forecast-component mismatch

If `Build frontend JSON` fails with `invalid display_forecast_pct` and
`invalid display_forecast_method=None` for an event dated on the build day,
check the enrichment/validation date boundary. Event-day rows are already
frozen; a provider revision can introduce an identity without admitted
pre-event evidence. The upcoming-display invariant and its coverage counters
apply only to dates strictly after the builder's `today`. Preserve unavailable
event-day forecasts instead of recomputing them, and keep future-row validation
strict. Once the builder is repaired, use provider-free recovery with the exact
promoted data-release and restored reconciliation IDs if ingestion completed.

If withholding fails with `incompatible options provenance` after rebuilding a
same-day symbol, check that the retained canonical display forecast carries its
`options_publication_status` and `options_publication_source_date` into the
symbol projection. A frozen historical forecast under an options hold must
retain those markers and clear newly computed option inputs. Keep the
provenance guard intact; do not relabel unavailable options as eligible.

The daily generator and forecast restoration must complete before publication.
Restoration selects the frozen headline forecast separately from its option
comparison snapshot and historical context. Eligible option percentages move
with their observation date, expiry, strike, and other snapshot fields; they
must not inherit unrelated ML ranking timestamps. Same-day or post-event legacy
option observations are not eligible for restoration.

Every active reported event is synchronized back to its symbol payload, even
when its calendar row was already correct. This is necessary because a later
daily rebuild can replace the symbol projection independently. The restoration
command validates forecast parity after writing. The daily workflow then runs
all public-contract checks before staging the immutable R2 objects. CI verifies
the proposed Git pin and tests the exact release it names.

For recovery, use `scripts/restore_reported_forecasts.py --apply --today YYYY-MM-DD`
with the affected release's date, then run `tools/validate_public_contracts.py`.
Review the generated diff and preserve frozen forecast identities and realized
results. Run the provider-free recovery workflow to stage the corrected release
from saved data. The publisher pushes the deployment pointer after CI and Security pass.
Verify the live release manifest and the affected calendar and symbol files.

## Options-only catch-up after a delayed source update

If the overnight run retained an older options snapshot and DoltHub later
publishes the missing sessions, dispatch `data-refresh.yml` on `main` with:

- `refresh_mode = options-only-recovery`
- `recovery_release_id = <current promoted data release id>`
- `recovery_manifest_id = <current saved reconciliation manifest id>`
- `options_target_date = <latest completed US market session, YYYY-MM-DD>`

This manual mode accepts at most five missing market sessions and refuses an
already published target. The latest session must have a nonempty partition.
An intermediate source-empty session is retained only when its ingestion receipt
proves all source pagination buckets were exhausted with zero rows; the job does
not fabricate that day's quotes or reject a fresh target solely for this upstream
historical gap. It downloads only the missing DoltHub option chains
and the public split/dividend controls required for their active universe. It
does not call stock-price, earnings, profile, or other enrichment APIs. Normal
refresh admission, its daily claim, and the 09:35 Eastern cutoff are unchanged.
The data-only job shares the daily execution lock so it cannot race a normal
refresh or saved-data publication recovery.

The job verifies the pinned prior release, rebuilds the analytical views, and
runs the existing reconciliation and options snapshot decision. Promotion
requires an accepted candidate, `quality.decision_safe = true`, unchanged
thresholds, no fallback, matching source dates, and fresh report evidence. A
rejected candidate fails the job and preserves production; inspect the
`options-only-recovery-evidence` artifact before taking another action.

On success, `options-recovery-data-release` contains the new release pointer.
Use that release ID and the accepted reconciliation manifest ID for a new
`provider-free-recovery` publication. A data-only run does not publish the old
frontend. Before starting `model-retrain.yml`, inspect the accepted evidence and
check for an existing retrain after the promotion; dispatch only once while the
source is still the latest completed session. The retrain and subsequent
publication retain all normal validation and promotion gates.
