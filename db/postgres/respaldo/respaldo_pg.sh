#!/usr/bin/env bash
# =====================================================================
# MediRed · respaldo de PostgreSQL con pg_dump (RNF-05)
#
# Lo ejecuta el contenedor "backup" por cron (diario 03:00) o a petición
# de la app (fila 'solicitado' en respaldo_log -> ID_SOLICITUD).
#
# Variables:
#   PGHOST, PGPORT, PGDATABASE (medired), PGSSLMODE (require)
#   PGUSER=app_respaldo, PGPASSWORD=<PG_APP_RESPALDO_PASSWORD>
#   DIR_RESPALDOS   carpeta local (default /respaldos/postgres)
#   RCLONE_DESTINO  opcional, p. ej. "gdrive:medired-respaldos/postgres"
#   TIPO            programado | manual (default programado)
#   ID_SOLICITUD    opcional: id_respaldo 'solicitado' que este run atiende
#   RETENER_DIARIOS (7)  RETENER_SEMANALES (4)
#
# pg_dump toma una foto consistente (transacción REPEATABLE READ) sin
# bloquear a los usuarios: la clínica puede seguir agendando.
# =====================================================================
set -Eeuo pipefail

: "${PGDATABASE:=medired}" "${PGUSER:=app_respaldo}" "${PGSSLMODE:=prefer}"
export PGDATABASE PGUSER PGSSLMODE
DIR="${DIR_RESPALDOS:-/respaldos/postgres}"
TIPO="${TIPO:-programado}"
RETENER_DIARIOS="${RETENER_DIARIOS:-7}"
RETENER_SEMANALES="${RETENER_SEMANALES:-4}"
mkdir -p "$DIR/diarios" "$DIR/semanales"


sql() { psql -X -q -At -v ON_ERROR_STOP=1 -c "$1"; }

# 1) Registrar inicio en la bitácora
if [[ -n "${ID_SOLICITUD:-}" ]]; then
  ID=$(sql "UPDATE respaldo_log SET estado = 'en_proceso', inicio = now(), tipo = 'manual'
             WHERE id_respaldo = ${ID_SOLICITUD} AND estado = 'solicitado' RETURNING id_respaldo")
  [[ -z "$ID" ]] && { echo "La solicitud $ID_SOLICITUD no existe o ya se atendió"; exit 1; }
else
  ID=$(sql "INSERT INTO respaldo_log (motor, tipo, estado, inicio)
            VALUES ('postgres', '$TIPO', 'en_proceso', now()) RETURNING id_respaldo")
fi

SELLO=$(date +%Y%m%d_%H%M%S)
ARCHIVO="medired_pg_${SELLO}_${ID}.dump"
RUTA="$DIR/diarios/$ARCHIVO"

fallo() {
  local msg="$1"
  echo "ERROR: $msg" >&2
  psql -X -q -At -v msg="$msg" <<SQL || true
UPDATE respaldo_log SET estado = 'error', fin = now(), detalle = left(:'msg', 2000) WHERE id_respaldo = $ID;
SQL
  rm -f "$RUTA"
  exit 1
}
trap 'fallo "falló en la línea $LINENO"' ERR

# 2) Volcado en formato personalizado (-Fc): comprimido y permite
#    restaurar tablas sueltas o en paralelo con pg_restore
pg_dump -Fc -Z 6 --no-password -f "$RUTA" || fallo "pg_dump terminó con error"

# 3) Verificar que el archivo se pueda leer
pg_restore --list "$RUTA" > /dev/null || fallo "el archivo no es un respaldo válido"
TAM=$(stat -c %s "$RUTA")
SHA=$(sha256sum "$RUTA" | cut -d' ' -f1)
echo "$SHA  $ARCHIVO" > "$RUTA.sha256"

# 4) Semanal: el domingo se guarda una copia aparte
if [[ "$(date +%u)" == "7" ]]; then
  cp "$RUTA" "$RUTA.sha256" "$DIR/semanales/"
fi

# 5) Copia fuera del servidor (si se configuró rclone)
DESTINO="local:$DIR"
if [[ -n "${RCLONE_DESTINO:-}" ]]; then
  rclone copy "$DIR" "$RCLONE_DESTINO" --include "*.dump" --include "*.sha256" \
    || fallo "no se pudo copiar a $RCLONE_DESTINO"
  DESTINO="$RCLONE_DESTINO"
fi

# 6) Retención: 7 diarios y 4 semanales (local; el remoto usa la misma estructura)
podar() {  # $1 carpeta, $2 cuántos conservar (los más recientes)
  find "$1" -maxdepth 1 -name '*.dump' -printf '%T@ %p\n' | sort -rn | tail -n +$(($2 + 1)) \
    | cut -d' ' -f2- | while read -r f; do rm -f "$f" "$f.sha256"; done
}
podar "$DIR/diarios" "$RETENER_DIARIOS"
podar "$DIR/semanales" "$RETENER_SEMANALES"
if [[ -n "${RCLONE_DESTINO:-}" ]]; then
  rclone sync "$DIR" "$RCLONE_DESTINO" --include "*.dump" --include "*.sha256" || true
fi

# 7) Cerrar la bitácora
trap - ERR
sql "UPDATE respaldo_log SET estado = 'ok', fin = now(), archivo = '$ARCHIVO', tamano_bytes = $TAM,
       destino = '$DESTINO', detalle = 'sha256 $SHA'
     WHERE id_respaldo = $ID" > /dev/null
echo "Respaldo $ID listo: $RUTA ($TAM bytes) -> $DESTINO"
