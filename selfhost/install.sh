#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo sh selfhost/install.sh" >&2
  exit 1
fi

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

year=$(date -u +%Y)
if [ "$year" -lt 2025 ]; then
  echo "[0/7] Repairing the incorrect system clock"
  network_date=$(curl --max-time 10 --silent --show-error --head http://1.1.1.1 \
    | sed -n 's/^[Dd]ate: //p' | tr -d '\r' | head -n 1)
  if [ -z "$network_date" ]; then
    echo "Could not obtain network time" >&2
    exit 1
  fi
  date -u -s "$network_date"
fi

echo "[1/7] Installing low-memory runtime packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ca-certificates caddy chrony curl git gunicorn python3 sqlite3 unattended-upgrades

echo "[2/7] Creating the restricted service account"
if ! id kalmpich >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/kalm-pich --create-home \
    --shell /usr/sbin/nologin kalmpich
fi
install -d -o kalmpich -g kalmpich -m 0750 /var/lib/kalm-pich
install -d -o root -g root -m 0755 /opt/kalm-pich/server /var/www/kalm-pich

echo "[3/7] Installing the PWA and API"
install -m 0644 "$project_dir/index.html" /var/www/kalm-pich/index.html
install -m 0644 "$project_dir/game.html" /var/www/kalm-pich/game.html
install -m 0644 "$project_dir/sw.js" /var/www/kalm-pich/sw.js
install -m 0644 "$project_dir/manifest.webmanifest" /var/www/kalm-pich/manifest.webmanifest
install -m 0644 "$project_dir/vazir-bold.woff2" /var/www/kalm-pich/vazir-bold.woff2
install -m 0644 "$project_dir/vazir-medium.woff2" /var/www/kalm-pich/vazir-medium.woff2
install -d -m 0755 /var/www/kalm-pich/icons
install -m 0644 "$project_dir/icons/icon.svg" /var/www/kalm-pich/icons/icon.svg
install -m 0644 "$project_dir/selfhost/server/app.py" /opt/kalm-pich/server/app.py
install -m 0644 "$project_dir/selfhost/server/schema.sql" /opt/kalm-pich/server/schema.sql

echo "[4/7] Creating the server secret"
if [ ! -f /etc/kalm-pich.env ]; then
  secret=$(openssl rand -hex 32)
  umask 077
  {
    printf 'GAME_SECRET=%s\n' "$secret"
    printf 'DATABASE_PATH=/var/lib/kalm-pich/game.db\n'
    printf 'ALLOWED_ORIGIN=\n'
  } > /etc/kalm-pich.env
fi
chmod 0600 /etc/kalm-pich.env

echo "[5/7] Installing systemd services and daily backup"
install -m 0644 "$project_dir/selfhost/systemd/kalm-pich.service" /etc/systemd/system/kalm-pich.service
install -m 0644 "$project_dir/selfhost/systemd/kalm-pich-backup.service" /etc/systemd/system/kalm-pich-backup.service
install -m 0644 "$project_dir/selfhost/systemd/kalm-pich-backup.timer" /etc/systemd/system/kalm-pich-backup.timer
install -m 0755 "$project_dir/selfhost/backup.sh" /usr/local/sbin/kalm-pich-backup
printf '20 4 * * * root /usr/local/sbin/kalm-pich-backup\n' > /etc/cron.d/kalm-pich-backup
chmod 0644 /etc/cron.d/kalm-pich-backup

echo "[6/7] Configuring Caddy for a Cloudflare Tunnel"
if [ -f /etc/caddy/Caddyfile ] && ! grep -q '/var/www/kalm-pich' /etc/caddy/Caddyfile; then
  cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-kalm-pich
fi
install -m 0644 "$project_dir/selfhost/Caddyfile.tunnel" /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile

echo "[7/7] Starting services"
if [ "$(cat /proc/1/comm)" = "systemd" ]; then
  systemctl daemon-reload
  systemctl enable --now kalm-pich.service
  systemctl enable --now kalm-pich-backup.timer
  systemctl enable --now caddy.service
  systemctl restart caddy.service
elif [ "$(cat /proc/1/comm)" = "runit" ]; then
  install -d -m 0755 /etc/sv/kalm-pich/log /etc/sv/kalm-pich-web/log
  install -m 0755 "$project_dir/selfhost/runit/kalm-pich.run" /etc/sv/kalm-pich/run
  install -m 0755 "$project_dir/selfhost/runit/kalm-pich-web.run" /etc/sv/kalm-pich-web/run
  sed 's/${SERVICE_LOG_NAME:-kalm-pich}/kalm-pich/' "$project_dir/selfhost/runit/log.run" > /etc/sv/kalm-pich/log/run
  sed 's/${SERVICE_LOG_NAME:-kalm-pich}/kalm-pich-web/' "$project_dir/selfhost/runit/log.run" > /etc/sv/kalm-pich-web/log/run
  chmod 0755 /etc/sv/kalm-pich/log/run /etc/sv/kalm-pich-web/log/run
  ln -sfn /etc/sv/kalm-pich /etc/runit/runsvdir/default/kalm-pich
  ln -sfn /etc/sv/kalm-pich-web /etc/runit/runsvdir/default/kalm-pich-web
  sv up /etc/service/kalm-pich || true
  sv up /etc/service/kalm-pich-web || true
else
  echo "Unsupported init system: $(cat /proc/1/comm)" >&2
  exit 1
fi

attempt=0
until curl --fail --silent http://127.0.0.1:8080/api/online >/dev/null; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 20 ]; then
    echo "Services did not become healthy in 20 seconds" >&2
    exit 1
  fi
  sleep 1
done
echo "Kalm Pich is running locally at http://127.0.0.1:8080/"
echo "Next: create a Cloudflare Tunnel pointing to http://localhost:8080"
