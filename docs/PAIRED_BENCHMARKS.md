# How much does a stronger baseline change the result?

**Fitting one multiplier to each simple forecast reduced Quantiv's historical advantage from 17.70% to 4.62%.** The biggest change came from forecasts with usable options quotes. The model predictions, events and outcomes stayed fixed throughout the comparison.

From the repository root, replay the [published error totals](research/earnings-2026-10.json) offline with Python 3.11. The first command prints the comparison. The second includes all 25 lead times, fitted multipliers and sample counts.

```bash
python3 -m research.earnings_benchmark
python3 -m research.earnings_benchmark --json
```

## Results

The target is the size of the stock's adjusted price move across the earnings announcement, regardless of direction. A forecast of 5% against a realized move of 7% has an absolute error of two percentage points. Lower mean absolute error (MAE) is better.

| Forecast group | Matched forecasts | Original MAE | Calibrated MAE | Model MAE | Model gain over original | Model gain over calibrated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Usable options | 32,873 | 6.932 | 4.386 | 4.332 | 37.51% | 1.24% |
| No usable options | 97,363 | 5.881 | 5.612 | 5.303 | 9.82% | 5.51% |
| Combined | 130,236 | 6.146 | 5.303 | 5.058 | 17.70% | 4.62% |

The [October 2026 evaluation](https://github.com/kenchengkc/quantiv/actions/runs/38836200619) contains 141,238 point forecasts for events from April 20 through October 14. The comparison excludes 11,002 without a usable historical median. All three methods use exactly the same remaining rows. The 7,592 distinct matched events can appear at several lead times and can change groups as quote availability changes.

Each forecast has equal weight. We sum errors before computing the relative reduction, `1 − model MAE / baseline MAE`. An event observed at ten lead times contributes ten times as much as one observed once. These results describe the evaluated forecasts. They do not measure the experience of every calendar visitor.

## What changed

With usable quotes, the original benchmark is the price of a near-the-money call and put together, divided by the strike. Otherwise it is the median absolute move over the last four reports. Each lead time from 1 to 25 calendar days has its own pair of multipliers.

For each group, fit a multiplier `a` that minimizes the sum of `|actual − a × baseline|` on development rows. Only labels available strictly before March 26, 2026, qualify. For positive baselines this is the weighted median of `actual / baseline`, weighted by the baseline. Zero forecasts contribute constant loss during fitting and remain in scoring. Missing benchmarks cannot form pairs.

For example, one day before earnings the fitted straddle multiplier is 0.54424. A 10% estimate becomes 5.44%. Across 1,776 matched forecasts, MAE falls from 6.260 to 4.356 percentage points. The model scores 4.336. That leaves a much smaller difference to explain.

## How certain is the difference?

The replay subtracts model error from calibrated error. Positive values favor the model. It resamples all observations from the same earnings week together, preserving repeated forecasts and shared weekly conditions. Each of 5,000 draws samples 26 weeks with replacement, using Python's random seed 18. We divide each draw's total error difference by its matched count and take the 2.5th and 97.5th percentiles.

| Group | Error saved in percentage points | 95% interval |
| --- | ---: | ---: |
| Usable options | +0.054 | −0.024 to +0.111 |
| No usable options | +0.309 | +0.190 to +0.405 |
| Combined | +0.245 | +0.144 to +0.339 |

The options interval includes zero. The result without usable quotes motivated a [preregistered forward test](research/optionless-t1/README.md). Comparing the two groups cannot isolate the value of options features because the underlying events differ. That question requires retraining with and without those features on identical events.

This is **exploratory**. We chose calibration after seeing the original historical results. The intervals condition on the fitted forecasts, use only 26 weeks and do not account for repeated issuers across weeks or multiple comparisons. The archive does not establish complete historical calendar revisions or provider arrival times.

We keep all 50 lead-time and quote-availability combinations to avoid selecting on the test results. In the original evaluation, 30 passed and 20 failed the interval or quantile calibration check. Those 20 account for 46,474 matched forecasts. A [later policy reassessment](../apps/ml/ml/historical_admission.py#L827-L860) separated point forecasts from ranges without changing the predictions. This study scores only the point forecasts and has no role in [model promotion](INDEPENDENT_MODEL_EVALUATION.md).

## What the replay verifies

The offline command checks the aggregate file digest, reconciles error sums and matched counts by lead time and week, then recomputes MAE, relative improvements and intervals. The aggregate file contains counts and absolute error sums in percentage points. It omits individual quotes, forecasts and labels. Distinct event counts and fitted multipliers are supplied by the archive step.

To independently rebuild the totals, use the project's [Python environment](../CONTRIBUTING.md#data-and-forecasts) and a local copy of the historical admission directory for bundle `629386dcbf2736b8868df166bd54c5a656c197a34c55d1d7be44b5b9bc12c2ff`. The directory must contain `receipt.json`, `development_T1.parquet` through `development_T25.parquet` and the corresponding `predictions_T*.parquet` files.

```bash
python3 -m research.earnings_benchmark --verify-archive /path/to/admission
```

[Archive verification](../scripts/research/earnings_archive.py) checks the pinned receipt digest and each input digest, validates the temporal boundary and event identities, refits all 50 multipliers, checks the original scores and compares the rebuilt aggregates with the published file. This uses the frozen predictions. It does not retrain LightGBM or independently verify the provider observations.

## Compare your own paired forecasts

For row-level data, the [paired forecast CLI](../scripts/research/paired_benchmark.py) takes a CSV. The small synthetic example exercises the command with the project's Python dependencies installed.

```bash
printf 'issuer,actual,model,baseline\nA,4,4.5,6\nB,5,4,4\nC,3,5,4\n' > /tmp/quantiv-pairs.csv
python scripts/research/paired_benchmark.py /tmp/quantiv-pairs.csv \
  --actual actual --model model --baseline baseline --cluster-column issuer
```

The general CLI reports **model minus baseline** error, so a negative difference favors the model. It counts incomplete pairs before missing cluster labels. Add `--group-column sector --min-group-size 20` for a file with sectors. Groups with too few rows or clusters appear in `skipped_groups`. Their complete pairs still contribute to the overall score.
