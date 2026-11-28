#!/usr/bin/env bash
# Respaldo de una base de MediRed.
#   backup.sh postgres|mongo [tipo] [id_respaldo]
# tipo: programado | manual. Si se da id_respaldo, actualiza esa fila de
# respaldo_log (solicitud hecha desde la app); si no, crea una nueva.
#
# - PostgreSQL: pg_dump -Fc (formato custom, comprimido, restaurable por tabla)
#   con el usuario app_respaldo (solo lectura + BYPASSRLS).
# - MongoDB: mongodump --oplog --gzip --archive con el usuario app_respaldo
#   (rol backup). --oplog da una foto consistente aunque haya escrituras.
# - Copia remota con rclone a $RCLONE_REMOTE (Google Drive, S3...).
# - Retención: diarios $RETENCION_DIARIOS días; los del domingo se copian a
#   semanal/ y se guardan $RETENCION_SEMANALES semanas.
set -uo pipefail

MOTOR="${1:?motor: postgres|mongo}"
TIPO="${2:-programado}"
ID="${3:-}"
FECHA="$(date +%Y%m%d_%H%M%S)"
DIR="/backups/diario"
mkdir -p "$DIR" /backups/semanal

sql() { psql -X -q -t -A -v ON_ERROR_STOP=1 -c "$1"; }
log() { echo "[$(date '+%F %T')] [$MOTOR] $*"; }

if [[ -z "$ID" ]]; then
  ID=$(sql "INSERT INTO respaldo_log (motor, tipo, estado, inicio, ejecutado_por)
            VALUES ('$MOTOR', '$TIPO', 'en_proceso', now(), 'backup-cron') RETURNING id_respaldo")
else
  sql "UPDATE respaldo_log SET estado='en_proceso', inicio=now() WHERE id_respaldo=$ID" >/dev/null
fi
ID="${ID//[^0-9]/}"
log "inicia respaldo id=$ID tipo=$TIPO"

case "$MOTOR" in
  postgres)
    ARCHIVO="$DIR/medired_pg_${FECHA}.dump"
    pg_dump -Fc -Z 6 --no-owner -f "$ARCHIVO" 2>/tmp/err_$ID
    RC=$? ;;
  mongo)
    ARCHIVO="$DIR/medired_mongo_${FECHA}.archive.gz"
    mongodump --uri "$MONGO_URI" --oplog --gzip --archive="$ARCHIVO" --quiet 2>/tmp/err_$ID
    RC=$? ;;
  *) echo "motor inválido"; exit 2 ;;
esac

DETALLE=""
DESTINO="local"
if [[ $RC -eq 0 ]]; then
  if [[ "$(date +%u)" == "7" ]]; then cp "$ARCHIVO" /backups/semanal/; fi
  if [[ -n "${RCLONE_REMOTE:-}" ]]; then
    if rclone copy "$DIR/$(basename "$ARCHIVO")" "$RCLONE_REMOTE/diario/" 2>>/tmp/err_$ID; then
      DESTINO="$RCLONE_REMOTE"
      [[ "$(date +%u)" == "7" ]] && rclone copy "$ARCHIVO" "$RCLONE_REMOTE/semanal/" 2>>/tmp/err_$ID
    else
      DETALLE="respaldo local OK, falló la copia remota: $(tail -c 300 /tmp/err_$ID)"
    fi
  else
    DETALLE="RCLONE_REMOTE no configurado: solo copia local"
  fi
  TAM=$(stat -c %s "$ARCHIVO")
  sql "UPDATE respaldo_log SET estado='ok', fin=now(), archivo='$(basename "$ARCHIVO")',
         tamano_bytes=$TAM, destino='${DESTINO//\'/}', detalle=NULLIF('${DETALLE//\'/}', '')
       WHERE id_respaldo=$ID" >/dev/null
  log "OK $ARCHIVO ($TAM bytes) destino=$DESTINO"
else
  ERR="$(tail -c 500 /tmp/err_$ID | tr "'" '"')"
  sql "UPDATE respaldo_log SET estado='error', fin=now(), detalle='$ERR' WHERE id_respaldo=$ID" >/dev/null
  log "ERROR: $ERR"
  rm -f "$ARCHIVO"
fi
rm -f /tmp/err_$ID

# Retención local y remota.
find /backups/diario -type f -mtime +"${RETENCION_DIARIOS:-7}" -delete
find /backups/semanal -type f -mtime +"$(( ${RETENCION_SEMANALES:-4} * 7 ))" -delete
if [[ -n "${RCLONE_REMOTE:-}" ]]; then
  rclone delete --min-age "${RETENCION_DIARIOS:-7}d" "$RCLONE_REMOTE/diario/" 2>/dev/null || true
  rclone delete --min-age "$(( ${RETENCION_SEMANALES:-4} * 7 ))d" "$RCLONE_REMOTE/semanal/" 2>/dev/null || true
fi
exit $RC
