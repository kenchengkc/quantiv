# Quantiv

Quantiv forecasts **how far a U.S. stock might move after earnings**. Pick a company on the calendar to compare the model’s estimate with options prices and previous reports. Once the company reports, compare the forecast recorded beforehand with the actual move.

[Calendar](https://usequantiv.com) · [Screener](https://usequantiv.com/screener) · [Research Lab](https://usequantiv.com/research) · [Validation](https://usequantiv.com/validation) · [Watchlist](https://usequantiv.com/sign-in?redirect_url=%2Fwatchlist) · [Methodology](https://usequantiv.com/about)

## Can a simpler forecast close the gap?

In the October 2026 historical evaluation, Quantiv reduced mean absolute error by **17.70%** against the original benchmarks. Fitting one multiplier per benchmark and lead time on earlier data narrowed that advantage to **4.62%**.

The comparison covers **130,236 matched forecasts for 7,592 earnings events**. Each forecast counts once, so a report observed at several lead times contributes several rows. Errors below are in percentage points. A forecast of 5% against a move of 6% misses by one point.

| Market data available | Forecasts | Calibrated benchmark error | Model error | 95% interval for error saved |
| --- | ---: | ---: | ---: | ---: |
| Usable options | 32,873 | 4.386 | 4.332 | −0.024 to +0.111 |
| No usable options | 97,363 | 5.612 | 5.303 | +0.190 to +0.405 |
| **Combined** | **130,236** | **5.303** | **5.058** | **+0.144 to +0.339** |

The historical benchmark used the combined call and put price divided by the strike when options qualified, and the company’s historical median otherwise. We resampled whole earnings weeks to estimate uncertainty. With usable options, the interval includes zero. Without usable options, the model reduced error by **5.51%** against the calibrated median. That finding motivated a separate test on future reports.

### Replay the historical comparison

Run this from the repository root with Python 3.11. It works offline with the standard library and requires no accounts or market data downloads.

```bash
python3 -m research.earnings_benchmark
```

The command verifies published aggregate error totals and recomputes the scores and intervals. The analysis is **exploratory** because we chose calibration after seeing the original results. [Inspect the methodology, exclusions and archive verification](docs/PAIRED_BENCHMARKS.md).

### Test the hypothesis on future reports

Can a frozen model beat the calibrated historical median **one day before earnings without usable options**? We [registered the rules](docs/research/optionless-t1/README.md) before the January–June 2027 study window. The input snapshot, prediction and recording must all fall on the preceding calendar day in New York.

The first verified analysis on or after **July 15, 2027** will publish a [single result](docs/research/optionless-t1/results.md), including a loss, an inconclusive result or insufficient evidence. The study has no role in [production model promotion](docs/INDEPENDENT_MODEL_EVALUATION.md).

## Reading the calendar

For a stock at \$100, a 5% forecast means a move of about \$5 in either direction. The [forecast label](tools/frontend_data/display_forecast.py) identifies the first eligible estimate available for that report.

| Label | How Quantiv gets the estimate |
| --- | --- |
| ML forecast | A model uses past earnings reactions, recent price variation and options quotes when they qualify. |
| IV forecast | Multiply annual implied volatility by the square root of the time to expiration in years. At 40% volatility with seven days left, `40% × √(7 / 365) ≈ 5.5%`. |
| Straddle implied | Add the midpoint prices of a call and put with the same expiration and a strike near the stock price. Divide by the stock’s closing price on the observation date. A \$3 call and \$2 put on a \$100 stock imply 5%. |
| Historical median | Take the median absolute move across the company’s two to four most recent eligible reports. |
| Historical prior | When company history is insufficient, use the median absolute move across the broader set of stocks over the preceding 730 days. |

The percentage beside the ticker can change while the forecast stays fixed. **LIVE** marks a fresh quote, **CLOSE** identifies a dated closing change and **AS OF** gives the observation time or date. **REALIZED** is the signed move across the earnings announcement. [Quote and reaction rules](apps/frontend/lib/earningsReaction.ts)

## How the model works

**Measure the reaction.** For a before-open announcement, compare the previous trading day’s close with the announcement day’s close. For an after-close announcement, compare that day’s close with the next trading day’s close. Quantiv accounts for splits and cash dividends. A 6% drop and a 6% gain both give the model a target of 6%. [Price calculation](apps/ml/ml/causal_features.py)

**Match the lead time.** Quantiv trains a separate LightGBM model for each lead time from 1 to 25 calendar days. Monday’s close for a Wednesday report uses the two-day model. If the latest close is missing, Quantiv can use the preceding trading session and selects the model for the actual observation date. [Forecast timing](docs/ML_FORECAST_COVERAGE.md)

**Check accuracy and uncertainty.** The point estimate minimizes absolute error. Five more models per lead time estimate the 10th, 25th, 50th, 75th and 90th percentiles. The validation checks measure how often actual moves fall inside the predicted ranges. For example, about half should land between the 25th and 75th percentiles. [Training code](apps/ml/model_trainer.py) · [Historical checks](apps/ml/ml/historical_admission.py)

**Evaluate a challenger.** Weekly retraining can produce a candidate while the current model keeps serving readers. Quantiv records both models’ first predictions, then compares them on matching reports, lead times and input dates once outcomes are available. Backfilled forecasts cannot count toward promotion. [Independent evaluation](docs/INDEPENDENT_MODEL_EVALUATION.md)

## How the site works

| Request | Data path |
| --- | --- |
| Open the calendar or a ticker | A daily GitHub Actions job reads Parquet data with DuckDB and builds the forecasts ahead of time. Next.js on Vercel serves the [verified release](docs/runbooks/ARTIFACT_MATERIALIZATION.md) pinned in Git. The published estimates remain available if live scoring goes offline. |
| Refresh stock quotes | A worker writes shared quotes to Upstash Redis. A [backup worker](apps/frontend/app/api/cron/refresh-prices/route.ts) can take over when the first worker’s lock expires. After hours, the [closing price refresh](apps/frontend/app/api/cron/refresh-broad/route.ts) uses the same weeks and reporting dates as the calendar. |
| Recalculate with a new stock price | Vercel signs a request to the [FastAPI service](apps/backend/services/predict_service.py) on Railway. It reads the original inputs from Neon Postgres, updates the price-dependent fields and scores again. The options keep their original date. |
| Export research | The [screener and ticker exports](docs/RESEARCH_SNAPSHOTS.md) include a snapshot ID so a reader can identify the exact result. The [Research Lab](docs/RESEARCH_LAB.md) lets you compare groups of historical reports. |

The [forecast ledger](scripts/event_forecast_ledger.py) preserves what Quantiv predicted before each report. The [release job](scripts/r2_push_frontend.sh) verifies the calendar and ticker data together and uploads them to Cloudflare R2 before updating the [release ID in Git](apps/frontend/frontend-release.json). A failed upload leaves the previous release in place.

In October 2026, Quantiv had 120,000+ earnings records, 10,000+ searchable tickers and 150+ monthly active users.

[System architecture](docs/ARCHITECTURE.md) · [Model controls](docs/MODEL_CONTROL_PLANE.md) · [Project documentation](docs/README.md)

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

## Code

| Directory | Contents |
| --- | --- |
| [apps/frontend](apps/frontend/) | Next.js website, API routes and browser tests |
| [apps/ml](apps/ml/) | Forecast models, training code and tests |
| [apps/backend](apps/backend/) | FastAPI prediction service and quote worker |
| [scripts/research](scripts/research/) | Benchmark replay, prospective evaluation and research experiments |
| [scripts](scripts/README.md) | Data refresh, validation and publication |
| [tools](tools/README.md) | Tools that build the site’s data files |

[Contributing](CONTRIBUTING.md) · [Report a security issue](SECURITY.md) · [GPL v3.0 license](LICENSE)

Quantiv is for research and education.
