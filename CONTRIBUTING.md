# Contributing to Quantiv

The [benchmark replay](README.md#how-much-does-the-baseline-matter) runs without credentials or third-party packages. For development, run the commands below from the repository root. Use development credentials only. Keep secrets and production connection strings out of Git.

## Run the site locally

Use Node.js 24 and Python 3.11. The frontend restores the [release pinned in Git](apps/frontend/frontend-release.json). Set up an [rclone remote](docs/R2_SETUP.md) named `r2` with read access to that release. For downloaded objects or local fixtures, use the [offline instructions](docs/runbooks/ARTIFACT_MATERIALIZATION.md) in place of the rclone setting below.

Create `config/.env.local` from [.env.example](.env.example) if it does not exist. Set `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` from a Clerk development instance. Set `DATABASE_URL` to a Postgres connection string to persist watchlists.

```bash
npm ci
export RCLONE_BIN=rclone
npm run dev
```

Open [localhost:3000](http://localhost:3000).

### Frontend checks

```bash
npm run lint
npm run type-check
npm run test --workspace=apps/frontend -- --run
```

To check a production build, provide the development instance keys in the shell and run `npm run build`. The Next.js configuration reads `config/.env.production` on production builds.

Run the browser and performance tests for routing, rendering, authentication or data presentation changes. Copy the [test template](apps/frontend/.env.test.local.example) to `apps/frontend/.env.test.local`. Use development keys and set `E2E_CLERK_USER_EMAIL` to a dedicated `+clerk_test` user in the same instance. Without the email, local tests skip signed-in watchlists and admin publication history. [CI on main](.github/workflows/ci.yml) requires it.

```bash
npm exec --workspace=apps/frontend -- playwright install chromium
npm run test:e2e --workspace=apps/frontend
npm run build
npm run test:performance --workspace=apps/frontend
```

## Data and forecasts

For the [daily refresh](.github/workflows/data-refresh.yml) and [model training](apps/ml/model_trainer.py), install the pipeline dependencies in a Python 3.11 environment.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m pip install --no-deps -e apps/ml
```

In PowerShell, use `py -3.11 -m venv .venv` and `.\.venv\Scripts\Activate.ps1`, then run the same two install commands. With [input files](data/README.md) in `data/`, run `npm run data:views` followed by `npm run data:frontend` to rebuild the site’s JSON.

### Python checks

Use the root lockfile for pipeline tests. For backend and shared ML tests, use a separate environment with `apps/backend/requirements.txt` in the first install command. Keep the editable ML install in both. Add the test dependencies listed in [CI](.github/workflows/ci.yml) for the suite you run. The full pipeline suite also reads the [verified frontend release](docs/runbooks/ARTIFACT_MATERIALIZATION.md#local-development). Restore it with `RCLONE_BIN=rclone bash scripts/materialize_frontend_release.sh` when using the configured remote.

```bash
# Pipeline
ruff check scripts tools
PYTHONPATH=apps/ml:scripts:tools python -m pytest scripts tools -q

# Backend and shared ML
ruff check apps/backend apps/ml/ml apps/ml/tests
python -m pytest apps/backend/tests apps/ml/tests -q
```

## Review checklist

Explain the problem, the behavior that must hold, the checks you ran and any operational or security impact. Include recovery steps and a removal plan for temporary migration paths. Update affected runbooks, setup instructions and environment examples.

- **Dependencies.** Explain new runtime costs. Regenerate Python locks with [compile_requirements.sh](scripts/compile_requirements.sh) and commit Node lockfile changes with their manifests.
- **Data.** Keep fixtures small and deterministic. Follow the [repository state policy](docs/REPOSITORY_STATE_POLICY.md). Upload immutable objects before advancing pointers. Verify identity, digest, size and schema before use. Preserve retained artifacts and reject unverified fallbacks.
- **Research.** Check feature and label availability at the decision time. Preserve temporal splits, purging and embargoes. Disclose holdout reuse and correct for multiple testing across the declared hypothesis family. Save machine-readable evidence for promotion decisions.
- **Serving.** Preserve signed bundle verification, validation and activation receipts, model decisions and exact-bundle forecast checks. Test rollback and failure paths for identity, activation, scoring and publication changes.
- **Security.** Use least privilege, validate external identifiers before building paths or queries and keep secrets out of logs. Review changes to authentication, admin access, signing, deployment and database boundaries against the [security guidance](SECURITY.md).
