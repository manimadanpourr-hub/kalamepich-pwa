#!/bin/sh
set -eu

database=/var/lib/kalm-pich/game.db
backup_dir=/var/backups/kalm-pich

install -d -m 0700 "$backup_dir"
if [ ! -f "$database" ]; then
  echo "Database does not exist yet: $database" >&2
  exit 0
fi

stamp=$(date -u +%Y%m%d-%H%M%S)
sqlite3 "$database" ".backup '$backup_dir/game-$stamp.db'"
find "$backup_dir" -type f -name 'game-*.db' -mtime +14 -delete
