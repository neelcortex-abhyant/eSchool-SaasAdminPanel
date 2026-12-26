#!/usr/bin/env bash
# Proves an encrypted backup can be restored: hashes, decryption, then a real restore into a
# throwaway PostgreSQL that has no network and keeps its data in memory.
#   verify-backup.sh /var/lib/instituteera/backups/neon/neon_<time>.dump.enc
# Prints counts only. The decrypted copy is removed on every exit.
set -euo pipefail
umask 077

ENC=${1:?backup file}
KEY=${BACKUP_KEY:-/var/lib/instituteera/backups/keys/backup.key}
NAME=school-erp-verify-$$
WORK=$(mktemp -d)
cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT
fail() { echo "BACKUP CHECK FAILED: $*" >&2; exit 1; }

[[ -f $ENC ]] || fail "file not found"
[[ -f $KEY ]] || fail "key not found"
[[ -f $ENC.sha256 && -f $ENC.cipher.sha256 ]] || fail "checksum file missing"

[[ $(sha256sum "$ENC" | awk '{print $1}') == "$(awk '{print $1}' "$ENC.cipher.sha256")" ]] || fail "encrypted file changed"
openssl enc -d -aes-256-cbc -pbkdf2 -in "$ENC" -out "$WORK/plain.dump" -pass "file:$KEY" || fail "decryption"
[[ $(sha256sum "$WORK/plain.dump" | awk '{print $1}') == "$(awk '{print $1}' "$ENC.sha256")" ]] || fail "decrypted file differs"
echo "hashes ok, decryption ok"

docker run -d --name "$NAME" --network none --memory 512m --tmpfs /var/lib/postgresql:size=400m \
  -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18 >/dev/null
for _ in $(seq 1 60); do
  # The image restarts once while initialising; TCP is only on afterwards.
  docker exec "$NAME" pg_isready -q -h 127.0.0.1 -U postgres && break
  sleep 1
done
docker exec "$NAME" createdb -h 127.0.0.1 -U postgres restored || fail "test database did not start"
docker exec -i "$NAME" pg_restore -h 127.0.0.1 -U postgres -d restored --no-owner --no-acl --exit-on-error \
  <"$WORK/plain.dump" || fail "restore"

query() { docker exec "$NAME" psql -h 127.0.0.1 -U postgres -d restored -Atc "$1"; }
tables=$(query "select count(*) from pg_tables where schemaname = 'public'")
schools=$(query "select count(*) from schools")
revision=$(query "select version_num from alembic_version")
((tables > 100 && schools > 0)) && [[ -n $revision ]] || fail "restored database looks incomplete"
echo "restore ok: tables=$tables schools=$schools revision=$revision"
