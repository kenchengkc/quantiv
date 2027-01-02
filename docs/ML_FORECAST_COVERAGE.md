# Upcoming ML forecast coverage

Upcoming, unreported events prefer an eligible signed ML forecast, then the IV forecast, straddle implied move, and historical median. The fallback's method remains distinct from ML admission. Previously reported forecasts retain their original publication history.

The calendar export covers the next 21 calendar days, including the fourth upcoming week and weekend endpoints. New training uses exact daily lead heads T1 through T25: the latest completed market session can precede today by four calendar days under the verified session calendar. Consumers load the exact horizon set from the signed manifest, so older six-head bundles remain usable for rollback. Missing heads never select a nearby model or interpolate predictions.

Live scoring selects the newest available verified price session from the latest completed session and its immediate trading-session predecessor. The one-session grace counts exchange sessions, including holidays and early closes. Every feature remains anchored to that actual snapshot, and the model lead is earnings date minus snapshot date. The date is preserved in forecast artifacts, signed monitoring, API responses and the public forecast's as-of field. Two-session-old inputs, unfinished-session inputs and events past their prediction deadline remain held. Grace never substitutes a nearby model when the exact lead is outside the signed bundle.

Calendar reconciliation supplements truncated company-news summaries with complete issuer press releases from FinancialContent and PRNewswire. Only matching issuer announcements with a publication date and explicit release-session evidence can establish timing; a conference-call time alone cannot. The sanitized decision report retains source URLs, dates and sessions, never article bodies. Confirmed timing survives subsequent runs only for the same event date.

When a news summary omits a release time, a dated issuer notice in `config/earnings_announcements.json` can supply it for a matching event. Record both publication and observation dates. Use `projected_date` only to correct a specific calendar estimate. For example, BOK Financial scheduled results after the January 15 close and a call on January 19. A later correction or conflicting session takes precedence, even if the next refresh finds no news.

Public and Twelve Data lookups retain their last attempt by provider, ticker and event date. Up to half the Twelve Data budget goes first to unresolved events due within seven days, including today. Remaining slots rotate across the full queue. Both groups prioritize unvisited events, then the oldest attempts. The request limit and delay apply to the combined queue. Lookup progress is saved before downstream forecast and frontend work.

## Daily discovery and coverage

