#!/bin/sh
# Main process of the "backup" container: a backup every day at BACKUP_TIME
# (HH:MM in the container's time zone TZ).
#
# A computer that is off at night misses that time, so on start a backup is
# also made at once when the newest one is older than a day.
set -u

TIME="${BACKUP_TIME:-02:00}"
echo "$(date '+%F %T') backups daily at $TIME (${TZ:-UTC}), keeping ${BACKUP_KEEP:-30}"

newest=$(ls -1 /backups/wms-*.dump 2>/dev/null | sort -r | head -n 1)
if [ -z "$newest" ] || [ -n "$(find "$newest" -mmin +1440)" ]; then
    echo "$(date '+%F %T') last backup is missing or older than a day: making one now"
    /scripts/backup.sh || echo "$(date '+%F %T') BACKUP FAILED" >&2
fi

while :; do
    now=$(date +%s)
    next=$(date -d "$(date +%Y-%m-%d) $TIME" +%s)
    if [ "$next" -le "$now" ]; then
        next=$((next + 86400))
    fi
    sleep $((next - now))
    /scripts/backup.sh || echo "$(date '+%F %T') BACKUP FAILED" >&2
done
