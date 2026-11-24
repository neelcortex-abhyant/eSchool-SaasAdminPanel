#!/usr/bin/env bash
# Generate a new SESSION_SECRET into secrets/ (does NOT apply to .env or restart).
# Apply only after explicit operator approval — see PRODUCTION_HARDENING_STATUS.md.
set -euo pipefail
ROOT=/opt/instituteera/compose
SECRETS="$ROOT/secrets"
mkdir -p "$SECRETS"
chmod 700 "$SECRETS"
OUT="$SECRETS/session_secret.new"
if [ -f "$OUT" ]; then
  echo "Refusing to overwrite existing $OUT — remove it intentionally first."
  exit 1
fi
python3 - <<'PY'
import secrets
from pathlib import Path
path = Path("/opt/instituteera/compose/secrets/session_secret.new")
value = secrets.token_urlsafe(48)
path.write_text(value + "\n", encoding="utf-8")
path.chmod(0o600)
import hashlib
print("WROTE", path)
print("LEN", len(value))
print("SHA12", hashlib.sha256(value.encode()).hexdigest()[:12])
print("NOT_APPLIED — copy into .env SESSION_SECRET only after approval")
PY
