# Quantiv

Quantiv is a live earnings calendar that predicts **how far a U.S. stock might move in either direction**. It records forecasts before announcements and tests whether a model can beat simple estimates from options prices or past earnings moves.

[Open the calendar](https://usequantiv.com) · [Explore the Research Lab](https://usequantiv.com/research) · [Replay the benchmark](#replay-the-benchmark) · [Engineering decisions](#engineering-decisions)

## How much does the model add?

In an exploratory historical comparison of **130,236 forecasts across 7,592 earnings events**, Quantiv’s LightGBM models reduced mean absolute error by **17.70%** against simple forecasts. After calibrating those forecasts, the advantage fell to **4.62%**. The model predictions and outcomes stayed fixed.

The historical benchmark used the combined price of a near-the-money call and put divided by their strike when options qualified. Otherwise it used the median absolute move over up to four prior reports. For each benchmark and lead time, we [fitted one multiplier](scripts/research/earnings_archive.py#L15-L26) using outcomes available before March 26, 2026.

One day before earnings, the options multiplier was 0.54424. A 10% estimate became 5.44%. Across 1,776 one-day forecasts with usable options, that adjustment cut the benchmark’s error from 6.260 to 4.356 percentage points. The model scored 4.336, a difference of **about 0.02 percentage points**.

### Results across all 25 lead times

Errors are in percentage points. A 5% forecast against a 6% move misses by one point. Error saved is the calibrated benchmark’s error minus the model’s error.

| Options data | Forecasts | Original | Calibrated | Model | Error saved (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Usable quotes | 32,873 | 6.932 | 4.386 | 4.332 | +0.054 (−0.024 to +0.111) |
| No usable quotes | 97,363 | 5.881 | 5.612 | 5.303 | +0.309 (+0.190 to +0.405) |
| **Combined** | **130,236** | **6.146** | **5.303** | **5.058** | **+0.245 (+0.144 to +0.339)** |

With usable quotes, the interval includes zero. Without them, the model saved **0.309 percentage points** on average. The two groups differ in which events they cover. Isolating the value of options features would require retraining with and without them on identical events.

**Limits of the October 2026 evaluation**

- Each matched forecast counts once. A report observed at several lead times contributes several rows. We excluded 11,002 forecasts without a usable baseline.
- We chose calibration after seeing the original results. The intervals resample 26 earnings weeks and do not adjust for companies recurring across weeks or multiple comparisons.
- These scores measure the predicted size of each move. We kept all 50 combinations of lead time and options availability, including the 20 that failed a separate check on predicted ranges or percentiles. [Methods and limitations](docs/PAIRED_BENCHMARKS.md)

### Replay the benchmark

From the repository root, run either command with Python 3.11. Both work offline using only the standard library. No accounts or data downloads are required.

```bash
python3 -m research.earnings_benchmark
python3 -m research.earnings_benchmark --json
```

The [replay](scripts/research/earnings_benchmark.py) checks the [published error totals](docs/research/earnings-2026-10.json) by week and lead time, then recomputes scores and intervals. The JSON output includes every multiplier and sample count. Rebuilding those totals from individual predictions requires the [original evaluation archive](docs/PAIRED_BENCHMARKS.md#what-the-replay-verifies).

## The prospective test

Can a frozen model beat the calibrated historical median **one calendar day before earnings without usable options**?

We [registered the hypothesis and decision rule](https://github.com/kenchengkc/quantiv/tree/f5be77f0e72781918f3e2c06923043a4404b31af/docs/research/optionless-t1) before the January–June 2027 study window. We froze a different model version for this test and kept the [one-day multiplier](docs/research/optionless-t1/protocol.json) from the historical comparison.

- **Eligibility.** The input snapshot, prediction and recording must all fall on the preceding calendar day in New York. Each company and report date counts once.
- **Evidence.** The minimum is 200 matched events across at least two companies and 12 earnings weeks. We resample by company and separately by week. Both 95% intervals for error saved must lie entirely above zero for a win.
- **Publication.** The [study job](.github/workflows/optionless-study.yml) scores no outcomes before July 15, 2027. The first verified run on or after that date publishes [one verdict](docs/research/optionless-t1/results.md), including a loss, an inconclusive result or insufficient evidence.

One [regression test](scripts/tests/test_optionless_study.py#L131-L140) supplies 200 matched events in a single week. The correct verdict is `insufficient`.

## Engineering decisions

In the [Labor Day test case](scripts/tests/test_event_forecast_ledger.py#L39-L46), a company reports before Tuesday’s open after a Monday holiday. Friday’s close is the starting price for measuring the reaction. But a forecast using Friday’s inputs is **four calendar days ahead** and cannot enter the one-day study.

| Failure to guard against | Design decision | Inspect |
| --- | --- | --- |
| A late forecast appears timely | The ledger checks when the model ran as well as the date on its inputs. A morning prediction misses the deadline for a before-open report that day. | [Ledger](scripts/event_forecast_ledger.py) · [Deadline tests](scripts/tests/test_event_forecast_ledger.py#L58-L72) |
| A retrained model gets credit for outcomes it already saw | Weekly evaluation compares the candidate with the deployed model on matching events, lead times and input dates after training and selection. Promotion has its own accuracy, calibration and data quality checks. The study cannot trigger it. | [Evaluation code](apps/ml/ml/prospective_admission.py) · [Promotion policy](docs/INDEPENDENT_MODEL_EVALUATION.md#prospective-promotion-evidence) |
| A partial upload breaks the calendar | The publisher reads the archive and manifest back from Cloudflare R2 before changing the release ID in Git. A retry can reuse a verified upload. | [Publisher](scripts/frontend_release.py#L343-L391) · [Corruption and retry tests](scripts/tests/test_frontend_publication_transfer.py#L167-L201) |

### From market data to the website

- **Training.** DuckDB reads Parquet market data. Quantiv trains separate [LightGBM models](apps/ml/model_trainer.py) for 1–25 calendar days to earnings. The point forecast minimizes absolute error. Five additional models per lead time estimate percentiles for prediction ranges.
- **Serving.** Next.js on Vercel serves a [verified release](docs/runbooks/ARTIFACT_MATERIALIZATION.md). A quote worker shares prices through Redis. Readers can request a [new forecast](apps/backend/services/predict_service.py) from FastAPI on Railway using the latest stock price and saved inputs in Postgres. The options keep their original date.
- **Inspection.** Compare companies in the [screener](https://usequantiv.com/screener), export a [research snapshot](docs/RESEARCH_SNAPSHOTS.md) or examine errors by lead time on the [validation page](https://usequantiv.com/validation).

[System architecture](docs/ARCHITECTURE.md) · [Model controls](docs/MODEL_CONTROL_PLANE.md) · [Project documentation](docs/README.md)

<details>
<summary>How to read a forecast on the calendar</summary>

For a stock at \$100, a 5% forecast means a move of about \$5 in either direction. The [forecast label](tools/frontend_data/display_forecast.py) identifies the first eligible estimate available for that report.

| Label | How Quantiv gets the estimate |
| --- | --- |
| ML forecast | A model uses past earnings reactions, recent price variation and options quotes when they qualify. |
| IV forecast | Multiply annual implied volatility by the square root of the time to expiration in years. At 40% volatility with seven days left, `40% × √(7 / 365) ≈ 5.5%`. |
| Straddle implied | Add the midpoint prices of a call and put with the same expiration and a strike near the stock price. Divide by the stock’s closing price on the observation date. A \$3 call and \$2 put on a \$100 stock imply 5%. |
| Historical median | Take the median absolute move across the company’s two to four most recent eligible reports. |
| Historical prior | When company history is insufficient, use the median absolute move across the broader set of stocks over the preceding 730 days. |

The percentage beside the ticker can change while the forecast stays fixed. **LIVE** marks a fresh quote, **CLOSE** identifies a dated closing change and **AS OF** gives the observation time or date. **REALIZED** is the signed move across the earnings announcement. [Quote and reaction rules](apps/frontend/lib/earningsReaction.ts)

For a before-open announcement, compare the previous trading day’s close with the announcement day’s close. For an after-close announcement, compare that day’s close with the next trading day’s close. Quantiv accounts for splits and cash dividends. A 6% drop and a 6% gain both give the model a target of 6%. [Price calculation](apps/ml/ml/causal_features.py)

[Methodology](https://usequantiv.com/about) · [Forecast timing](docs/ML_FORECAST_COVERAGE.md) · [Watchlist](https://usequantiv.com/sign-in?redirect_url=%2Fwatchlist)

</details>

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
