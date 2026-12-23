#!/bin/bash
# Installs the pilot on a disposable machine and simulates a reboot. Never run on a real server.
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "Only for a disposable CI machine" >&2; exit 1; }
domain=neurostep.internal
export NEUROSTEP_PASSPHRASE_FILE=/run/trial-passphrase NEUROSTEP_SIZE_GB=2
head -c 24 /dev/urandom | base64 | tr -d '\n' > "$NEUROSTEP_PASSPHRASE_FILE"
mkdir -p /opt/neurostep
git clone -q "$PWD" /opt/neurostep/src
log=/run/trial.log
exec > >(tee "$log") 2>&1
report() {
  code=$?
  if [ "$code" != 0 ]; then
    docker ps -a || true
    for name in neurostep neurostep-host-caddy-1 neurostep-host-clamav-1; do
      echo "-- $name"
      docker logs --tail 12 "$name" || true
    done
    sleep 1
    # An annotation is readable on the run page without opening the full log.
    echo "::error title=Server trial::$(tail -n 60 "$log" | cut -c1-300 | sed 's/%/%25/g' | awk '{printf "%s%%0A", $0}')"
  fi
  exit "$code"
}
trap report EXIT
step() { echo "== $1"; }
fail() { echo "FAILED $1" >&2; exit 1; }

step "Free the web ports of the CI image"
if [ -n "$(ss -Htln '( sport = :80 or sport = :443 )')" ]; then
  if bash /opt/neurostep/src/ops/setup.sh "$domain" privacy@example.org; then fail "busy ports accepted"; fi
fi
for pid in $(ss -Htlnp '( sport = :80 or sport = :443 )' | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do
  unit=$(ps -o unit= -p "$pid" || true)
  echo "$pid $(ps -o args= -p "$pid" || true) $unit"
  if [ -n "$unit" ]; then systemctl stop "$unit"; fi
done

step "Installation"
code=$(bash /opt/neurostep/src/ops/setup.sh "$domain" privacy@example.org | tee /dev/stderr | tail -1)
# The internal name gets a local certificate, the rest of the path is the same as for a real domain.
site() { curl -sk --max-time 30 --resolve "$domain:443:127.0.0.1" -H "Origin: https://$domain" "$@"; }
api() { site -H 'Content-Type: application/json' -H 'X-Forwarded-For: 203.0.113.9' -d "$2" "https://$domain/api/$1"; }
for _ in $(seq 1 20); do if site -f "https://$domain/health" >/dev/null; then break; fi; sleep 1; done
site -f "https://$domain/health" | grep -q '"ok":true' || fail "health over HTTPS"
curl -s -o /dev/null -w '%{redirect_url}' --resolve "$domain:80:127.0.0.1" "http://$domain/" | grep -q "^https://$domain/" || fail "redirect to HTTPS"

step "Closed registration"
password=$(head -c 18 /dev/urandom | base64)
api register "{\"login\":\"trial\",\"password\":\"$password\",\"adult\":true,\"code\":\"wrong\"}" | grep -q '"error"' || fail "registration without an invitation"
api register "{\"login\":\"trial\",\"password\":\"$password\",\"adult\":true,\"code\":\"$code\"}" | grep -q '"signedIn":true' || fail "registration with the invitation"

step "Real visitor address, spoofed header ignored"
docker exec -i neurostep python - <<'P' || fail "visitor address"
import accounts
bucket = lambda ip: "source:" + accounts.digest(ip)
with accounts.database() as db:
    known = {row[0] for row in db.execute("SELECT bucket FROM limits")}
assert any(b.startswith("source:") for b in known)
assert not known & {bucket("203.0.113.9"), bucket("172.30.0.2")}
P

step "Antivirus"
docker exec -i neurostep python - <<'P' || fail "antivirus"
import base64
import socket
import struct
import guard
guard.scan(b"plain picture bytes")
sample = base64.b64decode("WDVPIVAlQEFQWzRcUFpYNTQoUF4pN0NDKTd9JEVJQ0FSLVNUQU5EQVJELUFOVElWSVJVUy1URVNULUZJTEUhJEgrSCo=")
with socket.create_connection(("clamav", 3310), timeout=30) as sock:
    sock.sendall(b"zINSTREAM\0" + struct.pack(">I", len(sample)) + sample + b"\0" * 4)
    assert b"FOUND" in sock.recv(1024)
P

step "Only 80 and 443 are open to the network"
published=$(docker ps --format '{{.Ports}}' | tr ',' '\n' | grep -- '->' | grep -vE '127\.0\.0\.1:8560->|:(80|443)->' || true)
[ -z "$published" ] || fail "published ports $published"

step "Reboot. Nothing starts or is stored until the owner unlocks the disk"
docker stop -t 45 neurostep >/dev/null
umount /srv/neurostep
cryptsetup close neurostep
! docker start neurostep 2>/dev/null || fail "started without the encrypted storage"
[ -z "$(ls -A /srv/neurostep)" ] || fail "files outside the encrypted storage"
site -o /dev/null -w '%{http_code}' "https://$domain/" | grep -q 502 || fail "maintenance page"
neurostep unlock
api login "{\"login\":\"trial\",\"password\":\"$password\"}" | grep -q '"signedIn":true' || fail "account after reboot"

step "Second setup keeps the data"
bash /opt/neurostep/src/ops/setup.sh "$domain" privacy@example.org >/dev/null
api login "{\"login\":\"trial\",\"password\":\"$password\"}" | grep -q '"signedIn":true' || fail "account after repeated setup"

step "Update makes a verified backup, rollback works"
git -C /opt/neurostep/src -c user.name=trial -c user.email=trial@example.org commit -q --allow-empty -m trial
neurostep deploy_trial 2>/dev/null && fail "unknown command accepted"
bash /opt/neurostep/src/ops/neurostep.sh deploy
ls /srv/neurostep/data/backups/pilot-*.zip >/dev/null || fail "backup"
neurostep rollback
api login "{\"login\":\"trial\",\"password\":\"$password\"}" | grep -q '"signedIn":true' || fail "account after rollback"
neurostep status
echo "Server trial passed"
