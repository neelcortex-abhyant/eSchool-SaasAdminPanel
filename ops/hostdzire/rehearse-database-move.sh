#!/usr/bin/env bash
# Rehearses the move from Neon to PostgreSQL on this server. Run as root on HostDzire.
#   rehearse-database-move.sh
# Reads Neon, restores into a temporary container, compares every table, removes the container.
# Changes neither Neon nor the running application. Pupil data stays on this server.
set -euo pipefail
umask 077

COMPOSE_DIR=/opt/instituteera/compose
TOOLS=/opt/instituteera/release-tools
RUN=school-erp-rehearsal-$$
WORK=$(mktemp -d)
cleanup() {
  docker rm -f "$RUN" >/dev/null 2>&1 || true
  docker network rm "$RUN" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

NEON=$(sed -n 's/^NEON_DATABASE_URL=//p' "$COMPOSE_DIR/.env" | head -n 1 | sed -E "s/^[\"']//; s/[\"']\$//; s/^postgresql\+psycopg:/postgresql:/")
[[ -n $NEON ]] || { echo "NEON_DATABASE_URL not found"; exit 1; }
[[ $NEON == *.neon.tech* ]] || { echo "The application no longer uses Neon; nothing to rehearse"; exit 1; }
# pg_dump needs one steady session, so use the direct address rather than the pooler.
SOURCE_DATABASE_URL=${NEON/-pooler./.}
export SOURCE_DATABASE_URL
TARGET_DATABASE_URL=postgresql://postgres@$RUN/restored
export TARGET_DATABASE_URL

started=$(date +%s)
docker network create "$RUN" >/dev/null
docker run --rm -e SOURCE_DATABASE_URL postgres:18 \
  sh -c 'pg_dump --dbname="$SOURCE_DATABASE_URL" --format=custom --no-owner --no-acl' >"$WORK/neon.dump"
dumped=$(date +%s)

docker run -d --name "$RUN" --network "$RUN" --memory 512m --tmpfs /var/lib/postgresql:size=400m \
  -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18 >/dev/null
for _ in $(seq 1 60); do
  docker exec "$RUN" pg_isready -q -h 127.0.0.1 -U postgres && break
  sleep 1
done
docker exec "$RUN" createdb -h 127.0.0.1 -U postgres restored
docker exec -i "$RUN" pg_restore -h 127.0.0.1 -U postgres -d restored --no-owner --no-acl --exit-on-error <"$WORK/neon.dump"
restored=$(date +%s)

# The application image already contains the PostgreSQL driver.
image=$(docker inspect -f '{{.Image}}' instituteera-api)
result=0
docker run --rm --network "$RUN" -e SOURCE_DATABASE_URL -e TARGET_DATABASE_URL \
  -v "$TOOLS/compare_databases.py:/compare.py:ro" "$image" python /compare.py || result=$?
compared=$(date +%s)

echo "seconds: dump=$((dumped - started)) restore=$((restored - dumped)) compare=$((compared - restored))"
if [[ $result -ne 0 ]]; then
  echo "Neon is still in use, so rows written during the rehearsal show up as differences."
  echo "Repeat at a quiet time. At the real cutover writes are stopped and any difference cancels it."
fi
exit "$result"
