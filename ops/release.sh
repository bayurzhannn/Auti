#!/bin/sh
# Provision once under /opt/neurostep next to the host-only config, current and previous.
set -eu
umask 077
cd "${NEUROSTEP_HOME:-/opt/neurostep}"
exec 9>release.lock
flock -n 9 || exit 2
data=${NEUROSTEP_VOLUME:-/srv/neurostep/data}
test -d "$data"
# This deployment recipe specifically requires a dm-crypt block device.
device=$(findmnt -n -o SOURCE -T "$data")
lsblk -s -no TYPE "$device" | grep -qx crypt
grep -Eq '^NEUROSTEP_STAGE=(staging|prod)$' config
secrets="${NEUROSTEP_SECRETS:-/srv/neurostep/secrets}"
test -d "$secrets"
old=$(cat current 2>/dev/null || true)
case "${1:-}" in
  install)
    printf '%s\n' "$2" | grep -Eq '^[0-9a-f]{40}$'
    next=neurostep:"$2"
    docker build --pull -t "$next" - ;;
  rollback)
    next=$(cat previous) ;;
  *) echo 'Use install SHA or rollback' >&2; exit 2 ;;
esac
docker image inspect "$next" >/dev/null
test "$next" != "$old" || exit 0

start() {
  docker run -d --name neurostep --restart unless-stopped --cap-drop ALL \
    --security-opt no-new-privileges --read-only --tmpfs /tmp:mode=1777,noexec,nosuid,nodev \
    --network neurostep --memory 1200m --memory-swap 1200m \
    -p 127.0.0.1:8560:8560 --env-file config -e ENCRYPTED_STORAGE_VERIFIED=true \
    -e NEUROSTEP_DATA=/data -e LOG_DIR=/data/logs \
    --mount "type=bind,source=$data,target=/data" \
    --mount "type=bind,source=$secrets,target=/run/secrets,readonly" "$1" || return 1
  for n in $(seq 1 35); do
    status=$(docker inspect --format '{{.State.Health.Status}}' neurostep) || return 1
    if [ "$status" = healthy ]; then return 0; fi
    sleep 2
  done
  return 1
}
stop() {
  if docker container inspect neurostep >/dev/null 2>&1; then
    docker stop -t 45 neurostep
    docker rm neurostep
  fi
}
if [ -n "$old" ]; then
  docker image inspect "$old" >/dev/null
  stop
  if ! docker run --rm --env-file config -e ENCRYPTED_STORAGE_VERIFIED=true \
      -e NEUROSTEP_DATA=/data -e LOG_DIR=/data/logs \
      --mount "type=bind,source=$data,target=/data" \
      --mount "type=bind,source=$secrets,target=/run/secrets,readonly" "$old" python maintenance.py; then
    start "$old"
    exit 1
  fi
fi
if ! start "$next"; then
  stop
  if [ -n "$old" ]; then start "$old"; fi
  exit 1
fi
if [ -n "$old" ]; then printf '%s\n' "$old" > previous; fi
printf '%s\n' "$next" > current
