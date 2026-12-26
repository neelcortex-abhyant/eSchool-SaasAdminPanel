#!/usr/bin/env bash
# Sends one fixed command to HostDzire's release wrapper and returns its exit code.
# Needs DEPLOY_KEY and KNOWN_HOSTS (files from Jenkins credentials), DEPLOY_USER and DEPLOY_HOST.
#   ops/ci/hostdzire.sh status
set -euo pipefail
exec ssh -i "$DEPLOY_KEY" \
  -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 \
  -o ServerAliveInterval=30 -o ServerAliveCountMax=10 \
  -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$KNOWN_HOSTS" \
  "$DEPLOY_USER@$DEPLOY_HOST" "$*"
