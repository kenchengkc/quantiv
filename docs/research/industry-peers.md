# Do recent earnings reactions in the same industry improve forecasts?

**Keep the existing model.** The industry feature reduced error in all four quarters of 2025, but the gain did not carry over to the primary 2026 comparison. Both primary uncertainty intervals include zero. The feature missed the [planned threshold](industry-peers-plan.md) for an independent forward test.

## Paired results

The candidate adds one input to each per-lead model, the median absolute earnings move of at least five other recent reporters in the same industry. We used the reference forecast for usable options and whenever there were too few peers. Every method was scored on the same matched rows.

| Development window | Matched forecasts | Calibrated MAE | Reference MAE | Industry MAE | Reference gain vs calibrated | Industry gain vs calibrated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Jan 1–Mar 24, 2026, tuned](industry-peers-tuned.json) | 49,624 | 5.26701 | 4.90539 | 4.90631 | 6.87% | 6.85% |
| [Four quarters of 2025, fixed defaults](industry-peers-stability.json) | 216,664 | 5.10513 | 4.84861 | 4.84589 | 5.02% | 5.08% |

Mean absolute error (MAE) is in percentage points. Lower is better. The reference is the existing point model refit on earlier history. Reference and calibration scores reproduced the [previous experiment](earnings-experiments.md) at every lead, in each quarter and for both options groups. The different windows and tuning budgets prevent attributing the reversal to any one cause.

| Reference MAE minus industry MAE | Estimate | 95% interval by ticker | 95% interval by earnings week |
| --- | ---: | ---: | ---: |
| 2026 tuned | −0.00092 | −0.00451 to +0.00262 | −0.00681 to +0.00292 |
| 2025 fixed defaults | +0.00272 | +0.00082 to +0.00464 | +0.00076 to +0.00537 |

Positive differences favor the industry feature. Each matched forecast counts once. Giving every company report equal weight left both directions unchanged. This development exercise does not revise the [October historical benchmark](../PAIRED_BENCHMARKS.md).

## How often did the feature apply?

| Matched forecasts without usable options | Total | Classified | At least five industry peers |
| --- | ---: | ---: | ---: |
| 2026 tuned | 35,206 | 26,335 (74.80%) | 9,359 (26.58%) |
| 2025 fixed defaults | 154,937 | 117,213 (75.65%) | 32,675 (21.09%) |

Even among the 9,359 forecasts where the feature could change the primary result, the reference had slightly lower error. It scored 5.73680 points, compared with 5.74167 for industry peers and 6.26330 for calibration. In the corresponding 2025 subset, the industry model saved 0.01801 points. These subsets describe coverage and are secondary to the full comparison.

A [three-digit follow-up](sic3-peers.md) increased coverage to 35.68% in the primary window. Average error on newly covered forecasts was slightly higher than the reference in both periods.

## How we reconstructed historical industries for free

The SEC's [financial statement data sets](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets) supply the Standard Industrial Classification (SIC) assigned to a registrant at filing time. We use the later of the filing and acceptance dates. [SEC field definitions](https://www.sec.gov/files/financial-statement-data-sets.pdf#page=4)

To connect a ticker to its issuer, we use the [issuer fields](https://www.sec.gov/files/insider_transactions_readme.pdf#page=2) on Forms 3, 4 and 5 in the [insider transactions archives](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets). We use only the filing date, ticker and issuer identifier (CIK). No insider trades, prices or ownership amounts enter the model.

- Look back 180 calendar days from each snapshot, excluding the snapshot date. Require a one-to-one ticker and CIK match across the window and use that issuer's latest SIC. Recent symbol changes and multiple share classes can leave a ticker unclassified.
- Reject missing or conflicting latest codes. Exclude placeholder and non-industry codes 0000, 6770, 8880, 8888, 9995 and 9999. Never substitute a later classification.
- Fix each peer's identity at its last pre-report snapshot. Use the forecast company's identity at forecast time. Only reactions available in the preceding 30 days qualify, excluding same-day reactions. Keep one latest report per other issuer and exclude the focal ticker and issuer.
- Add the median absolute adjusted earnings move of at least five peers with the exact same four-digit SIC. The model gets this one number. Neither the codes nor the coverage indicators are features.

For example, a filing that changes a company's industry on Tuesday cannot affect Tuesday's forecast. A peer that reported on Monday after the close needs Tuesday's closing price. Its reaction can first contribute on a later snapshot.

### Interpretation

These are reconstructions from filing dates. The SEC can revise its quarterly extracts. Exact historical file delivery times and complete symbol histories are unavailable. A missing or incorrect filing can hide a change in identity. The conservative matching rule sacrifices coverage to reduce that risk. One SIC also cannot describe every business of a diversified company.

This comparison uses the same [historical development windows](earnings-experiments.md#how-time-is-handled), six-month weighting and inner chronological selection as the previous experiments. Each 2026 model gets 30 tuning trials per lead. The four 2025 fits use fixed defaults and early stopping per lead. Each forecast uses only earlier available reactions, even within an evaluation window. Model weights and calibration stay fixed during that window.

The intervals resample whole tickers and separately whole earnings weeks, each with 5,000 draws. The primary window contains just 12 earnings weeks. These intervals condition on fitted forecasts and omit the effect of multiple experiments using these development periods. This experiment has no authority over [model promotion](../INDEPENDENT_MODEL_EVALUATION.md) or the [registered one-day study](optionless-t1/README.md).

## Reproduce

Follow the [environment and historical archive instructions](earnings-experiments.md#reproduce). Get the SEC ZIPs for 2022 Q4 through 2026 Q1 from both data set pages above and put them in one directory with the [listed filenames](industry-peers-sources.json). No API key is required. The [loader](../../scripts/research/industry_peers.py) checks the SHA-256 digest of each uncompressed `sub.txt` or `SUBMISSION.tsv` table. A mismatch stops the run so a revised extract cannot silently change the comparison.

From the repository root, point the two variables at those directories.

```bash
archive=/path/to/admission
sec=/path/to/sec-zips
export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --industry "$sec" --workers 4 > industry-peers-tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --industry "$sec" --workers 2 > industry-peers-stability.json
```

The runner uses only local inputs and emits aggregate results. The separate `--peers` option runs the earlier [volatility and liquidity comparison](peer-reactions.md).
