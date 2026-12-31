# Daily refresh scheduler

This Cloudflare Worker is the primary clock for the Quantiv daily refresh. It
dispatches the existing GitHub Actions workflow at 02:00 America/New_York and
checks again at 02:10. The native GitHub `schedule` remains enabled at 02:17 Eastern as a backup,
away from the top-of-hour load window; the workflow's daily-claim job prevents a
delayed native schedule from repeating provider work.

Cloudflare Cron Triggers are UTC-only, so the Worker registers both 06:00/07:00
UTC and admits only the trigger that maps to 02:00 Eastern. The same pattern is
used for the 02:10 watchdog. The spring-forward Sunday substitutes 03:00 local
because 02:00 does not exist on that date.

The same Worker starts the weekday earnings forecast freeze at **21:30 Eastern**.
The 01:30 and 02:30 UTC invocations fall on the next UTC date. The Worker
sends the Eastern date to `event-forecast-freeze.yml` only at the matching hour.
The workflow checks that it is still the requested market session and within
the 21:00–22:00 window before loading data. This replaces the delayed native
freeze schedule. A manual run leaves `scheduled_session` blank. Both paths
require finalized prices and options for the session before scoring.

## GitHub token

Create a fine-grained token scoped only to `kenchengkc/quantiv` with:

- Actions: read and write
- Metadata: read (automatic)

No repository contents permission is required for the scheduler.

Store the token only as a Worker secret. The preferred deployment path is the
manual GitHub Actions workflow `Deploy daily refresh scheduler`. Configure these
repository Actions secrets first:

- `CLOUDFLARE_API_TOKEN` — scoped to the target Cloudflare account. The first deployment must be able to create the Worker; later deployments only need access sufficient to edit that Worker and its secret.
- `CLOUDFLARE_ACCOUNT_ID` — the target Cloudflare account ID.
- `DAILY_REFRESH_SCHEDULER_GITHUB_TOKEN` — the rotated fine-grained GitHub token described above.

The workflow tests the scheduler and installs the Wrangler version pinned in
`package.json`. It passes the required `GITHUB_TOKEN` secret over standard input
with `wrangler deploy --secrets-file /dev/stdin`, so the first deployment can
include the Cron Triggers. It then checks the live secret binding and verifies
that the newly deployed version serves all traffic.

Use the workflow for the first deployment and after rotating the repository
secret. To redeploy locally with Node 24 and the existing Cloudflare secret:

```bash
cd workers/daily-refresh-scheduler
npm ci --ignore-scripts
npm test
npm run deploy
```

Do not place the token in `wrangler.toml`, source code, shell history, issues,
or pull requests. Rotate it if it is ever pasted into a chat or log.

## Behavior

- At 02:00 ET, dispatch `data-refresh.yml` in `normal` mode unless a normal run
  already exists on `main` for that Eastern date. All three recovery modes are
  excluded. On Sundays both triggers opt into the bounded Finnhub sweep.
- At 02:10 ET, check again. An existing queued or failed run blocks another
  dispatch. Both triggers stop at 02:15 ET (03:15 on the spring transition),
  including after the GitHub lookup. Incomplete listings fail the check.
- GitHub's own delayed schedule is still allowed to arrive later. The workflow
  daily-claim step chooses the earliest normal run for the Eastern date and
  skips provider work in every later normal run.
