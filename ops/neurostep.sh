#!/bin/bash
# Everyday commands of the pilot server. setup.sh installs it as /usr/local/bin/neurostep.
set -euo pipefail
home=${NEUROSTEP_HOME:-/opt/neurostep}
vault=${NEUROSTEP_VAULT:-/srv/neurostep}
store=${NEUROSTEP_STORE:-/var/lib/neurostep.luks}
key=${NEUROSTEP_PASSPHRASE_FILE:-}
[ "$(id -u)" = 0 ] || { echo "Добавьте sudo перед командой." >&2; exit 1; }

open_storage() {
  if [ "$(findmnt -n -o SOURCE -M "$vault" || true)" = /dev/mapper/neurostep ]; then return; fi
  if [ ! -e /dev/mapper/neurostep ]; then
    if [ -n "$key" ]; then
      cryptsetup open --key-file "$key" "$store" neurostep
    else
      cryptsetup open "$store" neurostep
    fi
  fi
  mount /dev/mapper/neurostep "$vault"
}

wait_healthy() {
  for _ in $(seq 1 35); do
    if [ "$(docker inspect --format '{{.State.Health.Status}}' neurostep)" = healthy ]; then
      echo "NeuroStep работает."
      return
    fi
    sleep 2
  done
  echo "NeuroStep не запустился. Посмотрите docker logs neurostep" >&2
  return 1
}

deploy() {
  local sha
  sha=$(git -C "$home/src" rev-parse HEAD)
  install -d "$home/host"
  install -m 644 "$home"/src/ops/host/* "$home/host/"
  install -m 755 "$home/src/ops/release.sh" "$home/release.sh"
  install -m 755 "$home/src/ops/neurostep.sh" /usr/local/bin/neurostep
  local host=(docker compose --env-file "$home/host.env" -f "$home/host/compose.yaml")
  "${host[@]}" pull -q
  "${host[@]}" up -d --wait --wait-timeout 900 clamav
  # A replaced file stays invisible to a running container.
  "${host[@]}" up -d --force-recreate caddy
  git -C "$home/src" archive --format=tar "$sha" | "$home/release.sh" install "$sha"
  # Keep the running version and the one for rollback, remove older builds.
  docker images --format '{{.Repository}}:{{.Tag}}' neurostep \
    | grep -vxF -f <(cat "$home/current" "$home/previous" 2>/dev/null) | xargs -r docker rmi || true
  docker image prune -f >/dev/null
}

case "${1:-}" in
  open) open_storage ;;
  unlock)
    open_storage
    docker start neurostep >/dev/null
    wait_healthy ;;
  deploy) deploy ;;
  update)
    git -C "$home/src" pull --ff-only
    deploy ;;
  rollback) "$home/release.sh" rollback ;;
  invite) docker exec neurostep python manage.py invite ;;
  organizer) docker exec neurostep python manage.py organizer "${2:?Укажите логин}" ;;
  password) docker exec -it neurostep python manage.py password "${2:?Укажите логин}" ;;
  status)
    docker ps -a --format 'table {{.Names}}\t{{.Status}}'
    df -h "$vault" / ;;
  *)
    echo "Команды: unlock, update, rollback, invite, organizer ЛОГИН, password ЛОГИН, status" >&2
    exit 2 ;;
esac
