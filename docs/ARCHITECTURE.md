# Quantiv system architecture

This guide documents Quantiv's production data flow, application services, live quote system, and optional ML backend. For installation and common contributor commands, see the [contributor guide](../CONTRIBUTING.md).

## Overview

Quantiv has three independent paths:

1. **Static dashboard generation** — scheduled ingestion, validation, scoring, and JSON publication.
2. **Spot-updated ML inference** — an optional signed Vercel-to-Railway request path that keeps non-price features frozen at their end-of-day snapshot.
3. **Live quotes** — one lease-elected regular-hours writer with explicit fallbacks.

```mermaid
flowchart TB
  subgraph nightly["Nightly data and ML pipeline — GitHub Actions"]
    PROVIDERS["DoltHub · Finnhub · FMP · CBOE"]
    SYNC["Sync and reconcile data"]
    FILES["CSV and Parquet artifacts"]
    GATE["Integrity and freshness checks"]
    DUCK[(DuckDB)]
    SCORE["LightGBM scoring"]
    BUILD["Build frontend JSON"]
    PUB["Static JSON in apps/frontend/public"]
    SEC["SEC EDGAR"]

    PROVIDERS --> SYNC --> FILES --> GATE --> DUCK
    DUCK --> SCORE --> BUILD --> PUB
    DUCK --> BUILD
    SEC -->|Ticker metadata| BUILD
  end

  R2[(Cloudflare R2)]
  FILES <-->|Artifact sync| R2

  subgraph application["Application serving"]
    VERCEL["Next.js on Vercel"]
    RAILWAY["Railway FastAPI — optional"]
    NEON[(Neon Postgres)]

    PUB -->|Verified immutable release| R2
    R2 -->|Git-pinned frontend release| VERCEL
    VERCEL <-->|Watchlists| NEON
    VERCEL -->|HMAC spot update| RAILWAY
    R2 -->|Parquet and models| RAILWAY
    SCORE -->|Recent forecasts| NEON
  end

  subgraph quotes["Live quote pipeline"]
    OWNER["One regular-hours lease owner"]
    FALLBACKS["Vercel failover · off-hours broad refresh"]
    UPSTASH[(Upstash Redis)]
    BATCH["Vercel batch-price API"]
    INTEREST["quote:interest rankings"]

    OWNER -->|Write quote keys| UPSTASH
    FALLBACKS -->|Only when primary ownership is absent| OWNER
    UPSTASH -->|Read quotes| BATCH
    BATCH -->|Return prices| VERCEL
    BATCH -->|Record demand| INTEREST
    INTEREST -->|Prioritize symbols| OWNER
  end
```

## Static dashboard path

The calendar, screener, and baseline symbol pages are served from generated JSON rather than a FastAPI request on every navigation.

```text
Provider data
→ CSV and Parquet artifacts
→ integrity checks
→ DuckDB views
→ ML scoring
→ immutable frontend release in R2
→ checked deployment pointer in Git
→ Next.js on Vercel
```

Generated assets live under `apps/frontend/public/`, primarily in:

```text
apps/frontend/public/
├── weeks/
├── symbols/
├── screener.json
├── ticker-names.json
└── ticker-exchanges.json
```

Provider outputs are reconciled into `data/earnings_calendar.csv`. The integrity gate must pass before downstream generation proceeds.

The calendar, ticker page, and watchlist match forecasts to the ticker, earnings date, and reporting session. If a company moves a report from before open to after close on the same date, all three views withdraw the old event forecast. The ticker and watchlist can request a spot update once matching research is available. When the calendar has no confirmed session, the views can use the research session. Prior earnings history remains available for a historical estimate.

### Point-in-time earnings forecast freeze

The daily forecast file is not the historical source of truth. Every model score is appended to an immutable event prediction ledger. Event-specific cutoff validation uses the repository-wide NYSE calendar, including holidays and early closes.

BMO/unknown events use the previous session close as their feature boundary and reject any model score created on the earnings calendar day. AMC targets five minutes before the event-day close. Because the current options/OHLCV research path is EOD and date-granular, same-day AMC rows cannot claim that cutoff unless a future timestamped intraday source proves it; the system retains the latest earlier eligible forecast instead.

A separate post-close workflow runs in one ET-aware settlement window after the NYSE close. It refreshes the finalized session, requires both OHLCV and options inputs to contain that session, scores a candidate without mutating the active dated forecast, validates it, then promotes only ledger-eligible rows. This gives next-session BMO events the previous close while remaining fail-closed when providers have not finalized the session.

## Spot-updated ML path

When configured, symbol and watchlist pages can request a spot-updated re-score through a signed proxy:

