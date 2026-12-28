# Quantiv

Quantiv forecasts **how far a U.S. stock will move around earnings**, in either direction. LightGBM models estimate the absolute move and five percentiles at lead times of 1–25 calendar days. The [live calendar](https://usequantiv.com) records what was available before each announcement.

[Research Lab](https://usequantiv.com/research) · [Forecast validation](https://usequantiv.com/validation) · [Architecture](docs/ARCHITECTURE.md) · [Run locally](#run-the-site-locally)

## Replay the benchmark

How much does a stronger baseline change the result? Across **130,236 matched forecasts for 7,592 earnings events**, the model reduced mean absolute error by **17.70%** against the original benchmarks. Fitting one multiplier per benchmark and lead time reduced that advantage to **4.62%**.

Run from the repository root with Python 3.11. The [replay](scripts/research/earnings_benchmark.py) uses only the standard library and [published aggregates](docs/research/earnings-2026-10.json).

```sh
python3 -m research.earnings_benchmark
```

Add `--json` for each lead time, sample count and multiplier. The replay verifies totals by week and lead time, then recomputes scores and intervals. [Rebuilding the totals](docs/PAIRED_BENCHMARKS.md#what-the-replay-verifies) requires the original forecast archive.

### Historical benchmark

The baseline uses a near-the-money straddle when options quotes qualify, or the median absolute move over up to four prior reports. Errors are in percentage points. Positive savings favor the model over the calibrated baseline.

| Options data | Forecasts | Original | Calibrated | Model | Error saved (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Usable quotes | 32,873 | 6.932 | 4.386 | 4.332 | +0.054 (−0.024 to +0.111) |
| No usable quotes | 97,363 | 5.881 | 5.612 | 5.303 | +0.309 (+0.190 to +0.405) |
| **Combined** | **130,236** | **6.146** | **5.303** | **5.058** | **+0.245 (+0.144 to +0.339)** |

The options interval includes zero. The two groups cover different sets of forecasts, so the comparison cannot isolate the value of options features.

This October 2026 replay was exploratory. We chose calibration after seeing the original results, then [fit the multipliers](scripts/research/earnings_archive.py) using outcomes available before March 26, 2026. Each lead time counts separately. The analysis excludes 11,002 rows without a baseline and resamples 26 earnings weeks. It scores point forecasts only. [Methods and limitations](docs/PAIRED_BENCHMARKS.md) · [Development experiments](docs/research/earnings-experiments.md)

## The prospective test

The largest savings came from forecasts without usable options quotes. Can a frozen model beat the calibrated historical median **one calendar day before earnings** for that group?

We [registered the test](https://github.com/kenchengkc/quantiv/tree/f5be77f0e72781918f3e2c06923043a4404b31af/docs/research/optionless-t1) for January–June 2027. The minimum sample is 200 paired events across at least two companies and 12 weeks. To win, both 95% intervals for error saved must lie above zero, one resampling companies and the other resampling weeks. The [workflow](.github/workflows/optionless-study.yml) scores no outcomes before July 15, 2027. It publishes [one verdict](docs/research/optionless-t1/results.md), independent of model promotion. [Protocol and exclusions](docs/research/optionless-t1/README.md)

## Engineering decisions

A company reports before Tuesday’s open after a Monday holiday. Friday’s close starts the earnings return, but a forecast using Friday’s inputs is **four calendar days ahead**. The [ledger tests](scripts/tests/test_event_forecast_ledger.py) cover this distinction.

| Problem | Design | Implementation |
| --- | --- | --- |
| Missing market close | DuckDB reads dated prices, quotes and earnings from Parquet. A one-session fallback changes the forecast horizon to match the actual snapshot. | [Features](apps/ml/ml/causal_features.py) · [Coverage rules](docs/ML_FORECAST_COVERAGE.md) |
| Look-ahead bias | The ledger checks input dates and actual scoring times. Training excludes labels unavailable at the split. | [Ledger](scripts/event_forecast_ledger.py) · [Temporal splits](apps/ml/ml/training_split.py) |
| Candidate selection | Freeze each candidate and compare first predictions on matching events, horizons and input dates. Exclude backfills. | [Promotion rules](docs/INDEPENDENT_MODEL_EVALUATION.md#prospective-promotion-evidence) · [Tests](apps/ml/tests/test_prospective_admission.py) |
| Partial release | Read files back from Cloudflare R2 and verify them before changing the Git release pointer. Retries can reuse a verified upload. | [Publisher](scripts/frontend_release.py) · [Recovery tests](scripts/tests/test_frontend_publication_transfer.py) |

Next.js serves a [verified release](docs/runbooks/ARTIFACT_MATERIALIZATION.md) on Vercel, so published forecasts remain available when live scoring goes offline. A worker shares quotes through Redis. [FastAPI](apps/backend/services/predict_service.py) can update a prediction using a new stock price and the saved feature vector in Postgres. Options inputs keep their original date.

[Model training](apps/ml/model_trainer.py) · [Calendar forecast labels](tools/frontend_data/display_forecast.py) · [Research exports](docs/RESEARCH_SNAPSHOTS.md) · [Model controls](docs/MODEL_CONTROL_PLANE.md) · [Documentation](docs/README.md)

## Run the site locally

For the full site, use Node.js 24, Python 3.11 and a local rclone remote named `r2` with read access to the frontend release. If you already have a downloaded release or local fixtures, follow the [offline setup](docs/runbooks/ARTIFACT_MATERIALIZATION.md).

Create `config/.env.local` from [.env.example](.env.example) if it does not exist. Set `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` from a Clerk development instance. To persist watchlists, set `DATABASE_URL` to your Postgres connection string.

From the repository root, install dependencies and start the site at [localhost:3000](http://localhost:3000).

```bash
npm ci
RCLONE_BIN=rclone npm run dev
```

### Frontend checks

```bash
npm run lint
npm run type-check
npm run test --workspace=apps/frontend -- --run
```

For browser tests, create `apps/frontend/.env.test.local` from the [test template](apps/frontend/.env.test.local.example). Use development keys and a dedicated user in that same Clerk instance with a `+clerk_test` email address. Set `E2E_CLERK_USER_EMAIL` to that address.

```bash
npm exec --workspace=apps/frontend -- playwright install chromium
RCLONE_BIN=rclone npm run test:e2e --workspace=apps/frontend
```

Without the test email, local runs skip the signed-in watchlist and admin publication history tests. [CI on main](.github/workflows/ci.yml) requires the email and lists each browser test in the job log.

### Data and forecasts

For the [daily refresh](.github/workflows/data-refresh.yml) or model training, create a Python environment from the repository root.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip install --no-deps -e apps/ml
```

On Windows, use `py -3.11 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` in PowerShell, then run the two install commands above.

Once the [input files](docs/R2_SETUP.md) are in `data/`, run `npm run data:views` and then `npm run data:frontend` to rebuild the site’s JSON files.

[Contributing](CONTRIBUTING.md) · [Report a security issue](SECURITY.md) · [GPL v3.0 license](LICENSE)

Quantiv is for research and education.
