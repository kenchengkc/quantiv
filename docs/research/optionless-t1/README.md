# Can Quantiv beat a calibrated historical median without options?

**Registered December 19, 2026.** We predict that Quantiv will make smaller absolute errors on average. The [fixed protocol](protocol.json) specifies one comparison and one analysis. [Study results](results.md) will report the outcome even if the model loses or there is too little evidence.

## What counts

- Earnings dates run from **January 1 through June 30, 2027**, inclusive. The first analysis is due on or after **July 15, 2027 at 00:00 UTC**. No interim accuracy estimates or early stopping.
- We follow the signed model bundle in the registration even if its production role changes. We use the first prediction in the signed monitoring ledger, including shadow forecasts. This measures the frozen model. It does not measure every forecast visitors see.
- The price snapshot must be exactly one calendar day before the announcement. Both scoring and recording must take place that day in New York after the snapshot and before the deadline. A Friday snapshot for Monday earnings does not qualify.
- An event must have a known before-open or after-close session, no usable straddle and an optionless forecast. Revised or conflicting sessions cannot establish a label. We use the existing checks for snapshot freshness, announcement deadlines, market sessions, corporate actions and mature outcomes.
- The comparator is **0.746611177998 × the median absolute move over up to four prior reports with available outcomes**, using the value saved with the forecast. We froze this multiplier from the [October calibration study](../earnings-2026-10.json) before enrollment. A zero median is valid. We never reconstruct a missing baseline from later records. [Feature definition](../../../apps/ml/ml/causal_features.py#L216)

## How we decide

For each matched company and earnings date, compute the absolute error of each forecast against the adjusted earnings move. Subtract model error from baseline error and average the differences in percentage points. Positive values favor Quantiv. A baseline error of 2.0 points and a model error of 1.5 points contribute +0.5 points.

We resample whole issuers and separately resample whole earnings weeks, keeping paired predictions together. Each calculation uses 5,000 draws. We take the lower of the two lower 95% bounds and the higher of the upper bounds. These checks assess sensitivity to each source of dependence separately.

| Verdict | Rule |
| --- | --- |
| Insufficient | Fewer than 200 paired events, two issuers or 12 earnings weeks |
| Win | Both intervals are entirely above zero |
| Loss | Both intervals are entirely below zero |
| Inconclusive | The combined bounds include zero |

We keep the fixed closing date if the model stops producing forecasts. Missing pairs count toward exclusions. A missing or invalid data release triggers a retry. It cannot establish an empty study. The report records the exact input identities used at finalization. Later revisions cannot overwrite the result.

This independent research comparison has no authority to promote, block or roll back a model. [Historical motivation](../../PAIRED_BENCHMARKS.md) · [Production admission criteria](../../INDEPENDENT_MODEL_EVALUATION.md)

## Publication

The [weekly study job](../../../.github/workflows/optionless-study.yml) checks the registration on Thursdays. Before the checkpoint it produces no scores. A manual run can verify the model and signed forecast ledger early. Once due, it verifies that prices and corporate actions cover the final reaction session and publishes the aggregate [report](results.md) through the repository's CI and Security checks. A later run leaves the published report intact.

[Original registration](https://github.com/kenchengkc/quantiv/tree/f5be77f0e72781918f3e2c06923043a4404b31af/docs/research/optionless-t1) · [Scoring code](../../../scripts/research/optionless_evaluation.py) · [Workflow history](https://github.com/kenchengkc/quantiv/actions/workflows/optionless-study.yml)