```text
Vercel
→ HMAC-signed request
→ Railway FastAPI
→ persisted Neon feature_vector
→ latest stock-price substitution
→ prediction response
```

The response is explicitly marked `market_data_mode: "end_of_day"`, `decision_scope: "end_of_day_research"`, and `live_trading_eligible: false`. Requests that declare a live-trading use fail validation. See [Decision scope](DECISION_SCOPE.md) for the input boundary and [HMAC proxy](HMAC_PROXY.md) for signing details.

If Railway is unavailable, the frontend can continue displaying ML fields embedded in nightly static JSON.

The only production inference path is:

```text
POST /api/ml/predict
→ predict_service
→ Neon feature_vector
→ signed native LightGBM champion
```

## Live quote path

The quote path uses Upstash keys in the form `quote:{symbol}`. During the
regular quote window, `quote:regular:lease` elects exactly one active writer.

### Writers

1. **Railway quote worker** — preferred lease owner, using Finnhub WebSocket data for high-priority symbols and REST for the long tail.
2. **Vercel `refresh-prices`** — automatic failover. It must acquire the same lease before writing and never runs as a concurrent regular-hours owner.
3. **Vercel `refresh-broad`** — off-hours cache warmup using Polygon grouped-daily data; it is not a competing regular-hours writer.

The Cloudflare Worker only invokes the Vercel failover route. It does not fetch
or write quotes itself.

Client reads go through `/api/stocks/batch-price`. That route reads cached quotes, applies a short in-memory cache, and records context-weighted demand in the `quote:interest` sorted set. The Railway worker reads those rankings to prioritize active symbols.

The earnings calendar retains a provisional `CLOSE` move across midnight when a cached Finnhub quote belongs to a completed regular session and its `quoteCloseDate` matches the event's resolving session (BMO: report day; AMC: next trading day). This is the last available cached daily move, including trades before the closing bell and the existing quote-settle window, rather than finalized OHLCV. Pre-open warmup quotes are excluded. The per-symbol date never comes from the batch timestamp; replacement quotes clear it when they lack closing-session provenance. Event-matched `REALIZED` data takes precedence when the nightly publication or Polygon backfill arrives. This fallback only reads existing cache entries and makes no provider calls.

Protected cron routes use `CRON_SECRET` and `BROAD_REFRESH_SECRET`.

## Services

| Service | Role | Required? |
|---|---|---|
| Vercel | Next.js app, API routes, and static JSON | Yes for hosted web deployment |
| Cloudflare R2 | Parquet datasets and immutable model and frontend releases | Yes for the hosted data pipeline |
| GitHub Actions | Validation, refresh, publication, and model workflows | Yes for automated refreshes |
| Upstash Redis | Quote cache and interest rankings | Required for live quotes |
| Finnhub | Earnings overlay and regular-hours quote source | Required for the primary quote workflow |
| Clerk | Watchlist and admin authentication | Optional |
| Neon | Watchlists, forecasts, and cron metadata | Optional for public browsing |
| Railway FastAPI | Spot-updated ML re-inference from persisted end-of-day feature vectors | Optional |
| Railway quote worker | Scaled quote ingestion | Optional |
| Polygon | Off-hours broad quote refresh | Optional |
| Alpaca IEX | Intraday bars and selected extended-hours data | Optional |
| Cloudflare Worker | Trigger for the lease-gated Vercel quote fallback | Optional |

Production DNS:

```text
usequantiv.com      → Vercel
api.usequantiv.com  → Railway
```

See [RAILWAY_SETUP.md](RAILWAY_SETUP.md) for deployment instructions.

## Data providers

| Source | Usage |
|---|---|
| DoltHub | Historical earnings-calendar baseline |
| Finnhub | Near-term earnings, profiles, logos, and live quotes |
| Financial Modeling Prep | Earnings, EPS, and revenue enrichment |
| CBOE | Authoritative VIX history |
| SEC EDGAR | Ticker names, exchanges, and company identity metadata |
| Alpaca IEX | Intraday and selected extended-hours prices |
| Polygon | Off-hours broad quote refresh |

## Frontend API routes

| Route | Purpose |
|---|---|
| `/api/stocks/batch-price` | Read cached quotes and record quote demand |
| `/api/stocks/intraday` | Return Alpaca IEX intraday bars |
| `/api/stocks/search` | Search supported stock and ETF metadata |
| `/api/watchlist/*` | Watchlist CRUD and reordering |
| `/api/ml/predict` | Proxy one end-of-day, spot-updated prediction to Railway |
| `/api/ml/batch-predict` | Proxy multiple spot-updated predictions |
| `/api/ml/status` | Return protected ML diagnostics |
| `/api/cron/refresh-prices` | Refresh regular-hours and selected extended-hours quotes |
| `/api/cron/refresh-broad` | Refresh the broad universe outside market hours |

