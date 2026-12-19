#!/usr/bin/env bash
# Install a release archive into an empty directory as the host guide describes, then check the protected site.
# Usage: bash deploy/smoke.sh .atlas/atlas-<commit>.tar.gz
# Starts its own disposable PostgreSQL project and removes it on exit.
# Set POSTGRES_PORT and ATLAS_SMOKE_PORT when the default ports are in use.
set -euo pipefail

archive="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
port="${ATLAS_SMOKE_PORT:-8080}"
base="http://127.0.0.1:$port"
project="atlas-smoke-$$"
work="$(mktemp -d)"
root="$work/atlas"
server=""

cleanup() {
  status=$?
  if [[ -n "$server" ]]; then
    kill "$server" 2>/dev/null || true
    wait "$server" 2>/dev/null || true
  fi
  if [[ $status -ne 0 && -f "$work/site.log" ]]; then
    echo "--- last site log lines" >&2
    tail -n 40 "$work/site.log" >&2
  fi
  if [[ -f "$root/compose.yaml" ]]; then
    (cd "$root" && docker compose -p "$project" down --volumes) >/dev/null 2>&1 || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT

fail() {
  echo "FAIL $1" >&2
  exit 1
}

# Keep generated credentials out of public CI logs.
mask() {
  if [[ "${GITHUB_ACTIONS:-}" == "true" ]]; then echo "::add-mask::$1"; fi
}

# expect STATUS NAME CURL_ARGS... saves the response body in $work/body.
expect() {
  local want="$1" name="$2" got
  shift 2
  got="$(curl -s -o "$work/body" -w '%{http_code}' "$@")" || true
  [[ "$got" == "$want" ]] || fail "$name: expected $want, got $got"
  echo "ok   $name"
}

if tar -tzf "$archive" | grep -E '(^|/)(\.env|\.git|\.venv|\.atlas|node_modules)(/|$)'; then
  fail "the archive contains private or development files"
fi
echo "ok   archive excludes credentials and development files"

mkdir "$root"
tar -xzf "$archive" -C "$root"
cd "$root"
unset VIRTUAL_ENV

export POSTGRES_PORT="${POSTGRES_PORT:-5432}"
POSTGRES_PASSWORD="$(openssl rand -hex 24)"
mask "$POSTGRES_PASSWORD"
export POSTGRES_PASSWORD
docker compose -p "$project" up -d --wait --wait-timeout 60 postgres

uv sync --locked --extra embeddings --no-dev
.venv/bin/python -c "import sentence_transformers, torch"
echo "ok   embedding runtime imports"
.venv/bin/alembic upgrade head

keys="$(.venv/bin/python -m app.access --database atlas_ai --output .atlas/access.json)"
reader="$(awk '$1 == "reader" { print $2 }' <<<"$keys")"
editor="$(awk '$1 == "editor" { print $2 }' <<<"$keys")"
mask "$reader"
mask "$editor"

# Same command as deploy/atlas.service apart from the port.
ATLAS_MODE=protected ATLAS_ACCESS_FILE="$root/.atlas/access.json" HF_HUB_OFFLINE=1 \
  .venv/bin/python -m uvicorn app.site:create_site --factory \
  --host 127.0.0.1 --port "$port" --no-access-log >"$work/site.log" 2>&1 &
server=$!

for _ in $(seq 60); do
  if curl -fsS -o /dev/null "$base/api/health" 2>/dev/null; then break; fi
  kill -0 "$server" 2>/dev/null || fail "the site exited during startup"
  sleep 1
done
# A different process on the same port must not satisfy the checks.
kill -0 "$server" 2>/dev/null || fail "the site is not running"

expect 200 "health without a key" "$base/api/health"
expect 200 "built index" -D "$work/headers" "$base/"
grep -q 'id="root"' "$work/body" || fail "the index is not the React build"
grep -qi '^content-security-policy:' "$work/headers" || fail "the index has no content security policy"
script="$(grep -o '/assets/[^"]*\.js' frontend/dist/index.html | head -n 1)"
expect 200 "bundled script" "$base$script"
report="$(find frontend/dist/evaluation -maxdepth 1 -name '*.json' | sort | head -n 1)"
expect 200 "public benchmark report" "$base/evaluation/$(basename "$report")"

expect 401 "session without a key" "$base/api/session"
expect 401 "documents without a key" "$base/api/ingestion/documents/catalog"
expect 401 "unknown key" -H "Authorization: Bearer $(openssl rand -hex 24)" "$base/api/session"

expect 200 "reader session" -H "Authorization: Bearer $reader" "$base/api/session"
grep -q '"role":"reader"' "$work/body" || fail "the reader key did not map to the reader role"
expect 200 "editor session" -H "Authorization: Bearer $editor" "$base/api/session"
grep -q '"role":"editor"' "$work/body" || fail "the editor key did not map to the editor role"

# These read the migrated workspace database and load no model.
expect 200 "reader lists documents" -H "Authorization: Bearer $reader" "$base/api/ingestion/documents/catalog"
expect 200 "reader lists history" -H "Authorization: Bearer $reader" "$base/api/answer/history"
expect 403 "reader cannot upload" -X POST -H "Authorization: Bearer $reader" "$base/api/ingestion/documents"

echo "Release smoke test passed for $(basename "$archive")"
