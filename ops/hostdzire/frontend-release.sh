#!/usr/bin/env bash
# The only thing Jenkins can run on this server for a frontend-only release. Installed root-owned as
# /usr/local/sbin/school-erp-frontend by install-frontend-release.sh; the deploy-web account's SSH
# key is forced to it. It never touches the backend container, its settings, Nginx or the database.
#
#   status
#   deploy <admin-web|student-web> <sha> <image@sha256:digest>   registry user and token on stdin
#   rollback <admin-web|student-web>
#
# Exit codes: 0 done, 2 bad request, 20 blocked (nothing changed), 30 failed and the previous state
#             is back, 31 failed and so did the restore: needs a person.
set -Eeuo pipefail

SELF=/usr/local/sbin/school-erp-frontend
refuse() { echo "REFUSED: $*"; exit 2; }

# SCHOOL_ERP_TEST_ROOT is for the repository's tests. It is ignored for root.
if [[ $EUID -ne 0 && -z ${SCHOOL_ERP_TEST_ROOT:-} ]]; then
  request=${SSH_ORIGINAL_COMMAND:-}
  pattern='^[a-z]+( [A-Za-z0-9:@./_-]+){0,3}$'
  [[ $request =~ $pattern ]] || refuse "send one of the fixed commands"
  read -r -a words <<<"$request"
  exec sudo -n "$SELF" "${words[@]}"
fi

ROOT=
if [[ $EUID -ne 0 ]]; then ROOT=$SCHOOL_ERP_TEST_ROOT; else PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; fi
umask 077

COMPOSE_FILE=$ROOT/opt/instituteera/frontends/frontends.compose.yml
STATE=$ROOT/var/lib/school-erp-frontends
TRIES=${SCHOOL_ERP_TEST_TRIES:-30}
WAIT=${SCHOOL_ERP_TEST_WAIT:-4}
MIN_FREE_MB=3000
mkdir -p "$STATE"

log() { echo "$*" || true; printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >>"$STATE/releases.log"; }
blocked() { log "BLOCKED: $*"; exit 20; }
value() { sed -n "s/^$2=//p" "$1" 2>/dev/null | head -n 1; }

choose_app() {
  APP=$1
  case $APP in
    admin-web) REPO=ghcr.io/neelcortex-abhyant/school-erp-frontend; URL=http://127.0.0.1:3000 ;;
    student-web) REPO=ghcr.io/neelcortex-abhyant/school-erp-student-web; URL=http://127.0.0.1:3001 ;;
    *) refuse "expected admin-web or student-web" ;;
  esac
}

lock() {
  exec 9>"$STATE/lock"
  flock -n 9 || blocked "another frontend release is running"
  # A dropped SSH connection must not stop a release halfway.
  trap '' HUP PIPE
}

# Only the chosen service is named, so the other frontend keeps running as it is.
compose() {
  local image=$1; shift
  if [[ $APP == admin-web ]]; then ADMIN_WEB_IMAGE=$image docker compose -f "$COMPOSE_FILE" "$@"
  else STUDENT_WEB_IMAGE=$image docker compose -f "$COMPOSE_FILE" "$@"; fi
}

serving() {
  local sha=$1 try
  for ((try = 1; try <= TRIES; try++)); do
    if [[ $APP == admin-web ]]; then
      if curl -fsS -m 10 "$URL/api/frontend-version" 2>/dev/null | grep -q "\"release_git_sha\": *\"$sha\"" \
        && curl -fsS -m 10 -o /dev/null "$URL/login" 2>/dev/null; then return 0; fi
    elif curl -fsS -m 10 -o /dev/null "$URL/student/auth/login" 2>/dev/null; then return 0; fi
    sleep "$WAIT"
  done
  return 1
}

# Start the release described by a state file, or remove the container when there was none.
start() {
  local file=$1
  if [[ -f $file ]]; then
    compose "$(value "$file" IMAGE)" up -d --no-build --no-deps "$APP" && serving "$(value "$file" SHA)"
  else
    compose none rm -sf "$APP"
  fi
}

