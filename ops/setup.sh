#!/bin/bash
# Prepares one Ubuntu server for a closed pilot. Safe to repeat, existing data is never formatted.
# Usage as root, from a clone in /opt/neurostep/src
#   bash ops/setup.sh pilot.example.kz privacy@example.kz
set -euo pipefail
umask 022

domain=${1:-}
contact=${2:-}
home=/opt/neurostep
vault=/srv/neurostep
store=/var/lib/neurostep.luks
key=${NEUROSTEP_PASSPHRASE_FILE:-}

stop() { echo "$1" >&2; exit 1; }
[ "$(id -u)" = 0 ] || stop "Запустите от имени root."
[[ "$domain" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || stop "Первым укажите домен, например pilot.example.kz"
[[ "$contact" =~ ^[^[:space:]@]+@[^[:space:]@]+$ ]] || stop "Вторым укажите почту для вопросов о данных."
[ -d "$home/src/.git" ] || stop "Проект должен лежать в $home/src"
# A repeated setup finds the ports taken by its own proxy.
busy=$(ss -Htlnp '( sport = :80 or sport = :443 )' | grep -v docker-proxy || true)
[ -z "$busy" ] || stop "Порты 80 и 443 нужны сайту, но заняты другой программой. $busy"
[ "$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)" -ge 3500 ] || stop "Нужно не меньше 4 ГБ памяти."

echo "1/5 Программы"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq cryptsetup curl git ufw unattended-upgrades
if ! docker compose version >/dev/null 2>&1; then
  apt-get install -yq docker.io docker-buildx docker-compose-v2
fi
modprobe dm_crypt || stop "Сервер не поддерживает шифрование диска. Нужна виртуализация KVM."

echo "2/5 Сетевой экран и файл подкачки"
mkdir -p /run/sshd
ports=$(sshd -T | awk '/^port / {print $2}')
[ -n "$ports" ] || stop "Не удалось узнать порт SSH, сетевой экран не включён."
for port in $ports; do ufw allow "$port/tcp"; done
ufw allow 80/tcp
ufw allow 443
ufw --force enable
if [ -z "$(swapon --noheadings --show=NAME)" ]; then
  [ -e /swapfile ] || { fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile; }
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "3/5 Зашифрованное хранилище"
if [ ! -e "$store" ]; then
  free=$(df --output=avail -BG /var/lib | tail -1 | tr -dc 0-9)
  size=${NEUROSTEP_SIZE_GB:-$((free / 2))}
  [ "$size" -ge 2 ] || stop "На диске мало места."
  [ -n "$key" ] || echo "Придумайте длинную фразу из пяти и более слов. Без неё данные не восстановить никому."
  # Give the file its final name only after it has been formatted completely.
  if [ -e /dev/mapper/neurostep-new ]; then cryptsetup close neurostep-new; fi
  rm -f "$store.new"
  fallocate -l "${size}G" "$store.new"
  chmod 600 "$store.new"
  if [ -n "$key" ]; then
    cryptsetup luksFormat -q --type luks2 --key-file "$key" "$store.new"
    cryptsetup open --key-file "$key" "$store.new" neurostep-new
  else
    cryptsetup luksFormat -q --verify-passphrase --type luks2 "$store.new"
    echo "Введите ту же фразу ещё раз, чтобы открыть хранилище."
    cryptsetup open "$store.new" neurostep-new
  fi
  mkfs.ext4 -q /dev/mapper/neurostep-new
  cryptsetup close neurostep-new
  mv "$store.new" "$store"
fi
# Nothing can be written here while the encrypted storage is closed.
if ! findmnt -M "$vault" >/dev/null; then
  mkdir -p "$vault"
  chmod 700 "$vault"
  chattr +i "$vault"
fi

echo "4/5 Настройки"
umask 077
if [ ! -e "$home/config" ]; then
  cat > "$home/config" <<END
NEUROSTEP_STAGE=staging
NEUROSTEP_ORIGIN=https://$domain
PRIVACY_CONTACT=$contact
CLAMD_HOST=clamav
FORWARDED_ALLOW_IPS=172.30.0.2
EVENTS_ENABLED=false
DIAGNOSTICS_ENABLED=false
REFERENCE_CLOUD_ENABLED=false
TTS_ENABLED=false
END
fi
printf 'DOMAIN=%s\n' "$domain" > "$home/host.env"

echo "5/5 Запуск"
bash "$home/src/ops/neurostep.sh" open
install -d -m 700 -o 10001 -g 10001 "$vault/data" "$vault/secrets"
bash "$home/src/ops/neurostep.sh" deploy
echo "Готово. Адрес https://$domain"
echo "Код приглашения для первого взрослого (действует 7 дней)"
neurostep invite
