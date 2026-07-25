#!/usr/bin/env bash
set -euo pipefail
OUT="${1:-offline-bundle}"
mkdir -p "$OUT/wheels" "$OUT/images"
python -m pip download --requirement requirements.txt --dest "$OUT/wheels"
docker pull postgres:17-alpine
docker pull python:3.13-slim
docker save postgres:17-alpine python:3.13-slim -o "$OUT/images/base-images.tar"
cp requirements.txt "$OUT/"
find "$OUT" -type f -print0 | sort -z | xargs -0 sha256sum > "$OUT/SHA256SUMS"
echo "Bundle preparato in $OUT"
