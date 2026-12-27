#!/usr/bin/env bash
# Daily encrypted copy of Jenkins' history, accounts and keys, also sent off this server. Run by root's cron:
#   30 1 * * * /opt/school-erp-jenkins/backup-jenkins.sh
# /etc/school-erp-jenkins/backup.conf sets OFFSITE_RSYNC_TARGET. Keep a copy of backup_key somewhere
# else: without it these files cannot be opened. Restore: see ops/hostdzire/RUNBOOK.md.
set -Eeuo pipefail
umask 077

CONF=/etc/school-erp-jenkins
OUT=/var/backups/school-erp-jenkins
KEEP=14
# shellcheck disable=SC1091
source "$CONF/backup.conf"
: "${OFFSITE_RSYNC_TARGET:?set it in $CONF/backup.conf}"
[[ -s $CONF/backup_key ]] || { echo "missing $CONF/backup_key" >&2; exit 1; }

mkdir -p "$OUT"
home=$(docker volume inspect -f '{{.Mountpoint}}' school-erp-jenkins_jenkins-home)
file=$OUT/jenkins_$(date -u +%Y%m%dT%H%M%SZ).tar.gz.enc
trap 'rm -f "$file.part"' EXIT

# Jenkins keeps writing while this runs, so tar may report changed files (exit code 1). That is fine.
{ tar -C "$home" --exclude=./workspace --exclude=./caches --exclude=./plugins --exclude=./war --exclude=./tools \
    --warning=no-file-changed -cz . || [[ $? -eq 1 ]]; } \
  | openssl enc -aes-256-cbc -pbkdf2 -salt -out "$file.part" -pass "file:$CONF/backup_key"

# A backup that cannot be opened again is not a backup.
listing=$(openssl enc -d -aes-256-cbc -pbkdf2 -in "$file.part" -pass "file:$CONF/backup_key" | tar -tz)
for needed in ./secrets/master.key ./credentials.xml ./users/users.xml; do
  grep -qxF "$needed" <<<"$listing" || { echo "backup lacks $needed" >&2; exit 1; }
done
mv "$file.part" "$file"

find "$OUT" -name 'jenkins_*.tar.gz.enc' -printf '%T@ %p\n' | sort -rn | tail -n "+$((KEEP + 1))" | cut -d' ' -f2- | xargs -r rm -f
rsync -az "$OUT/" "$OFFSITE_RSYNC_TARGET/"
echo "backup ok: $(basename "$file")"
