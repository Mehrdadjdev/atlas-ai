#!/usr/bin/env bash
# Build from a clean checkout. Only tracked runtime files and the new UI build go into the archive.
set -euo pipefail
cd "$(dirname "$0")/.."
git diff --exit-code HEAD -- app src migrations frontend pyproject.toml uv.lock deploy README.md compose.yaml
npm --prefix frontend run build
mkdir -p .atlas
archive=".atlas/atlas-$(git rev-parse --short HEAD).tar"
git archive --format=tar -o "$archive" HEAD app src migrations pyproject.toml uv.lock .python-version README.md LICENSE compose.yaml deploy docs
tar -rf "$archive" frontend/dist
gzip -f "$archive"
shasum -a 256 "$archive.gz"
