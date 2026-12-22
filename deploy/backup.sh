#!/bin/sh
# Back up the database, papers and downloads while ORBITAL runs; keep the newest 14.
#   deploy/backup.sh [FOLDER]      (default: deploy/backups)
set -eu
cd "$(dirname "$0")"
folder=${1:-backups}
umask 077
mkdir -p "$folder"
file="$folder/orbital-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
trap 'rm -f "$file.part"' EXIT
docker compose -f compose.yml exec -T api orbital db backup - >"$file.part"
gzip -t "$file.part"
mv "$file.part" "$file"
echo "$file"
# Names sort by time.
ls -1 "$folder"/orbital-*.tar.gz | sort -r | tail -n +15 | while read -r old; do rm -- "$old"; done
