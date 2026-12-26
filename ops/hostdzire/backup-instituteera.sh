#!/usr/bin/env bash
set -euo pipefail

# Retention: delete encrypted backups older than N days, and delete their
# sidecars (<file>.sha256, <file>.cipher.sha256) only together with that backup.
# Sidecar age is ignored (a sidecar can be newer, e.g. written by a later
# verify), and a sidecar whose backup is still kept is never removed.
prune_expired_backups() {
  local dir=$1 pattern=$2 days=$3 enc
  while IFS= read -r -d '' enc; do
    rm -f -- "$enc" "$enc.sha256" "$enc.cipher.sha256"
    echo "pruned $(basename "$enc")"
  done < <(find "$dir" -maxdepth 1 -type f -name "$pattern" -mtime +"$days" -print0)
}

# Sourced (e.g. by tests): define functions only.
if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
  return 0
fi
TS=$(date -u +%Y%m%dT%H%M%SZ)
ROOT=/var/lib/instituteera/backups
NEON_DIR=$ROOT/neon
FILES_DIR=$ROOT/files
KEY=$ROOT/keys/backup.key
ENV_FILE=/opt/instituteera/compose/.env
LOG=$ROOT/backup.log
RETENTION_DAYS=14
mkdir -p "$NEON_DIR" "$FILES_DIR" "$(dirname "$KEY")"
chmod 700 "$ROOT" "$NEON_DIR" "$FILES_DIR" "$(dirname "$KEY")" || true
exec >>"$LOG" 2>&1
echo "==== backup start $TS ===="

if [ ! -f "$KEY" ]; then
  openssl rand -base64 32 > "$KEY"
  chmod 600 "$KEY"
fi

if [ ! -f "$ENV_FILE" ]; then
  echo "ERROR: env file missing"
  exit 1
fi

# Extract NEON URL without printing it
NEON_DATABASE_URL=$(python3 - <<'PY'
from pathlib import Path
for line in Path("/opt/instituteera/compose/.env").read_text(encoding="utf-8", errors="replace").splitlines():
    s=line.strip()
    if not s or s.startswith("#") or "=" not in s:
        continue
    k,v=s.split("=",1)
    if k.strip()=="NEON_DATABASE_URL":
        print(v.strip().strip('"').strip("'"))
        break
PY
)
if [ -z "$NEON_DATABASE_URL" ]; then
  echo "ERROR: NEON_DATABASE_URL missing"
  exit 1
fi

DUMP_URL=$(NEON_DATABASE_URL="$NEON_DATABASE_URL" python3 - <<'PY'
import os,re
u=os.environ["NEON_DATABASE_URL"].strip()
u=re.sub(r"^postgresql\+psycopg://","postgresql://",u)
print(u)
PY
)

DUMP_PLAIN=$NEON_DIR/neon_${TS}.dump
DUMP_ENC=$DUMP_PLAIN.enc
echo "dumping neon custom-format..."
# The application's network reaches Neon today and the PostgreSQL container after the cutover.
# -e DUMP_URL without a value keeps the address out of the process list.
NETWORK=()
if docker network inspect instituteera_net >/dev/null 2>&1; then NETWORK=(--network instituteera_net); fi
export DUMP_URL
docker run --rm "${NETWORK[@]}" \
  -e DUMP_URL \
  postgres:18 \
  bash -lc 'pg_dump --dbname="$DUMP_URL" --format=custom --no-owner --no-acl -f /tmp/neon.dump && cat /tmp/neon.dump' > "$DUMP_PLAIN"

openssl enc -aes-256-cbc -pbkdf2 -salt -in "$DUMP_PLAIN" -out "$DUMP_ENC" -pass file:"$KEY"
# Hash the plaintext dump; after encrypt we rename to *.dump.enc.sha256.
# Integrity check = decrypt ciphertext, then compare to this plaintext hash.
sha256sum "$DUMP_PLAIN" | tee "$DUMP_PLAIN.sha256"
TMP=$(mktemp)
openssl enc -d -aes-256-cbc -pbkdf2 -in "$DUMP_ENC" -out "$TMP" -pass file:"$KEY"
cmp <(awk '{print $1}' "$DUMP_PLAIN.sha256") <(sha256sum "$TMP" | awk '{print $1}')
rm -f "$TMP" "$DUMP_PLAIN"
mv "$DUMP_PLAIN.sha256" "$DUMP_ENC.sha256"
sha256sum "$DUMP_ENC" | awk '{print $1}' > "${DUMP_ENC}.cipher.sha256"
echo "neon dump encrypted OK"

FILES_TAR=$FILES_DIR/files_${TS}.tar.gz
FILES=(documents data)
if [ -d /var/lib/instituteera/school-logos ]; then FILES+=(school-logos); fi
tar -C /var/lib/instituteera -czf "$FILES_TAR" "${FILES[@]}"
FILES_ENC=$FILES_TAR.enc
openssl enc -aes-256-cbc -pbkdf2 -salt -in "$FILES_TAR" -out "$FILES_ENC" -pass file:"$KEY"
sha256sum "$FILES_TAR" | tee "$FILES_TAR.sha256"
rm -f "$FILES_TAR"
mv "$FILES_TAR.sha256" "$FILES_ENC.sha256"
echo "files backup encrypted OK"

prune_expired_backups "$NEON_DIR" 'neon_*.dump.enc' "$RETENTION_DAYS" || echo "WARN: neon prune failed"
prune_expired_backups "$FILES_DIR" 'files_*.tar.gz.enc' "$RETENTION_DAYS" || echo "WARN: files prune failed"

# After the cutover: a physical copy, which together with the archived WAL allows recovery to a
# point in time rather than to last night. Skipped while Neon is the database.
if docker inspect school-erp-postgres >/dev/null 2>&1; then
  BASE_DIR=$ROOT/base
  mkdir -p "$BASE_DIR"
  chmod 700 "$BASE_DIR"
  docker exec school-erp-postgres pg_basebackup -U school_erp_owner -D - -Ft -X fetch \
    | gzip | openssl enc -aes-256-cbc -pbkdf2 -salt -out "$BASE_DIR/base_${TS}.tar.gz.enc" -pass file:"$KEY"
  prune_expired_backups "$BASE_DIR" 'base_*.tar.gz.enc' "$RETENTION_DAYS" || echo "WARN: base prune failed"
  find /var/lib/instituteera/wal-archive -maxdepth 1 -type f -mtime +"$RETENTION_DAYS" -delete || echo "WARN: wal prune failed"
  echo "base backup encrypted OK"
fi

# The key is never copied with the backups: keep it separately, or a stolen copy is readable
# and a lost server makes the offsite copy useless.
OFFSITE=disabled
if [ -f /opt/instituteera/compose/backup-offsite.env ]; then
  # shellcheck disable=SC1091
  source /opt/instituteera/compose/backup-offsite.env
  if [ "${OFFSITE_ENABLED:-0}" = "1" ] && [ -n "${OFFSITE_RSYNC_TARGET:-}" ]; then
    OFFSITE=ok
    for dir in "$NEON_DIR" "$FILES_DIR" "$ROOT/base"; do
      [ -d "$dir" ] || continue
      rsync -az "$dir" "$OFFSITE_RSYNC_TARGET/" || OFFSITE=failed
    done
  fi
fi
echo "$OFFSITE" > "$ROOT/offsite.status"
echo "offsite $OFFSITE"

echo "==== backup end $TS ===="
[ "$OFFSITE" != failed ]
