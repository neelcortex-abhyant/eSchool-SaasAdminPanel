#!/usr/bin/env bash
# Apply secrets/session_secret.new into compose/.env SESSION_SECRET and recreate API.
# INVALIDATES legacy signed admin cookies. Opaque v1 Bearer sessions stay valid.
# Requires typed confirmation. Does not print the secret.
set -euo pipefail
ROOT=/opt/instituteera/compose
NEW="$ROOT/secrets/session_secret.new"
ENVF="$ROOT/.env"
BACKUP="$ROOT/.env.bak.session.$(date -u +%Y%m%dT%H%M%SZ)"
echo "This will:"
echo "  1) Backup $ENVF"
echo "  2) Set SESSION_SECRET from $NEW"
echo "  3) Force-recreate instituteera-api"
echo "Impact: legacy itsdangerous admin cookies become invalid; users re-login."
echo "Opaque /api/v1 Bearer auth_sessions are NOT invalidated by this secret."
read -r -p "Type ROTATE-SESSION-SECRET to continue: " ans
if [ "$ans" != "ROTATE-SESSION-SECRET" ]; then
  echo "Aborted."
  exit 1
fi
[ -f "$NEW" ] || { echo "Missing $NEW — run prepare-session-secret-rotation.sh first"; exit 1; }
SECRET=$(tr -d '\r\n' < "$NEW")
[ "${#SECRET}" -ge 32 ] || { echo "Secret too short"; exit 1; }
cp -a "$ENVF" "$BACKUP"
python3 - <<PY
from pathlib import Path
env_path = Path("$ENVF")
secret = Path("$NEW").read_text(encoding="utf-8").strip()
text = env_path.read_text(encoding="utf-8")
lines = text.splitlines(True)
out = []
seen = False
for line in lines:
    if line.lstrip().startswith("SESSION_SECRET="):
        out.append(f"SESSION_SECRET={secret}\n")
        seen = True
    else:
        out.append(line)
if not seen:
    out.append(f"SESSION_SECRET={secret}\n")
env_path.write_text("".join(out), encoding="utf-8")
print("UPDATED SESSION_SECRET in .env (value not printed)")
print("BACKUP", "$BACKUP")
PY
cd "$ROOT"
docker compose up -d --force-recreate --no-deps api
echo "Recreated api — verify /health and /health/ready next."
