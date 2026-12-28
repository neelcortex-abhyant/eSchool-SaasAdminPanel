#!/usr/bin/env bash
# Prepares HostDzire for frontend-only releases. Run as root from this folder, after approval:
#   bash install-frontend-release.sh jenkins_frontend_key.pub
# Adds the restricted deploy-web account and the release script. It does not change the backend, its
# Compose file, .env, Nginx, the firewall or sshd, and starts no container. Safe to run again.
set -euo pipefail
umask 022

PUBLIC_KEY=${1:?public key file}
HERE=$(cd "$(dirname "$0")" && pwd)
ACCOUNT=deploy-web

[[ $EUID -eq 0 ]] || { echo "run as root"; exit 1; }
[[ $(wc -l <"$PUBLIC_KEY") -le 1 ]] && ssh-keygen -l -f "$PUBLIC_KEY" >/dev/null || { echo "expected one public key"; exit 1; }
for tool in docker flock curl sudo; do command -v "$tool" >/dev/null || { echo "missing: $tool"; exit 1; }; done
docker network inspect instituteera_net >/dev/null

id "$ACCOUNT" >/dev/null 2>&1 || useradd --system --create-home --shell /bin/bash "$ACCOUNT"
passwd -l "$ACCOUNT" >/dev/null
if id -nG "$ACCOUNT" | tr ' ' '\n' | grep -Eqx 'docker|sudo|adm|root'; then echo "$ACCOUNT is in a privileged group"; exit 1; fi

install -m 755 "$HERE/frontend-release.sh" /usr/local/sbin/school-erp-frontend
install -d -m 755 /opt/instituteera/frontends
install -m 644 "$HERE/frontends.compose.yml" /opt/instituteera/frontends/frontends.compose.yml
install -d -m 700 /var/lib/school-erp-frontends
install -d -m 750 -o 10001 -g 10001 /var/lib/instituteera/school-logos

rule=$(mktemp)
echo "$ACCOUNT ALL=(root) NOPASSWD: /usr/local/sbin/school-erp-frontend" >"$rule"
visudo -cqf "$rule"
install -m 440 "$rule" /etc/sudoers.d/school-erp-frontend
rm -f "$rule"

# Root-owned, so the account cannot add keys or remove the restriction.
install -d -m 755 -o root -g root "/home/$ACCOUNT/.ssh"
printf 'restrict,command="/usr/local/sbin/school-erp-frontend" %s\n' "$(cat "$PUBLIC_KEY")" >"/home/$ACCOUNT/.ssh/authorized_keys"
chown root:root "/home/$ACCOUNT/.ssh/authorized_keys"
chmod 644 "/home/$ACCOUNT/.ssh/authorized_keys"

/usr/local/sbin/school-erp-frontend status
echo "Installed."
