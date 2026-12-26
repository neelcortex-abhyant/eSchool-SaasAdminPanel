#!/usr/bin/env bash
# The only thing Jenkins can run on this server. Installed root-owned as
# /usr/local/sbin/school-erp-release by install-release-access.sh.
#
# The deploy account's SSH key is forced to this script. It re-runs itself through a sudo rule
# that allows this one path. The deploy account has no shell and no Docker access.
#
#   status                                          what is running, recent releases
#   report                                          disk, memory, containers, certificate, backup age
#   backup                                          new backup, verified by restoring it
#   verify-backup [file name]                       restore-test an existing backup
#   migrate-plan <sha> <backend image>              pending migrations and their SQL; changes nothing
#   migrate <sha> <backend image> <current> <head> <sql sha256> [allow-risky]
#   deploy <sha> <backend image> <frontend image> [student sha] [student image]
#                                             all images; restores the old set if checks fail
#   rollback                                        previous pair of images; never touches the database
#
# Exit codes: 0 done, 2 bad request, 20 blocked by a safety check (nothing changed),
#             30 release failed and the previous one is running again, 31 release failed and so did
#             the restore: needs a person.
set -Eeuo pipefail

SELF=/usr/local/sbin/school-erp-release

say() { printf '%s\n' "$*" || true; }
refuse() { say "REFUSED: $*"; exit 2; }

# SCHOOL_ERP_TEST_ROOT is for the repository's tests. It is ignored for root.
if [[ $EUID -ne 0 && -z ${SCHOOL_ERP_TEST_ROOT:-} ]]; then
  request=${SSH_ORIGINAL_COMMAND:-}
  pattern='^[a-z-]+( [A-Za-z0-9:@./_-]+){0,6}$'
  [[ $request =~ $pattern ]] || refuse "send one of the fixed commands"
  read -r -a words <<<"$request"
  exec sudo -n "$SELF" "${words[@]}"
fi

ROOT=
if [[ $EUID -ne 0 ]]; then ROOT=$SCHOOL_ERP_TEST_ROOT; else PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; fi
umask 077

COMPOSE_DIR=$ROOT/opt/instituteera/compose
TOOLS=$ROOT/opt/instituteera/release-tools
STATE=$ROOT/var/lib/school-erp-release
BACKUPS=$ROOT/var/lib/instituteera/backups
CERT=$ROOT/etc/school-erp/tls/live/school-erp-ip/fullchain.pem
BACKEND=ghcr.io/neelcortex-abhyant/school-erp-backend
FRONTEND=ghcr.io/neelcortex-abhyant/school-erp-frontend
STUDENT=ghcr.io/neelcortex-abhyant/school-erp-student-web
API_URL=http://127.0.0.1:8000
WEB_URL=http://127.0.0.1:3000
STUDENT_URL=http://127.0.0.1:3001

REQUIRE_OFFSITE=1          # migrations need a backup that also left this server
BACKUP_VALID_SECONDS=7200  # how long a verified backup authorises a migration
HEALTH_TRIES=30
HEALTH_WAIT=5
MIN_FREE_MB=3000
KEEP_IMAGES=5
# Root-owned overrides for the values above.
# shellcheck disable=SC1091
[[ ! -f $ROOT/etc/school-erp/release.conf ]] || source "$ROOT/etc/school-erp/release.conf"

mkdir -p "$STATE/plans"
LOG=$STATE/releases.log
log() { say "$*"; printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >>"$LOG"; }
blocked() { log "BLOCKED: $*"; exit 20; }

