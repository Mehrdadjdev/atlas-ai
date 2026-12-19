#!/usr/bin/env bash
# Install a release archive into an empty directory as the host guide describes, then check the protected site.
# Usage: bash deploy/smoke.sh .atlas/atlas-<commit>.tar.gz
# Starts its own disposable PostgreSQL project and removes it on exit.
# Set POSTGRES_PORT and ATLAS_SMOKE_PORT when the default ports are in use.
#
# ATLAS_SMOKE_UNIT=1 installs under /opt/atlas as a new atlas user and starts deploy/atlas.service.
# That mode needs Linux with systemd and sudo. It refuses to touch an existing installation.
# Use it only on a disposable machine.
#
# ATLAS_SMOKE_MODEL=1 also caches the embedding and reranking models, indexes a synthetic document
# and asks one question. It needs Ollama running on its default port with the configured answer model.
set -euo pipefail

archive="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
unit="${ATLAS_SMOKE_UNIT:-}"
model="${ATLAS_SMOKE_MODEL:-}"
project="atlas-smoke-$$"
work="$(mktemp -d)"
server=""
installed=""

fail() {
  echo "FAIL $1" >&2
  exit 1
}

if [[ -n "$unit" ]]; then
  root=/opt/atlas
  port=8080
  as_admin() { sudo "$@"; }
  as_service() { sudo -u atlas -H "$@"; }
else
  root="$work/atlas"
  port="${ATLAS_SMOKE_PORT:-8080}"
  export POSTGRES_PORT="${POSTGRES_PORT:-5432}"
  as_admin() { "$@"; }
  as_service() { "$@"; }
fi
base="http://127.0.0.1:$port"

