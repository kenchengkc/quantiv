# Artifact materialization

Production builds must materialize mutable data and model artifacts from their canonical release store instead of assuming generated files are present in the Git checkout.

## Required properties

1. Resolve an immutable release identity before download.
2. Download into a temporary staging directory.
3. Verify expected files, sizes, and cryptographic digests when provided by the release manifest.
4. Atomically promote the staged release into the path consumed by the build or service.
5. Never advance a mutable pointer before immutable members are durable.
6. Fail closed when a required production artifact cannot be verified.

## Cross-run runtime state

Nightly refresh state that is needed across ephemeral runners is owned by the R2 `runtime-state/` namespace rather than Git. `scripts/runtime_state.py` inventories the supported restart/cursor/cache files, builds a content-addressed archive and manifest, verifies every member by size and SHA-256, and materializes the release atomically under `data/`.

Publication is pointer-last: immutable `runtime-state/releases/<release-id>.tar.gz` and `runtime-state/manifests/<release-id>.json` objects are uploaded and read back first; only after verification succeeds may `runtime-state/current.json` advance. The nightly data refresh requires this pointer at startup and publishes the next state release after all state-producing steps complete. Workflows that do not consume this cross-run state may leave the materialization optional.

## Local development

Both `npm run dev` and `npm run build` first restore the release pinned in `apps/frontend/frontend-release.json`. Set materializer variables in the shell before starting npm. Next.js loads `config/.env.local` later.

- With a local rclone remote named `r2` and read access to the bucket, run `RCLONE_BIN=rclone npm run dev`. The default bucket is `quantiv-data`. Set `R2_BUCKET` for a different bucket.
- To save a verified pair for offline work, run `RCLONE_BIN=rclone FRONTEND_RELEASE_SAVE_OBJECTS_DIR="$PWD/.tmp/release" bash scripts/materialize_frontend_release.sh`. Then use `FRONTEND_RELEASE_OBJECTS_DIR="$PWD/.tmp/release" npm run dev`. Every restore checks the pair against the checkout's pin and verifies the archive members.
- To exercise an unverified local fixture, populate `apps/frontend/public/weekly.json` and `apps/frontend/public/symbols/`, then run `FRONTEND_RELEASE_ALLOW_LOCAL_FALLBACK=1 npm run dev` without R2 access. The build logs that it used the fixture and removes any previous release manifest.

## CI checkout data

CI on `main` downloads both immutable objects from R2 and verifies them on every run. It saves only those two public release objects in a GitHub Actions cache keyed by the SHA-256 of the Git deployment pointer. Publication seeds the same default-branch cache for a candidate pin before its pull request runs. Frontend, browser and data-contract jobs retrieve the exact cache entry and verify the release again. These jobs and pull requests receive no R2 credentials.

A cache miss stops the affected check. For a pull request on the current pin, run the **CI** workflow on `main` to repopulate its cache, then rerun the failed check. For a fork based on an older pin, update the branch to the current pin. For a proposed publication pin, rerun its trusted producer to verify and cache the exact candidate. For a cache entry with damaged bytes, delete that exact cache entry before reseeding.

## Frontend deployment verification

After full archive verification and materialization, the build publishes the exact
verified manifest at `/frontend-release-manifest.json`. This build-generated file
is excluded from Git and future release inventories (to avoid recursive identities).
Vercel builds require `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` for a bucket-scoped reader. The production environment and `FRONTEND_RELEASE_REQUIRED=1` both force a fresh R2 read. A missing pin, missing object, unavailable reader or failed verification stops the build and clears any previous attestation. Production ignores local object caches and fixture opt-ins. The npm hooks preserve every pinned file. For older releases that omit `research-history.json`, the build adds the display preview derived from verified symbol files. The manifest attests only its listed members.

Production smoke compares the served manifest's byte length and SHA-256 with
`apps/frontend/frontend-release.json` from the triggering checkout. It then checks
the bytes of weekly, screener, control-plane, and model-validation data plus one
week and one symbol against that verified inventory. This is a bounded deployed
sample, not verification of every CDN object or the application code revision.
The build-time verifier checks the full archive. No mutable `latest` pointer is
used as the expected deployment identity.

Missing manifests, mixed-release sample bytes, or an older deployed release fail
the smoke check. Allow up to ten minutes for deployment propagation (40 attempts
at 15-second intervals by default), then inspect the deployment rather than
changing the expected pointer to whatever happens to be live. New main pushes
cancel superseded smoke runs. A deliberate production rollback requires verifying
against its explicitly selected Git-pinned release, not bypassing identity checks.
The smoke workflow also follows successful `Frontend publication release` runs:
their bot commits do not trigger another push workflow. That path checks out main
after producer completion, rather than the producer's pre-publication head SHA.

Run offline verifier regressions with
`node --test scripts/tests/verify_frontend_publication.test.mjs` and materializer
tests with `pytest scripts/tests/test_frontend_release.py scripts/tests/test_frontend_materialization.py`.
