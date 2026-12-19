# Restore the production database from a backup (Windows, Docker Desktop).
# Run from the project folder:
#
#   .\scripts\restore-prod.ps1                                  # lists the backups
#   .\scripts\restore-prod.ps1 wms-2026-12-15_020000.dump
#
# The site is unavailable for the few seconds the restore takes.
param([string]$File)

$compose = @('compose', '-f', 'docker-compose.prod.yml')

if (-not $File) {
    docker @compose exec backup sh /scripts/restore.sh
    exit 1
}

docker @compose stop backend
try {
    docker @compose exec backup sh /scripts/restore.sh $File
    $code = $LASTEXITCODE
}
finally {
    # Start the backend again whatever happens, so the site does not stay down
    docker @compose start backend
}
exit $code
