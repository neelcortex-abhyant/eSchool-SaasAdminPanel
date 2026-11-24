#!/usr/bin/env bash
# Stop-only cleanup for the local rehearsal Postgres container.
# DOES NOT delete the data volume at /var/lib/instituteera/pgdata.
# Requires explicit operator approval before running.
set -euo pipefail
echo "This will STOP (not remove volume) container instituteera-db if present."
echo "Volume /var/lib/instituteera/pgdata is preserved."
read -r -p "Type STOP-ORPHAN-DB to continue: " ans
if [ "$ans" != "STOP-ORPHAN-DB" ]; then
  echo "Aborted."
  exit 1
fi
if docker inspect instituteera-db >/dev/null 2>&1; then
  docker update --restart=no instituteera-db || true
  docker stop instituteera-db
  echo "Stopped instituteera-db. Volume retained."
else
  echo "Container instituteera-db not found."
fi
