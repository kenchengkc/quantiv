# Quantiv

Quantiv forecasts **how far a U.S. stock will move around earnings**, in either direction. LightGBM estimates the absolute move and five percentiles for lead times of 1–25 calendar days. The [live calendar](https://usequantiv.com) preserves forecasts made before each report.

[Research Lab](https://usequantiv.com/research) · [Forecast validation](https://usequantiv.com/validation) · [Architecture](docs/ARCHITECTURE.md) · [Local setup](CONTRIBUTING.md)

## How much does the baseline matter?

Across **130,236 matched forecasts for 7,592 earnings events**, the model reduced mean absolute error by **17.70%** against the original benchmarks. Fitting one multiplier per benchmark and lead time narrowed the gain to **4.62%**.

Replay the [October 2026 comparison](scripts/research/earnings_benchmark.py) from the repository root with Python 3.11. It runs offline with the standard library.

```sh
python3 -m research.earnings_benchmark
```

The baseline uses a near-the-money straddle when quotes qualify, otherwise the median absolute move over up to four prior reports. Errors are in percentage points. Positive savings favor the model over the calibrated baseline.

| Options data | Forecasts | Original MAE | Calibrated MAE | Model MAE | Error saved (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Usable quotes | 32,873 | 6.932 | 4.386 | 4.332 | +0.054 (−0.024 to +0.111) |
| No usable quotes | 97,363 | 5.881 | 5.612 | 5.303 | +0.309 (+0.190 to +0.405) |
| **Combined** | **130,236** | **6.146** | **5.303** | **5.058** | **+0.245 (+0.144 to +0.339)** |

The interval with usable quotes includes zero. Because the groups contain different forecasts, this comparison cannot isolate the contribution of options features.

This was an **exploratory** analysis of point forecasts. We chose calibration after seeing the initial results and fit multipliers using outcomes available before March 26, 2026. Each lead time counts separately. We excluded 11,002 forecasts without a baseline and resampled 26 earnings weeks.

The replay checks [published totals](docs/research/earnings-2026-10.json) by lead time and week, then recomputes scores and intervals. Add `--json` for the breakdown. [Rebuilding the totals](docs/PAIRED_BENCHMARKS.md#what-the-replay-verifies) requires the original forecast archive.

The [preregistered follow-up](docs/research/optionless-t1/README.md) tests a frozen model one day before earnings on January–June 2027 events without usable quotes. The [scoring workflow](.github/workflows/optionless-study.yml) can publish a [verdict](docs/research/optionless-t1/results.md) from July 15, 2027.

## From market close to publication

Suppose a company reports before Tuesday’s open after a Monday holiday. Friday’s close starts the earnings return. A forecast using Friday’s inputs is **four calendar days ahead**. The [ledger tests](scripts/tests/test_event_forecast_ledger.py) cover this distinction.

- [Training](apps/ml/ml/training_split.py) excludes labels unavailable at the split. [Scoring](docs/ML_FORECAST_COVERAGE.md) uses the exact lead time implied by the verified price snapshot.
- [Prospective evaluation](docs/INDEPENDENT_MODEL_EVALUATION.md#prospective-promotion-evidence) compares frozen candidates on matching events, lead times and input dates. It excludes backfills.
- [Publication](scripts/frontend_release.py) verifies uploaded files in Cloudflare R2 before updating the Git release pointer. Next.js serves that release even if [FastAPI](apps/backend/services/predict_service.py) cannot update forecasts with live prices.

[Development experiments](docs/research/earnings-experiments.md) · [Documentation](docs/README.md) · [Security](SECURITY.md) · [GPL v3.0](LICENSE)

Quantiv is for research and education.