The daily job uses `--discover-releases financialcontent` for unresolved events in the next 35 days. It checks [GlobeNewswire releases on FinancialContent](https://markets.financialcontent.com/stocks/news/provider/gnwcq), a [distribution partner](https://www.globenewswire.com/en/newswire-press-release-content), alongside recent SEC 8-K and 6-K press release exhibits. Syndicated articles require matching issuer, wire, stock, headline, publication date, dateline and canonical URL. They retain the priority of syndicated evidence. The job skips articles already requested by the ticker lookup and honors any earlier denial. A filing date or conference call alone cannot establish a session. The release must identify the issuer and specify the earnings date and session together. Unresolved corrections carry a publication cutoff in the calendar source so an old exhibit cannot restore a superseded schedule.

Up to eight linked listing pages and their articles share a limit of 32 requests, at least one second apart. SEC lookups share 120 requests across the ticker index, submissions, filings and exhibits, at least half a second apart. Up to ten partial announcements and ten imminent gaps go first, then unvisited and least recently checked events. Each source stops on HTTP 403, HTTP 429, a retry instruction or three consecutive failures. The coverage summary shows requests against each limit and why a source stopped, even when it confirmed no sessions. The reconciliation artifact also records elapsed time under `discovery_status`. Recovery jobs do not run these lookups.

Direct GlobeNewswire RSS returned HTTP 403 on GitHub runners. The daily job selects the partner before making requests and never switches channels on failure. Its reconciliation artifact records per-page listing counts in `feed_items`, including duplicates across pages. An empty list means no lookup and a null entry means the page could not be read.

The manual `issuer-feeds` benchmark checks direct RSS access only. It reads the conference call and earnings feeds without requesting articles or calling market data APIs. Run it only when checking direct access. Local reconciliation with `--discover-releases globenewswire` also selects direct RSS.

After a scored refresh passes public contract validation, `python scripts/forecast_coverage.py` writes the job summary and the 30-day `forecast-coverage` artifact. The denominator includes every upcoming event on the corrected public calendar, including those without a screener row. The report checks displayed ML against signed eligibility and the prediction ledger. It distinguishes later scores on the same snapshot because the ledger retains the first score.

A discovery counts when the same run would otherwise leave the session unknown and the new date and session match the public calendar. The report shows how many of these events display ML and lists the remaining gaps by date and reason. Both sources can confirm one event. Use the unique count when measuring the combined effect. Overall coverage also changes as events enter and leave the calendar.

## Verified optionless inputs and outcomes

Corporate-action ingestion v2 includes the options universe, price-backed historical earnings, upcoming earnings, and forecast-ledger events. Exact source snapshots and symbol membership are retained in the immutable data release, with exhaustive split/dividend query receipts. Historical retired symbols stop at their recorded retirement boundaries. Existing v1 receipts retain their original, narrower coverage; upgrading code alone does not expand a receipt's verified symbols.

Promotion outcomes are collected directly from authenticated prediction identities and current canonical earnings timing. They require the exact reaction-session closes, verified corporate-action coverage, and a mature label. An absent options chain or training feature row no longer removes an otherwise verifiable outcome. Rescheduled dates or conflicting timings cannot establish a label for the original prediction.

## Independent admission

Registration declares an evaluation contract inside the signed model registry before admissible predictions are recorded. The contract binds candidate, incumbent, exact heads, supported cohorts, policy hash, and start time. Weekly refits do not replace that frozen challenger. Expanding a six-head challenger to daily coverage starts a new evaluation while preserving the earlier immutable evidence.

Prospective admission requires at least 200 independent future events and 200 matched baseline observations per head and cohort. Historical admission can instead qualify the exact frozen candidate using reserved historical events excluded from that candidate's fitting and selection. The [historical admission protocol](HISTORICAL_ML_ADMISSION.md) distinguishes point estimates from calibrated intervals. Existing incumbent-supported coverage retains its paired incumbent regression checks. For prospective admission, newly supported coverage must beat the matched straddle or historical-median benchmark and satisfy each interval/quantile calibration target within 0.08. Predictions and quantiles must remain finite, nonnegative and ordered. Labels consumed by fitting or selection, predictions recorded before the declared prospective evaluation, snapshots outside the one-session grace, and late predictions cannot count.

The benchmark is only an admission comparison. It is never substituted for the model's public prediction. Insufficient evidence retains the incumbent and leaves unsupported public rows unavailable.

A historically admitted bundle can activate when some current lead/cohort groups pass the existing drift checks while others are held. Each populated group uses the same rolling assessment as signed publication monitoring; current corruption cannot be hidden by healthy historical observations. The signed decision retains the aggregate failure and each group's status and row count. All-held candidates remain blocked. Activation does not authorize every row: the subsequent signed monitor withholds failed groups, and the API and public artifacts serve only its exact eligible snapshot bindings.

## Rollout

1. Deploy the code and run the normal data refresh to create a genuine v2 corporate-action receipt and verified release. Options older than the one-session grace remain held; strict forecasts require verified options and prices from the same actual snapshot date.
2. Run the model retrain workflow against that release. It trains, validates and archives the daily heads, registers the frozen challenger, and records the admission contract before shadow scoring. Its 360-minute limit accommodates the larger training grid.
3. Allow scheduled monitoring to retain prospective predictions. Subsequent retrains collect verified outcomes independently of training tables and evaluate the same frozen challenger.
4. Promotion occurs only after independent admission, current input checks, forecast validation and drift checks pass. The exact promoted bundle is activated before its forecast is imported. No forced promotion or historical fallback is part of this rollout.

Coverage must be measured against the complete calendar ticker/date denominator. Missing timing, current prices, validated heads or sufficient model evidence remains an explicit exclusion, rather than a fabricated forecast. Code tests alone do not establish production model coverage.
