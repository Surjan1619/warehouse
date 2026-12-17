#!/bin/sh
# Put the database back to the state of a backup file. Run inside the
# "backup" container while the backend is stopped (scripts/restore-prod.ps1 or
# scripts/restore-prod.sh do all the steps):
#
#   restore.sh wms-2026-12-15_020000.dump
#
# Before anything is replaced, the current database is saved as a backup
# labelled "before-restore", so a restore can itself be undone.
set -eu

DIR="${BACKUP_DIR:-/backups}"

if [ $# -ne 1 ]; then
    echo "usage: restore.sh <backup file name>; available:" >&2
    ls -1 "$DIR"/wms-*.dump 2>/dev/null | sort -r | xargs -r -n1 basename >&2
    exit 1
fi

file="$1"
[ -f "$file" ] || file="$DIR/$1"
if [ ! -f "$file" ]; then
    echo "no such backup: $1" >&2
    exit 1
fi
pg_restore --list "$file" > /dev/null

sh "$(dirname "$0")/backup.sh" before-restore || [ $? -eq 2 ]  # 2 = saved, only the second copy failed

# One transaction: if anything fails, the database stays as it was
pg_restore --clean --if-exists --no-owner --single-transaction --dbname="$PGDATABASE" "$file"
echo "$(date '+%F %T') restored from $(basename "$file")"
