# Historical out-of-sample model admission

The [historical admission workflow](../.github/workflows/historical-model-admission.yml) can qualify a frozen model on historical events excluded from its own training and selection. [Prospective evaluation](INDEPENDENT_MODEL_EVALUATION.md#prospective-promotion-evidence) uses predictions recorded ahead of future events.

## Evidence

Use a fresh candidate trained before a sealed historical test period. Preserve the full source training tables, reserve one common 180-day calendar window across all requested leads in a separate workspace, and purge every development table against the earliest reserved snapshot across the entire candidate. Hyperparameter tuning, early stopping, quantile fitting and calibration use development rows only. The frozen candidate is scored across three chronological test blocks. Each requires at least 30 matched observations. This fixed-origin backtest measures the frozen candidate only.

For each lead time and cohort, require at least 200 distinct events and 200 matched baseline observations. Measure absolute error against the matched baseline and check stability across blocks. Cluster uncertainty separately by issuer and earnings week, then use conservative confidence bounds with a Bonferroni adjustment across declared comparisons.

The [original policy](../apps/ml/ml/historical_admission.py) evaluated point forecasts and five quantiles together. A coverage error over 0.08 could block both. The point forecast policy allows a passing point estimate to stand on its own while withholding intervals that fail calibration. [Reassessment](PAIRED_BENCHMARKS.md#how-certain-is-the-difference) preserves the same models, predictions and test events. It provides no new independent observations.

Sign retained inputs, predictions, policy, split/exposure metadata, source model manifest and validation receipt identities. Disclose that historical model-family exposure and historical calendar vintages are not globally established. Do not describe current-run exclusion as proof that no researcher previously saw those outcomes. Reject unsafe feature or label timing. No retrospective evidence enters the prospective prediction ledger.

Persist a signed reservation in the durable event registry before fitting. Persist the exact native candidate claim before reading reserved outcomes. Event claims span all leads, so changing directories, packaging timestamps, selected heads or model weights cannot manufacture another independent test from consumed events.

## Partial serving

The tested source bundle remains immutable. Derive a signed serving bundle containing only passing lead heads, with identical native and metadata artifacts. Its authenticated capability map restricts cohorts per head. Embed the signed source manifest and admission receipt so verification does not depend on mutable external claims. Legacy bundle identities and rollback behavior remain compatible.

Every batch, backend, forecast validation and publication path enforces exact declared heads and admitted cohorts. Unsupported combinations remain unavailable. A newer refit cannot inherit exact-artifact admission.

## Operations

Stage genuine provider-backed corporate-action coverage and verified data releases before broad historical evaluation. Historical training admission never grants current production activation. Preserve current-session price, corporate-action, event identity, options eligibility where applicable, drift, prediction replay, exact-bundle activation and import ordering checks. Retain prior champion for rollback and persist the prospective monitor.

Quarantine issuers with invalid provider action records using retained raw query evidence and exhaustive pagination proofs. Keep them visible as unavailable. Enforce authenticated action coverage in scoring and monitoring, including legacy rollback artifacts.

The API verifies the current signed monitor and data-release identity before using a cache or database snapshot. Signed eligibility binds the exact canonical feature vector, spot, scoring timestamp, model, event, snapshot and lead. A same-day source correction or failed database import therefore revokes older inputs. Rollback refreshes monitoring after exact activation/import when current source checks pass.

For independently admitted historical head/cohort cells, fewer than 100 current feature vectors makes covariate stability statistically underpowered and is reported as a monitoring warning. Preserve actual sample counts and `covariate_status=insufficient_data`. Historical qualification alone cannot establish current distribution stability. This exception requires the authenticated historical capability and at least 200 development reference rows. Normally observed features that are entirely missing remain a hard hold even below the usual missingness sample minimum. Current freshness, source coverage, protocol, corruption and native checks remain binding. Legacy bundles retain their existing sampling gate.

Run backtests before promotion, archive evidence regardless of outcome, and publish only when both historical qualification and current operational gates pass. If data remain stale or every cell fails, report that result explicitly and preserve the serving hold.

The manual historical-admission workflow separates source preparation, fitting and activation. Long fitting does not hold the daily-refresh execution lock. An exact retained qualified bundle can retry activation without refitting or consuming its historical test again.