cleanup() {
  status=$?
  if [[ -n "$server" ]]; then
    kill "$server" 2>/dev/null || true
    wait "$server" 2>/dev/null || true
  fi
  if [[ $status -ne 0 ]]; then
    echo "--- last site log lines" >&2
    if [[ -n "$installed" ]]; then
      sudo journalctl -u atlas.service -n 40 --no-pager >&2 || true
    elif [[ -f "$work/site.log" ]]; then
      tail -n 40 "$work/site.log" >&2
    fi
  fi
  if [[ -n "$installed" ]]; then
    sudo systemctl disable --now atlas.service >/dev/null 2>&1 || true
    sudo rm -f /etc/systemd/system/atlas.service
    sudo systemctl daemon-reload || true
  fi
  if [[ -f "$root/compose.yaml" ]]; then
    (cd "$root" && as_admin docker compose -p "$project" down --volumes) >/dev/null 2>&1 || true
  fi
  if [[ -n "$installed" ]]; then
    sudo rm -rf /opt/atlas
    sudo userdel --remove atlas >/dev/null 2>&1 || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT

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

running() {
  if [[ -n "$unit" ]]; then
    systemctl is-active --quiet atlas.service
  else
    kill -0 "$server" 2>/dev/null
  fi
}

if tar -tzf "$archive" | grep -E '(^|/)(\.env|\.git|\.venv|\.atlas|node_modules)(/|$)'; then
  fail "the archive contains private or development files"
fi
echo "ok   archive excludes credentials and development files"

uv="$(command -v uv)"
if [[ -n "$unit" ]]; then
  [[ "$(uname -s)" == "Linux" ]] || fail "unit mode needs Linux with systemd"
  if [[ -e /opt/atlas || -e /etc/systemd/system/atlas.service ]] || id atlas >/dev/null 2>&1; then
    fail "unit mode refuses to replace an existing installation or atlas user"
  fi
  installed=1
  sudo useradd --system --create-home --home-dir /home/atlas --shell /usr/sbin/nologin atlas
  sudo mkdir "$root"
  sudo tar -xzf "$archive" -C "$root"
  sudo chown -R atlas:atlas "$root"
else
  mkdir "$root"
  tar -xzf "$archive" -C "$root"
fi
cd "$root"
unset VIRTUAL_ENV

# The guide keeps the database password in a private .env file readable by the service account.
password="$(openssl rand -hex 24)"
mask "$password"
printf 'POSTGRES_PASSWORD=%s\n' "$password" | as_service sh -c 'umask 077 && cat > .env'
as_admin docker compose -p "$project" up -d --wait --wait-timeout 60 postgres

as_service "$uv" sync --locked --extra embeddings --no-dev
as_service .venv/bin/python -c "import sentence_transformers, torch"
echo "ok   embedding runtime imports"
as_service .venv/bin/alembic upgrade head
if [[ -n "$model" ]]; then
  # The site runs with HF_HUB_OFFLINE=1, so the service account needs both models in its cache.
  as_service .venv/bin/python -m app.embeddings
  as_service .venv/bin/python -m app.reranker
fi

keys="$(as_service .venv/bin/python -m app.access --database atlas_ai --output .atlas/access.json)"
reader="$(awk '$1 == "reader" { print $2 }' <<<"$keys")"
editor="$(awk '$1 == "editor" { print $2 }' <<<"$keys")"
mask "$reader"
mask "$editor"

if [[ -n "$unit" ]]; then
  sudo install -m 644 deploy/atlas.service /etc/systemd/system/atlas.service
  sudo systemctl daemon-reload
  sudo systemctl enable --now atlas.service
else
  # Same command as deploy/atlas.service apart from the port.
  ATLAS_MODE=protected ATLAS_ACCESS_FILE="$root/.atlas/access.json" HF_HUB_OFFLINE=1 \
    .venv/bin/python -m uvicorn app.site:create_site --factory \
    --host 127.0.0.1 --port "$port" --no-access-log >"$work/site.log" 2>&1 &
  server=$!
fi

for _ in $(seq 60); do
  if curl -fsS -o /dev/null "$base/api/health" 2>/dev/null; then break; fi
  running || fail "the site exited during startup"
  sleep 1
done
# A different process on the same port must not satisfy the checks.
running || fail "the site is not running"

if [[ -n "$unit" ]]; then
  pid="$(systemctl show -p MainPID --value atlas.service)"
  [[ "$(ps -o user= -p "$pid" | tr -d ' ')" == "atlas" ]] || fail "the unit does not run as the atlas user"
  [[ "$(systemctl is-enabled atlas.service)" == "enabled" ]] || fail "the unit is not enabled for restarts"
  echo "ok   systemd unit is enabled and runs as the atlas user"
fi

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

if [[ -n "$model" ]]; then
  printf '%s\n\n' \
    "The Quartz relay retains delivery logs for 23 days." \
    "The Quartz relay retries a failed transmission 4 times." \
    "The Quartz relay runs in the north zone." >"$work/quartz-relay.txt"
  expect 201 "editor indexes a synthetic document" --max-time 300 \
    -H "Authorization: Bearer $editor" -F "source_id=smoke/quartz-relay.txt" \
    -F "file=@$work/quartz-relay.txt;type=text/plain" "$base/api/ingestion/documents"
  # The site keeps its default 60 second model timeout, so a slow host fails here with status 504.
  start=$SECONDS
  expect 200 "reader asks a question through the support workflow" --max-time 300 \
    -H "Authorization: Bearer $reader" -H "Content-Type: application/json" \
    -d '{"workflow": "support", "question": "How many days does the Quartz relay keep delivery logs?"}' \
    "$base/api/tools/answer"
  echo "ok   answer returned in about $((SECONDS - start)) seconds"
  if ! grep -q '"status":"answered"' "$work/body" || ! grep -q 'smoke/quartz-relay.txt' "$work/body" ||
    ! grep -q 'retains delivery logs for 23 days' "$work/body"; then
    fail "the answer does not cite the indexed passage: $(head -c 400 "$work/body")"
  fi
  echo "ok   answer cites the indexed passage"
fi

echo "Release smoke test passed for $(basename "$archive")"