## Automation

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| [CI](../.github/workflows/ci.yml) | Pull requests and pushes to `main`, manual runs | Verify the pinned release, applications and Railway image |
| [Data refresh](../.github/workflows/data-refresh.yml) | Daily at 02:00 Eastern, with a GitHub backup at 02:17 | Refresh inputs, score forecasts and publish the site |
| [Forecast freeze](../.github/workflows/event-forecast-freeze.yml) | Weekdays at 21:30 Eastern | Verify finalized session data and append eligible forecasts to the ledger |
| [Model retrain](../.github/workflows/model-retrain.yml) | Sunday and manual runs | Fit and assess model candidates |
| [Broad quotes](../.github/workflows/refresh-broad.yml) | Off-hours | Warm the quote cache with Polygon prices |
| [Ticker names](../.github/workflows/refresh-ticker-names.yml) | Quarterly | Refresh ticker names and exchanges from SEC data |
| [Provider benchmark](../.github/workflows/earnings-provider-benchmark.yml) | Manual runs | Compare earnings providers or investigate reporting gaps |

The [scheduler](../workers/daily-refresh-scheduler/README.md) dispatches the daily refresh and forecast freeze. A daily claim prevents the backup schedule from repeating provider work. On Saturdays, the daily refresh also updates Finnhub company profiles and logos.

On US market-session days, daily refresh jobs reject starts at or after 09:00
Eastern, including manual runs and profile sweeps queued behind the main refresh.
Admission records that day's 09:35 Eastern deadline. Weekends and exchange
holidays admit starts at any time and set the cutoff to 09:35 Eastern on the next
market session, using the canonical market calendar. A shared shell wrapper refuses steps after the deadline
and terminates the process group of a running step when it arrives, protecting all
provider calls, including reconciliation and frontend generation. Both jobs allow
up to 360 minutes, the GitHub-hosted runner limit, rather than imposing shorter
application timeouts. The independent non-price Finnhub guard still skips optional
enrichment from 09:25 Eastern to reserve capacity for live quotes.
Manual dispatch does not enable market-hours overrides. GitHub schedules are
best-effort; on trading days, a delayed start is permitted only before 09:00, and
a late or interrupted refresh must be retried in the next overnight or closed-market window. The IANA schedule timezone and
absolute UTC execution deadline preserve these boundaries through DST transitions.

The refresh restores the current data release, reconciles inputs, builds DuckDB views and validates new forecasts. It imports eligible forecasts, updates ranking metadata and builds the frontend JSON. The [candidate workflow](../.github/workflows/frontend-publication-candidate.yml) checks the proposed deployment pointer before advancing `main`. The [release workflow](../.github/workflows/frontend-publication.yml) verifies immutable objects before updating the R2 discovery pointer. [Production smoke tests](../.github/workflows/production-smoke.yml) verify the deployed release.

[Model training](INDEPENDENT_MODEL_EVALUATION.md) can finish while current data checks hold activation. Railway verifies the signed bundle and loads every native model before switching versions. The activation receipt binds subsequent imports to that bundle. [Model controls](MODEL_CONTROL_PLANE.md) also govern rollback.

[Evidence receipts](EVIDENCE_RECEIPTS.md) record run-level validation. A failed publication check blocks ML output. The [provider policy](PROVIDER_SIGNAL_POLICY.md) keeps experimental signals out of production until paired walk-forward results satisfy the evidence and cost criteria.

The [reconciliation manifest](RECONCILIATION_CONTROL_PLANE.md) records exceptions from DuckDB views and mapping files. Critical exceptions block scoring. Warnings flag gaps in coverage or instrumentation.

## Data behavior and limitations

- The [display resolver](../tools/frontend_data/display_forecast.py) can fall back from ML to options or historical estimates. Each estimate retains its method and date.
- ML values may come from nightly static JSON or a successful live Railway prediction.
- Live quotes are cached and may be stale or unavailable when providers or refresh workers are not configured.
- Provider datasets can disagree on announcement dates, timing, EPS, and revenue estimates.
- The integrity gate reduces inconsistencies but cannot guarantee provider accuracy.
- `/public/weekly.json` is a legacy fallback; primary week data lives under `/public/weeks/`.
- The `Popular` filter uses weights from `tools/build_popular_weights.py`, with its threshold configured in `apps/frontend/lib/popular.ts`.
