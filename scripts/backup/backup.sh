#!/bin/sh
# One backup of the database, run inside the "backup" container
# (docker-compose.prod.yml). Connection comes from PGHOST, PGUSER, PGPASSWORD,
# PGDATABASE.
#
#   backup.sh            -> /backups/wms-2026-12-15_020000.dump
#   backup.sh <label>    -> /backups/wms-2026-12-15_020000-<label>.dump
#
# The file is checked to be readable before it counts, then copied to the
# second place (/backups-copy) when one is configured. Only the newest
# BACKUP_KEEP files (default 30) are kept in each place.
set -eu

# The folders can be set for the self-test (selftest.sh); production uses the defaults
DIR="${BACKUP_DIR:-/backups}"
COPY_DIR="${BACKUP_COPY_PATH:-/backups-copy}"
KEEP="${BACKUP_KEEP:-30}"

name="wms-$(date +%Y-%m-%d_%H%M%S)${1:+-$1}.dump"
tmp="$DIR/.$name.part"

# A dump that fails half way leaves no half-written file behind
trap 'rm -f "$tmp"' EXIT
# Custom format: compressed, restorable table by table with pg_restore
pg_dump --format=custom --file="$tmp"
# A file pg_restore cannot list is not a backup
pg_restore --list "$tmp" > /dev/null
mv "$tmp" "$DIR/$name"
echo "$(date '+%F %T') backup saved: $name ($(du -h "$DIR/$name" | cut -f1))"

prune() {
    # Newest first; everything past the first KEEP files goes
    ls -1 "$1"/wms-*.dump 2>/dev/null | sort -r | tail -n +"$((KEEP + 1))" | xargs -r rm -f --
}
prune "$DIR"

if [ "${BACKUP_COPY_SET:-}" = "yes" ]; then
    if cp "$DIR/$name" "$COPY_DIR/.$name.part" && mv "$COPY_DIR/.$name.part" "$COPY_DIR/$name"; then
        echo "$(date '+%F %T') second copy saved"
        prune "$COPY_DIR"
    else
        echo "$(date '+%F %T') WARNING: second copy failed; the backup itself is in $DIR" >&2
        exit 2
    fi
else
    echo "$(date '+%F %T') WARNING: no second copy (BACKUP_COPY_DIR is not set in .env)" >&2
fi
