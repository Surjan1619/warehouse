#!/bin/sh
# Restore the production database from a backup (Linux server).
# Run from the project folder:
#
#   sh scripts/restore-prod.sh                 # lists the backups
#   sh scripts/restore-prod.sh wms-2026-12-15_020000.dump
#
# The site is unavailable for the few seconds the restore takes.
set -eu
compose="docker compose -f docker-compose.prod.yml"

if [ $# -ne 1 ]; then
    $compose exec backup sh /scripts/restore.sh
    exit 1
fi

$compose stop backend
# Start the backend again whatever happens, so the site does not stay down
trap '$compose start backend' EXIT
$compose exec backup sh /scripts/restore.sh "$1"