restore() {
  if start "$STATE/$APP.current"; then log "RESTORED $APP to $(value "$STATE/$APP.current" SHA || true)"; exit 30; fi
  log "RESTORE FAILED for $APP: manual action needed"; exit 31
}

pull() {
  local image=$1 user token config result=0
  { read -r -t 20 user && read -r -t 20 token; } || blocked "registry login was not sent"
  # Used for this pull only and never kept on this server.
  config=$(mktemp -d)
  printf %s "$token" | DOCKER_CONFIG=$config docker login ghcr.io -u "$user" --password-stdin >/dev/null 2>&1 || result=1
  if [[ $result -eq 0 ]]; then DOCKER_CONFIG=$config docker pull -q "$image" >/dev/null || result=2; fi
  rm -rf "$config"
  [[ $result -ne 1 ]] || blocked "the registry refused the login"
  [[ $result -ne 2 ]] || blocked "cannot pull $image"
}

deploy() {
  [[ $# -eq 3 ]] || refuse "deploy <app> <sha> <image>"
  choose_app "$1"
  local sha=$2 image=$3 free label
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || refuse "expected a full commit SHA"
  [[ $image == "$REPO"@sha256:* && ${image#*@sha256:} =~ ^[0-9a-f]{64}$ ]] || refuse "expected $REPO@sha256:<digest>"
  lock
  free=$(df -Pm "$STATE" | awk 'NR==2 {print $4}')
  ((free >= MIN_FREE_MB)) || blocked "only ${free} MB of disk free"
  pull "$image"
  label=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")
  [[ $label == "$sha" ]] || blocked "the image was built from '$label', not $sha"

  printf 'SHA=%s\nIMAGE=%s\n' "$sha" "$image" >"$STATE/$APP.candidate"
  log "DEPLOY start $APP sha=$sha image=$image previous=$(value "$STATE/$APP.current" SHA || true)"
  if start "$STATE/$APP.candidate"; then
    # Releasing the same image again must not lose the version to go back to.
    if [[ -f $STATE/$APP.current ]] && ! cmp -s "$STATE/$APP.current" "$STATE/$APP.candidate"; then
      cp "$STATE/$APP.current" "$STATE/$APP.previous"
    fi
    mv "$STATE/$APP.candidate" "$STATE/$APP.current"
    log "DEPLOY ok $APP sha=$sha"
    return
  fi
  compose "$image" logs --tail 40 "$APP" >"$STATE/$APP.failed.log" 2>&1 || true
  log "DEPLOY failed $APP sha=$sha; restoring"
  restore
}

rollback() {
  [[ $# -eq 1 ]] || refuse "rollback <app>"
  choose_app "$1"
  lock
  [[ -f $STATE/$APP.previous && -f $STATE/$APP.current ]] || blocked "no previous $APP release is recorded"
  log "ROLLBACK start $APP to $(value "$STATE/$APP.previous" SHA)"
  if start "$STATE/$APP.previous"; then
    mv "$STATE/$APP.current" "$STATE/$APP.candidate"
    mv "$STATE/$APP.previous" "$STATE/$APP.current"
    mv "$STATE/$APP.candidate" "$STATE/$APP.previous"
    log "ROLLBACK ok $APP"
    return
  fi
  restore
}

status() {
  docker ps --filter name=school-erp- --format '{{.Names}} {{.Status}}'
  local app
  for app in admin-web student-web; do echo "$app: $(value "$STATE/$app.current" SHA || true)"; done
  tail -n 10 "$STATE/releases.log" 2>/dev/null || true
}

command=${1:-}
[[ $# -eq 0 ]] || shift
case $command in
  status) status ;;
  deploy) deploy "$@" ;;
  rollback) rollback "$@" ;;
  *) refuse "unknown command" ;;
esac
