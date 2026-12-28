# Cloudflare R2 setup

The frontend reads an immutable release from R2. The [daily refresh](../.github/workflows/data-refresh.yml) also writes data, model and publication artifacts. Use separate credentials for readers and publishers.

## Local development

For the site, use a bucket-scoped reader on the existing release bucket. Install rclone and run `rclone config` to create a remote named `r2`. Select S3 storage with Cloudflare, region `auto` and endpoint `https://<account-id>.r2.cloudflarestorage.com`. Enter the access key ID and secret access key locally.

```bash
export RCLONE_BIN=rclone
export R2_BUCKET=quantiv-data
bash scripts/materialize_frontend_release.sh
```

Use your bucket name if it differs. The script verifies both objects against the [deployment pointer](../apps/frontend/frontend-release.json). See [local development](runbooks/ARTIFACT_MATERIALIZATION.md#local-development) for offline options.

For pipeline work, [r2_pull.sh](../scripts/r2_pull.sh) restores the [data workspace](../data/README.md). It synchronizes local files with the published release, so preserve any local experiments separately.

## Operators

Create a private bucket for a new installation. Configure the following secrets separately for each service. Vercel needs read access. The [refresh workflow](../.github/workflows/data-refresh.yml) needs bucket-scoped read and write access plus the provider and database credentials for its enabled steps.

| Setting | Value |
| --- | --- |
| `R2_ACCOUNT_ID` | Cloudflare account ID |
| `R2_ACCESS_KEY_ID` | Service access key ID |
| `R2_SECRET_ACCESS_KEY` | Matching secret key |
| `R2_BUCKET` | Bucket name, default `quantiv-data` |

The [bootstrap script](../scripts/maintenance/r2_bootstrap.sh) copies local Parquet files, models, the calendar and bias curves into an empty bucket. It does not produce the verified runtime state or frontend release required by current deployments. See [artifact materialization](runbooks/ARTIFACT_MATERIALIZATION.md) and [publication recovery](runbooks/FRONTEND_R2_RECOVERY.md) for the required manifests and pointers.

The [scheduler](../workers/daily-refresh-scheduler/README.md) starts the daily refresh. Check [workflow runs](https://github.com/kenchengkc/quantiv/actions/workflows/data-refresh.yml) for failed steps. For recovery, identify the affected release before retrying a [data refresh](runbooks/DATA_PIPELINE_RECOVERY.md) or [frontend deployment](runbooks/FRONTEND_R2_RECOVERY.md).
