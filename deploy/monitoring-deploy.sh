#!/usr/bin/env bash
# monitoring-deploy - rolt een nieuwe versie van de monitoring server uit op rocky1.
#
# Wordt gestart door de GitHub Actions runner (gebruiker ghrunner) via sudo.
# Installeren (eenmalig, als root):
#   install -o root -g root -m 755 deploy/monitoring-deploy.sh /usr/local/sbin/monitoring-deploy
#
# Gebruik: monitoring-deploy <map-met-de-repo> [commit-sha]
#
# Stappen: back-up maken, nieuwe code kopieren, dependencies, service herstarten,
# healthcheck. Mislukt de healthcheck, dan wordt de back-up teruggezet (rollback).
set -euo pipefail

SRC="${1:?gebruik: monitoring-deploy <repo-map> [sha]}/server"
SHA="${2:-onbekend}"
DEST=/opt/monitoring
BACKUP_ROOT=/opt/monitoring-backups
HEALTH_URL=https://192.168.88.246:5000/api/health
CA=/etc/monitoring/ca.crt
STAMP=$(date +%Y%m%d-%H%M%S)

log() { echo "[deploy $(date +%H:%M:%S)] $*"; }

[ -f "$SRC/app.py" ] || { log "FOUT: $SRC/app.py niet gevonden"; exit 1; }

log "Commit $SHA uitrollen naar $DEST"
mkdir -p "$BACKUP_ROOT"
cp -a "$DEST" "$BACKUP_ROOT/monitoring-$STAMP"
log "Back-up gemaakt: $BACKUP_ROOT/monitoring-$STAMP"
# Alleen de laatste 5 back-ups bewaren
ls -1dt "$BACKUP_ROOT"/monitoring-* | tail -n +6 | xargs -r rm -rf

rsync -a --delete --exclude logs/ --exclude __pycache__/ "$SRC/" "$DEST/"
echo "$SHA" > "$DEST/VERSION"
log "Code gekopieerd"

python3 -m pip install --quiet -r "$DEST/requirements.txt"
log "Dependencies bijgewerkt"

systemctl restart monitoring
log "Service monitoring herstart, healthcheck..."

for i in $(seq 1 15); do
  if curl -fsS --cacert "$CA" "$HEALTH_URL"; then
    echo
    log "Healthcheck OK, deploy van $SHA geslaagd"
    exit 0
  fi
  sleep 2
done

log "Healthcheck MISLUKT, rollback naar $BACKUP_ROOT/monitoring-$STAMP"
rsync -a --delete "$BACKUP_ROOT/monitoring-$STAMP/" "$DEST/"
systemctl restart monitoring
exit 1