need_sha() { [[ $1 =~ ^[0-9a-f]{40}$ ]] || refuse "expected a full commit SHA"; }
need_image() {
  local prefix=$1 image=$2
  [[ $image == "$prefix"@sha256:* && ${image#*@sha256:} =~ ^[0-9a-f]{64}$ ]] \
    || refuse "expected $prefix@sha256:<digest>"
}
need_revision() { [[ $1 =~ ^[A-Za-z0-9_]+$ ]] || refuse "bad revision name"; }

# One change at a time.
lock() {
  exec 9>"$STATE/lock"
  flock -n 9 || blocked "another release operation is running"
  # A dropped SSH connection must not stop a release halfway.
  trap '' HUP PIPE
}

compose() {
  local env_file=$1
  shift
  docker compose --env-file "$env_file" -f "$COMPOSE_DIR/docker-compose.yml" "$@"
}

value() { sed -n "s/^$2=//p" "$1" | head -n 1; }

fetch_image() {
  local image=$1 sha=$2 label
  docker pull -q "$image" >/dev/null || blocked "cannot pull $image"
  label=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")
  [[ $label == "$sha" ]] || blocked "$image was built from '$label', not $sha"
}

served_sha() { curl -fsS -m 10 "$1" 2>/dev/null | sed -n 's/.*"release_git_sha": *"\([0-9a-f]*\)".*/\1/p'; }

alembic_in() {
  local env_file=$1
  shift
  compose "$env_file" run --rm --no-deps -T -e PYTHONPATH=/app api alembic -c /app/alembic.ini "$@"
}

only_revision() { sed -nE 's/^([A-Za-z0-9_]+)( \(.*\))?$/\1/p' | tail -n 1; }

candidate_env() {
  printf 'RELEASE_SHA=%s\nAPI_IMAGE=%s\nWEB_IMAGE=%s\nSTUDENT_IMAGE=%s\n' "$1" "$2" "$3" "${4:-}"
}

# --- release -------------------------------------------------------------

# What is running now, also for the first release, when the old image was built on this server.
snapshot_current() {
  if [[ -f $STATE/current.env ]]; then
    cp "$STATE/current.env" "$STATE/before.env"
    return
  fi
  local image sha
  image=$(docker inspect -f '{{.Image}}' instituteera-api) || blocked "the running backend cannot be read"
  sha=$(served_sha "$API_URL/health") || true
  [[ -n $sha ]] || blocked "the running backend does not report its commit, so it could not be restored safely"
  docker tag "$image" "school-erp-backend:before-$sha"
  candidate_env "$sha" "school-erp-backend:before-$sha" "" >"$STATE/before.env"
}

start_release() {
  local env_file=$1
  local -a services=(api)
  if [[ -n $(value "$env_file" WEB_IMAGE) ]]; then
    services+=(web)
  else
    # The release before the frontend moved here had no frontend container.
    docker rm -f school-erp-web >/dev/null 2>&1 || true
  fi
  if [[ -n $(value "$env_file" STUDENT_IMAGE) ]]; then
    services+=(student-web)
  else
    docker rm -f school-erp-student-web >/dev/null 2>&1 || true
  fi
  compose "$env_file" up -d --no-build --no-deps "${services[@]}"
}

student_ok() {
  local code
  code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$STUDENT_URL/student/" 2>/dev/null || true)
  case "$code" in
    2*|3*|4*) return 0 ;;
    *) return 1 ;;
  esac
}

release_ok() {
  local env_file=$1 sha web student try
  sha=$(value "$env_file" RELEASE_SHA)
  web=$(value "$env_file" WEB_IMAGE)
  student=$(value "$env_file" STUDENT_IMAGE)
  for ((try = 1; try <= HEALTH_TRIES; try++)); do
    if curl -fsS -m 10 -o /dev/null "$API_URL/health/ready" 2>/dev/null \
      && [[ $(served_sha "$API_URL/health") == "$sha" ]] \
      && { [[ -z $web ]] || {
        [[ $(served_sha "$WEB_URL/api/frontend-version") == "$sha" ]] \
          && curl -fsS -m 10 -o /dev/null "$WEB_URL/login" 2>/dev/null
      }; } \
      && { [[ -z $student ]] || student_ok; }; then
      return 0
    fi
    sleep "$HEALTH_WAIT"
  done
  return 1
}

remove_old_images() {
  local repo id keep
  keep=$(docker image inspect -f '{{.Id}}' \
    "$(value "$STATE/current.env" API_IMAGE)" "$(value "$STATE/current.env" WEB_IMAGE)" \
    "$(value "$STATE/current.env" STUDENT_IMAGE)" \
    "$(value "$STATE/previous.env" API_IMAGE)" "$(value "$STATE/previous.env" WEB_IMAGE)" \
    "$(value "$STATE/previous.env" STUDENT_IMAGE)" 2>/dev/null || true)
  for repo in "$BACKEND" "$FRONTEND" "$STUDENT"; do
    # Newest first; only this system's own images.
    docker images --no-trunc --format '{{.ID}}' "$repo" | awk '!seen[$0]++' | tail -n "+$((KEEP_IMAGES + 1))" \
      | while read -r id; do
        grep -qxF "$id" <<<"$keep" || docker rmi "$id" >/dev/null 2>&1 || true
      done
  done
}

deploy() {
  [[ $# -eq 3 || $# -eq 5 ]] || refuse "deploy <sha> <backend image> <frontend image> [student sha] [student image]"
  local sha=$1 api=$2 web=$3 student_sha=${4:-} student=${5:-} free current head
  need_sha "$sha"; need_image "$BACKEND" "$api"; need_image "$FRONTEND" "$web"
  if [[ -n $student ]]; then
    # The student web releases on its own commits, so its revision is checked against its own SHA.
    need_sha "$student_sha"; need_image "$STUDENT" "$student"
  fi
  lock
  free=$(df -Pm "$STATE" | awk 'NR==2 {print $4}')
  ((free >= MIN_FREE_MB)) || blocked "only ${free} MB of disk free"
  fetch_image "$api" "$sha"
  fetch_image "$web" "$sha"
  if [[ -n $student ]]; then
    fetch_image "$student" "$student_sha"
  fi
  candidate_env "$sha" "$api" "$web" "$student" >"$STATE/candidate.env"

  current=$(alembic_in "$STATE/candidate.env" current 2>/dev/null | only_revision) || true
  head=$(alembic_in "$STATE/candidate.env" heads 2>/dev/null | only_revision) || true
  [[ -n $current && -n $head ]] || blocked "cannot read the database revision with this image"
  [[ $current == "$head" ]] || blocked "database is at $current, this release needs $head: run Database-Migration first"

  snapshot_current
  log "DEPLOY start sha=$sha backend=$api frontend=$web student=${student:-none} previous=$(value "$STATE/before.env" RELEASE_SHA)"
  if start_release "$STATE/candidate.env" && release_ok "$STATE/candidate.env"; then
    mv "$STATE/before.env" "$STATE/previous.env"
    mv "$STATE/candidate.env" "$STATE/current.env"
    log "DEPLOY ok sha=$sha"
    remove_old_images || true
    return
  fi

  log "DEPLOY failed sha=$sha; restoring the previous release"
  docker logs --tail 40 instituteera-api >"$STATE/failed-$sha-api.log" 2>&1 || true
  docker logs --tail 40 school-erp-web >"$STATE/failed-$sha-web.log" 2>&1 || true
  docker logs --tail 40 school-erp-student-web >"$STATE/failed-$sha-student.log" 2>&1 || true
  if start_release "$STATE/before.env" && release_ok "$STATE/before.env"; then
    log "RESTORED sha=$(value "$STATE/before.env" RELEASE_SHA) after failed $sha"
    exit 30
  fi
  log "RESTORE FAILED after $sha: manual action needed"
  exit 31
}

rollback() {
  [[ $# -eq 0 ]] || refuse "rollback takes no arguments"
  lock
  [[ -f $STATE/previous.env && -f $STATE/current.env ]] || blocked "no previous release is recorded"
  local from to
  from=$(value "$STATE/current.env" RELEASE_SHA)
  to=$(value "$STATE/previous.env" RELEASE_SHA)
  log "ROLLBACK start from=$from to=$to"
  if start_release "$STATE/previous.env" && release_ok "$STATE/previous.env"; then
    # Swapped, so the release just left can be returned to in the same way.
    mv "$STATE/current.env" "$STATE/swap.env"
    mv "$STATE/previous.env" "$STATE/current.env"
    mv "$STATE/swap.env" "$STATE/previous.env"
    log "ROLLBACK ok sha=$to (database unchanged)"
    say "RESTORED_SHA=$to"
    return
  fi
  log "ROLLBACK FAILED to=$to: manual action needed"
  exit 31
}

# --- backups -------------------------------------------------------------

latest_backup() { ls -1t "$BACKUPS"/neon/neon_*.dump.enc 2>/dev/null | head -n 1; }

verify_backup() {
  [[ $# -le 1 ]] || refuse "verify-backup [file name]"
  local file
  if [[ $# -eq 1 ]]; then
    [[ $1 =~ ^neon_[0-9TZ]+\.dump\.enc$ ]] || refuse "bad backup name"
    file=$BACKUPS/neon/$1
  else
    file=$(latest_backup) || true
  fi
  [[ -n $file && -f $file ]] || blocked "no such backup"
  bash "$TOOLS/verify-backup.sh" "$file" || blocked "backup $(basename "$file") failed verification"
  log "BACKUP verified $(basename "$file")"
}

backup() {
  [[ $# -eq 0 ]] || refuse "backup takes no arguments"
  lock
  local before after offsite
  before=$(latest_backup) || true
  rm -f "$STATE/verified-backup"
  bash "$COMPOSE_DIR/backup-instituteera.sh" || blocked "the backup script failed; see $BACKUPS/backup.log"
  after=$(latest_backup) || true
  [[ -n $after && $after != "$before" ]] || blocked "the backup script produced no new file"
  verify_backup "$(basename "$after")"
  offsite=$(cat "$BACKUPS/offsite.status" 2>/dev/null || echo disabled)
  printf 'NAME=%s\nAT=%s\nOFFSITE=%s\n' "$(basename "$after")" "$(date +%s)" "$offsite" >"$STATE/verified-backup"
  say "BACKUP=$(basename "$after")"
  say "OFFSITE=$offsite"
}

# --- migrations ----------------------------------------------------------

# Sets PLAN_CURRENT, PLAN_HEAD, PLAN_FILE, PLAN_HASH, PLAN_RISKY.
make_plan() {
  local sha=$1 api=$2 rc=0
  fetch_image "$api" "$sha"
  candidate_env "$sha" "$api" "" >"$STATE/plan.env"
  PLAN_CURRENT=$(alembic_in "$STATE/plan.env" current 2>/dev/null | only_revision) || true
  PLAN_HEAD=$(alembic_in "$STATE/plan.env" heads 2>/dev/null) || true
  [[ $(grep -c . <<<"$PLAN_HEAD") -eq 1 ]] || blocked "expected exactly one migration head"
  PLAN_HEAD=$(only_revision <<<"$PLAN_HEAD")
  [[ -n $PLAN_CURRENT && -n $PLAN_HEAD ]] || blocked "cannot read the database revision"
  PLAN_FILE=$STATE/plans/$sha.sql
  PLAN_RISKY=0
  PLAN_HASH=none
  [[ $PLAN_CURRENT != "$PLAN_HEAD" ]] || return 0
  alembic_in "$STATE/plan.env" upgrade "$PLAN_CURRENT:$PLAN_HEAD" --sql >"$PLAN_FILE" 2>/dev/null \
    || blocked "cannot generate the SQL from $PLAN_CURRENT to $PLAN_HEAD"
  PLAN_HASH=$(sha256sum "$PLAN_FILE" | awk '{print $1}')
  python3 "$TOOLS/check_migrations.py" sql "$PLAN_FILE" >"$PLAN_FILE.findings" || rc=$?
  case $rc in
    0) ;;
    3) PLAN_RISKY=1 ;;
    *) blocked "the SQL check could not run" ;;
  esac
}

migrate_plan() {
  [[ $# -eq 2 ]] || refuse "migrate-plan <sha> <backend image>"
  need_sha "$1"; need_image "$BACKEND" "$2"
  lock
  make_plan "$1" "$2"
  say "CURRENT=$PLAN_CURRENT"
  say "HEAD=$PLAN_HEAD"
  if [[ $PLAN_CURRENT == "$PLAN_HEAD" ]]; then say "PENDING=0"; else say "PENDING=1"; fi
  say "SQL_SHA256=$PLAN_HASH"
  say "RISKY=$PLAN_RISKY"
  if [[ $PLAN_CURRENT != "$PLAN_HEAD" ]]; then
    cat "$PLAN_FILE.findings"
    say "----- SQL -----"
    cat "$PLAN_FILE"
  fi
}

migrate() {
  [[ $# -eq 5 || $# -eq 6 ]] || refuse "migrate <sha> <backend image> <current> <head> <sql sha256> [allow-risky]"
  local sha=$1 api=$2 current=$3 head=$4 hash=$5 risky=${6:-} age after
  need_sha "$sha"; need_image "$BACKEND" "$api"; need_revision "$current"; need_revision "$head"
  [[ $hash =~ ^[0-9a-f]{64}$ ]] || refuse "bad SQL hash"
  [[ -z $risky || $risky == allow-risky ]] || refuse "unknown option"
  lock
  make_plan "$sha" "$api"
  [[ $PLAN_CURRENT == "$current" && $PLAN_HEAD == "$head" && $PLAN_HASH == "$hash" ]] \
    || blocked "the plan changed since it was approved; review it again"
  [[ $PLAN_RISKY -eq 0 || $risky == allow-risky ]] || blocked "this SQL needs separate approval"

  [[ -f $STATE/verified-backup ]] || blocked "take a verified backup first"
  age=$(($(date +%s) - $(value "$STATE/verified-backup" AT)))
  ((age >= 0 && age <= BACKUP_VALID_SECONDS)) || blocked "the verified backup is ${age}s old; take a new one"
  [[ $REQUIRE_OFFSITE -eq 0 || $(value "$STATE/verified-backup" OFFSITE) == ok ]] \
    || blocked "the backup has no offsite copy"

  log "MIGRATE start $current -> $head sha=$sha backup=$(value "$STATE/verified-backup" NAME) risky=$PLAN_RISKY"
  if ! alembic_in "$STATE/plan.env" upgrade "$head"; then
    log "MIGRATE failed; the transaction was rolled back, the application was not changed"
    exit 1
  fi
  after=$(alembic_in "$STATE/plan.env" current 2>/dev/null | only_revision) || true
  [[ $after == "$head" ]] || { log "MIGRATE check failed: database is at $after"; exit 1; }
  log "MIGRATE ok revision=$after"
  say "REVISION=$after"
}

# --- reading -------------------------------------------------------------

status() {
  local name
  if [[ -f $STATE/current.env ]]; then cat "$STATE/current.env"; else say "RELEASE_SHA=$(served_sha "$API_URL/health" || true)"; fi
  if [[ -f $STATE/previous.env ]]; then sed 's/^/PREVIOUS_/' "$STATE/previous.env"; fi
  for name in instituteera-api school-erp-web school-erp-student-web school-erp-postgres; do
    docker inspect -f '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}} restarts={{.RestartCount}}' "$name" 2>/dev/null || true
  done
  if [[ -f $LOG ]]; then tail -n 15 "$LOG"; fi
}

# Prints readings and one PROBLEM line for each value outside its limit; fails if there are any.
report() {
  local problems=0 used available latest age name restarts
  problem() { say "PROBLEM: $*"; problems=$((problems + 1)); }

  used=$(df -P "$STATE" | awk 'NR==2 {sub("%", "", $5); print $5}')
  say "DISK_USED_PERCENT=$used"
  ((used < 80)) || problem "disk ${used}% full"
  available=$(free -m | awk '/^Mem:/ {print $7}')
  say "MEMORY_AVAILABLE_MB=$available"
  ((available > 300)) || problem "only ${available} MB of memory available"

  for name in instituteera-api school-erp-web school-erp-student-web school-erp-postgres; do
    restarts=$(docker inspect -f '{{.RestartCount}}' "$name" 2>/dev/null) || continue
    say "RESTARTS $name=$restarts"
    ((restarts < 5)) || problem "$name restarted $restarts times"
  done

  latest=$(latest_backup) || true
  if [[ -n $latest ]]; then
    age=$((($(date +%s) - $(stat -c %Y "$latest")) / 3600))
    say "BACKUP_AGE_HOURS=$age"
    ((age <= 26)) || problem "latest backup is $age hours old"
  else
    problem "no backup found"
  fi
  if [[ $REQUIRE_OFFSITE -eq 1 && $(cat "$BACKUPS/offsite.status" 2>/dev/null) != ok ]]; then
    problem "backups are not copied offsite"
  fi

  if [[ -f $CERT ]]; then
    say "CERTIFICATE $(openssl x509 -in "$CERT" -noout -enddate)"
    openssl x509 -in "$CERT" -noout -checkend $((3 * 86400)) >/dev/null || problem "IP certificate expires within 3 days"
  fi

  if docker inspect school-erp-postgres >/dev/null 2>&1; then
    name=$(docker exec school-erp-postgres psql -U school_erp_owner -d eschool_saas_v1 -Atc \
      "select coalesce(last_failed_time > coalesce(last_archived_time, 'epoch'), false) from pg_stat_archiver" 2>/dev/null) || name=unknown
    [[ $name == f ]] || problem "PostgreSQL log archiving: failing=$name"
  fi
  ((problems == 0))
}

command=${1:-}
[[ $# -eq 0 ]] || shift
case $command in
  status) status ;;
  report) report ;;
  backup) backup "$@" ;;
  verify-backup) verify_backup "$@" ;;
  migrate-plan) migrate_plan "$@" ;;
  migrate) migrate "$@" ;;
  deploy) deploy "$@" ;;
  rollback) rollback "$@" ;;
  *) refuse "unknown command" ;;
esac
