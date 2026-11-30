#!/usr/bin/env bash
# Publish the generated frontend corpus as an immutable, content-addressed R2 release.
# Producers use --candidate-only to upload and read back both immutable objects
# before submitting a pin for review. Promotion of discovery follows its merge.

set -euo pipefail

if [[ $# -gt 1 || ($# -eq 1 && "$1" != "--candidate-only") ]]; then
  echo "usage: $0 [--candidate-only]" >&2
  exit 2
fi

PUBLIC_DIR="${PUBLIC_DIR:-apps/frontend/public}"
STAGE_DIR="${FRONTEND_RELEASE_DIR:-data/frontend_publication}"
DEPLOYMENT_POINTER="${FRONTEND_DEPLOYMENT_POINTER:-apps/frontend/frontend-release.json}"
REMOTE="${R2_REMOTE:-r2:${R2_BUCKET:-quantiv-data}}"
PYTHON_BIN="${PYTHON_BIN:-python}"
SOURCE_REVISION="${FRONTEND_SOURCE_REVISION:-}"

if [ -z "$SOURCE_REVISION" ]; then
  SOURCE_REVISION="$(git rev-parse HEAD 2>/dev/null || true)"
fi
if [ -z "$SOURCE_REVISION" ]; then
  SOURCE_REVISION="local"
fi

mkdir -p "$STAGE_DIR"
OUTCOME=failed
record_attempt() {
  jq -n --arg source_revision "$SOURCE_REVISION" --arg outcome "$OUTCOME" \
    '{source_revision: $source_revision, outcome: $outcome}' > "$STAGE_DIR/attempt.json"
}
trap record_attempt EXIT

# Do not seal an internally inconsistent frontend corpus. In particular, a
# matching earnings event must not publish one headline forecast in weeks/*.json
# and a different one in symbols/<ticker>.json.
"$PYTHON_BIN" tools/align_forecast_context.py --public-dir "$PUBLIC_DIR"
"$PYTHON_BIN" tools/validate_public_contracts.py

"$PYTHON_BIN" scripts/frontend_release.py build \
  --public-dir "$PUBLIC_DIR" \
  --output-dir "$STAGE_DIR" \
  --source-revision "$SOURCE_REVISION"

RESULT=$("$PYTHON_BIN" scripts/frontend_release.py publish \
  --output-dir "$STAGE_DIR" \
  --deployment-pointer "$DEPLOYMENT_POINTER" \
  --remote "$REMOTE/frontend" "$@")
OUTCOME="$RESULT"
echo "Frontend publication $OUTCOME (source $SOURCE_REVISION)"
