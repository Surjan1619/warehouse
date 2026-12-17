#!/bin/sh
# Self-test of backup.sh and restore.sh against a throwaway database. Run it
# inside a PostgreSQL container that has these scripts, e.g. the dev one:
#
#   docker compose cp scripts/backup db:/tmp/backup-scripts
#   docker compose exec db sh /tmp/backup-scripts/selftest.sh
#
# The real database and the real backup folders are not touched: everything
# happens in the database "wms_backup_selftest" and in folders under /tmp,
# which are removed at the end. Prints "ALL OK" or the first check that failed.
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d /tmp/backup-selftest.XXXXXX)"
export PGHOST="${PGHOST:-localhost}"
export PGUSER="${PGUSER:-${POSTGRES_USER:-postgres}}"
export PGPASSWORD="${PGPASSWORD:-${POSTGRES_PASSWORD:-}}"
export PGDATABASE=wms_backup_selftest
export BACKUP_DIR="$WORK/backups"
export BACKUP_COPY_PATH="$WORK/copy"
export BACKUP_KEEP=2
mkdir -p "$BACKUP_DIR" "$BACKUP_COPY_PATH"

cleanup() {
    dropdb --if-exists "$PGDATABASE" 2>/dev/null || true
    rm -rf "$WORK"
}
trap cleanup EXIT

fail() {
    echo "FAILED: $1" >&2
    exit 1
}
count() { ls -1 "$1"/wms-*.dump 2>/dev/null | wc -l; }
value() { psql -Atqc "select x from t"; }

dropdb --if-exists "$PGDATABASE"
createdb "$PGDATABASE"
psql -qc "create table t (x int); insert into t values (1);"

# 1. A backup is a readable file; without a second place it warns but succeeds
BACKUP_COPY_SET=no sh "$HERE/backup.sh" a 2>/dev/null || fail "backup without a second copy"
[ "$(count "$BACKUP_DIR")" -eq 1 ] || fail "one backup expected"
pg_restore --list "$BACKUP_DIR"/wms-*-a.dump > /dev/null || fail "backup is not readable"

# 2. With a second place, the copy is made too; only the newest KEEP are kept in both
BACKUP_COPY_SET=yes sh "$HERE/backup.sh" b > /dev/null || fail "backup b"
BACKUP_COPY_SET=yes sh "$HERE/backup.sh" c > /dev/null || fail "backup c"
[ "$(count "$BACKUP_DIR")" -eq 2 ] || fail "only $BACKUP_KEEP backups must be kept, found $(count "$BACKUP_DIR")"
ls "$BACKUP_DIR"/wms-*-a.dump > /dev/null 2>&1 && fail "the oldest backup must be pruned"
[ "$(count "$BACKUP_COPY_PATH")" -eq 2 ] || fail "second copies expected"
cmp -s "$BACKUP_DIR"/wms-*-c.dump "$BACKUP_COPY_PATH"/wms-*-c.dump || fail "the copy differs"

# 3. A second place that cannot be written: exit code 2, the backup itself is kept
rc=0
BACKUP_COPY_SET=yes BACKUP_COPY_PATH="$WORK/no/such/dir" sh "$HERE/backup.sh" d > /dev/null 2>&1 || rc=$?
[ "$rc" -eq 2 ] || fail "a failed copy must end with code 2, got $rc"
ls "$BACKUP_DIR"/wms-*-d.dump > /dev/null 2>&1 || fail "the backup must stay when only the copy fails"

# 4. A dump that fails leaves no file, not even a half-written one
PGDATABASE=no_such_database_selftest BACKUP_COPY_SET=no sh "$HERE/backup.sh" e > /dev/null 2>&1 && fail "a failed dump must fail"
ls -A "$BACKUP_DIR" | grep -q -- "-e.dump" && fail "a failed dump left a file"

# 5. Restore puts the data back and keeps a "before-restore" backup of what it replaced
psql -qc "update t set x = 2"
[ "$(value)" = "2" ] || fail "test data not changed"
saved="$(ls -1 "$BACKUP_DIR"/wms-*-d.dump)"
BACKUP_COPY_SET=no BACKUP_KEEP=10 sh "$HERE/restore.sh" "$(basename "$saved")" > /dev/null 2>&1 || fail "restore"
[ "$(value)" = "1" ] || fail "restore did not bring the data back (x = $(value))"
ls "$BACKUP_DIR"/wms-*-before-restore.dump > /dev/null 2>&1 || fail "no before-restore backup"

# 6. Restore of a file that is not there changes nothing
psql -qc "update t set x = 3"
sh "$HERE/restore.sh" no-such-file.dump > /dev/null 2>&1 && fail "restore of a missing file must fail"
[ "$(value)" = "3" ] || fail "a failed restore changed the data"

echo "ALL OK"
