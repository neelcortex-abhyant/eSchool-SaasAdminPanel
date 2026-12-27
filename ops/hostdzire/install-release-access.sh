#!/usr/bin/env bash
# Prepares HostDzire for Jenkins releases. Run as root from a checkout, after approval:
#   bash ops/hostdzire/install-release-access.sh jenkins_deploy_key.pub
# Creates the restricted deploy account and installs the release tools. It does not restart or
# change any container, Nginx, the firewall, sshd or .env. Safe to run again.
set -euo pipefail
umask 022

PUBLIC_KEY=${1:?public key file}
HERE=$(cd "$(dirname "$0")" && pwd)
COMPOSE_DIR=/opt/instituteera/compose
TOOLS=/opt/instituteera/release-tools
STAMP=$(date -u +%Y%m%dT%H%M%SZ)

[[ $EUID -eq 0 ]] || { echo "run as root"; exit 1; }
[[ $(wc -l <"$PUBLIC_KEY") -le 1 ]] && ssh-keygen -l -f "$PUBLIC_KEY" >/dev/null || { echo "expected one public key"; exit 1; }
[[ -f $COMPOSE_DIR/.env ]] || { echo "$COMPOSE_DIR/.env not found"; exit 1; }
for tool in docker flock curl openssl python3 sudo rsync; do command -v "$tool" >/dev/null || { echo "missing: $tool"; exit 1; }; done
# The new Compose file must take over the running container, not create a second project.
project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' instituteera-api)
[[ $project == compose ]] || { echo "instituteera-api belongs to Compose project '$project'; expected 'compose'"; exit 1; }

id deploy >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash deploy
passwd -l deploy >/dev/null
if id -nG deploy | tr ' ' '\n' | grep -Eqx 'docker|sudo|adm|root'; then echo "deploy is in a privileged group"; exit 1; fi

install -d -m 755 "$TOOLS"
install -m 755 "$HERE/release-wrapper.sh" /usr/local/sbin/school-erp-release
install -m 755 "$HERE/verify-backup.sh" "$HERE/rehearse-database-move.sh" "$TOOLS/"
install -m 644 "$HERE/compare_databases.py" "$HERE/../ci/check_migrations.py" "$TOOLS/"
install -d -m 700 /var/lib/school-erp-release
install -d -m 755 /etc/school-erp
install -d -m 750 -o 10001 -g 10001 /var/lib/instituteera/school-logos

for file in docker-compose.yml backup-instituteera.sh; do
  if ! cmp -s "$HERE/$file" "$COMPOSE_DIR/$file"; then
    [[ ! -f $COMPOSE_DIR/$file ]] || cp -a "$COMPOSE_DIR/$file" "$COMPOSE_DIR/$file.before-$STAMP"
    install -m 755 "$HERE/$file" "$COMPOSE_DIR/$file"
  fi
done

rule=$(mktemp)
echo 'deploy ALL=(root) NOPASSWD: /usr/local/sbin/school-erp-release' >"$rule"
visudo -cqf "$rule"
install -m 440 "$rule" /etc/sudoers.d/school-erp-release
rm -f "$rule"

# Root-owned, so the deploy account cannot add keys or remove the restriction.
install -d -m 755 -o root -g root /home/deploy/.ssh
printf 'restrict,command="/usr/local/sbin/school-erp-release" %s\n' "$(cat "$PUBLIC_KEY")" >/home/deploy/.ssh/authorized_keys
chown root:root /home/deploy/.ssh/authorized_keys
chmod 644 /home/deploy/.ssh/authorized_keys

/usr/local/sbin/school-erp-release status
echo "Installed. Next: log in to GHCR as root with the read-only token (RUNBOOK.md)."
