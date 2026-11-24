#!/usr/bin/env bash
set -euo pipefail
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
# Use docker network to reach Neon; pass URL via env to avoid shell history leakage in process list as much as practical
docker run --rm \
  -e DUMP_URL="$DUMP_URL" \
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
tar -C /var/lib/instituteera -czf "$FILES_TAR" documents data
FILES_ENC=$FILES_TAR.enc
openssl enc -aes-256-cbc -pbkdf2 -salt -in "$FILES_TAR" -out "$FILES_ENC" -pass file:"$KEY"
sha256sum "$FILES_TAR" | tee "$FILES_TAR.sha256"
rm -f "$FILES_TAR"
mv "$FILES_TAR.sha256" "$FILES_ENC.sha256"
echo "files backup encrypted OK"

find "$NEON_DIR" -type f -name 'neon_*.dump.enc' -mtime +"$RETENTION_DAYS" -delete || true
find "$NEON_DIR" -type f -name 'neon_*.dump.enc.sha256' -mtime +"$RETENTION_DAYS" -delete || true
find "$FILES_DIR" -type f -name 'files_*.tar.gz.enc' -mtime +"$RETENTION_DAYS" -delete || true
find "$FILES_DIR" -type f -name 'files_*.tar.gz.enc.sha256' -mtime +"$RETENTION_DAYS" -delete || true

if [ -f /opt/instituteera/compose/backup-offsite.env ]; then
  # shellcheck disable=SC1091
  source /opt/instituteera/compose/backup-offsite.env
  if [ "${OFFSITE_ENABLED:-0}" = "1" ] && [ -n "${OFFSITE_RSYNC_TARGET:-}" ]; then
    rsync -az "$NEON_DIR"/ "$FILES_DIR"/ "$OFFSITE_RSYNC_TARGET" || echo "WARN: offsite rsync failed"
  else
    echo "offsite disabled"
  fi
else
  echo "offsite config absent (example only)"
fi

echo "==== backup end $TS ===="
