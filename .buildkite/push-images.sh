#!/bin/bash
# Upload the images that build-images.sh made for the current commit.
set -euo pipefail

PREFIX="ghcr.io/memoov2002/incident-copilot"
SHA="$(git rev-parse HEAD)"

for name in payment checkout cart frontend ingest migrate loadgen; do
  echo "--- Pushing $name"
  docker push "$PREFIX-$name:$SHA"
done
