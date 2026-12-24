#!/bin/bash
# Build every service image and tag it with the current commit.
set -euo pipefail

PREFIX="ghcr.io/memoov2002/incident-copilot"
REPO_URL="https://github.com/MemoOV2002/Incident-Copilot"
SHA="$(git rev-parse HEAD)"

build() {
  local name="$1"
  local folder="$2"

  echo "--- Building $name"
  docker build \
    --label "org.opencontainers.image.source=$REPO_URL" \
    --label "org.opencontainers.image.revision=$SHA" \
    --tag "$PREFIX-$name:$SHA" \
    "$folder"
}

build payment apps/payment
build checkout apps/checkout
build cart apps/cart
build frontend apps/frontend
build ingest ingest
build migrate db
build loadgen apps/loadgen
