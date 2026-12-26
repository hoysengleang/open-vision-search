#!/usr/bin/env bash
# Start a built image the way a new user would, with no storage settings, and
# check that it serves and can save data.
#
#   scripts/test_image.sh openvisionsearch:ci
set -euo pipefail

image="${1:?usage: scripts/test_image.sh IMAGE}"

# Skipping the warmup keeps the model download (about 600 MB) out of the test.
container=$(docker run -d -p 127.0.0.1::8000 -e WARMUP_MODEL_ON_STARTUP=false "$image")
trap 'docker rm -f -v "$container" >/dev/null' EXIT

fail() {
  echo "FAILED: $1" >&2
  docker logs --tail 40 "$container" >&2
  exit 1
}

running() { [ "$(docker inspect -f '{{.State.Running}}' "$container")" = "true" ]; }

ready=false
for _ in $(seq 60); do
  running || fail "the container stopped during startup"
  address=$(docker port "$container" 8000 | head -n 1)
  if curl -fs -m 5 "http://$address/ready" >/dev/null; then
    ready=true
    break
  fi
  sleep 1
done
[ "$ready" = true ] || fail "/ready did not answer within 60 tries"

docker exec "$container" test -s /data/state/app.db ||
  fail "the database is not in /data/state"

docker exec -e TENANT_API_KEY="image-test-$(date +%s)-$RANDOM$RANDOM$RANDOM" "$container" \
  openvisionsearch create-tenant "Image test" ||
  fail "create-tenant could not save a tenant"

echo "OK: $image starts and saves data"
