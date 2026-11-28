#!/usr/bin/env bash
# =====================================================================
# MediRed · respaldo de MongoDB con mongodump               (RNF-05)
#
# - Volcado consistente en caliente: --oplog captura las escrituras que
#   ocurren mientras corre el respaldo (requiere replica set).
# - Un solo archivo comprimido: --archive --gzip.
# - Usuario de mínimo privilegio app_respaldo (roles backup/restore).
# - Retención: 7 diarios + 4 semanales (domingo).
# - Copia fuera del servidor con rclone si RCLONE_DESTINO está definido.
# - Verificación: lista el contenido del archivo con mongorestore --dryRun.
#
# Variables:
#   MONGO_HOST (default localhost:27017)   MONGO_TLS_CA (ruta a ca.pem)
#   MONGO_APP_RESPALDO_PASSWORD            BACKUP_DIR (default /backups/mongo)
#   RCLONE_DESTINO (ej. gdrive:medired/mongo, opcional)
# Cron sugerido (contenedor backup):  15 3 * * *  /scripts/respaldo_mongo.sh
# Salida: última línea en JSON para que RespaldoService la registre en respaldo_log.
# =====================================================================
set -euo pipefail
HOST="${MONGO_HOST:-localhost:27017}"
DIR="${BACKUP_DIR:-/backups/mongo}"
: "${MONGO_APP_RESPALDO_PASSWORD:?Falta MONGO_APP_RESPALDO_PASSWORD}"
mkdir -p "$DIR/diarios" "$DIR/semanales"

TLS_ARGS=()
if [ -n "${MONGO_TLS_CA:-}" ]; then TLS_ARGS=(--ssl --sslCAFile="$MONGO_TLS_CA"); fi

SELLO="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVO="$DIR/diarios/medired_${SELLO}.archive.gz"
INICIO=$(date +%s)

# la contraseña va por archivo de configuración temporal, no en la línea de comandos (ps)
CONF="$(mktemp)"; trap 'rm -f "$CONF"' EXIT
printf 'password: "%s"\n' "$MONGO_APP_RESPALDO_PASSWORD" > "$CONF"

mongodump --host="$HOST" "${TLS_ARGS[@]}" \
  --username=app_respaldo --authenticationDatabase=medired --config="$CONF" \
  --oplog --gzip --archive="$ARCHIVO" --quiet

TAMANO=$(stat -c %s "$ARCHIVO")
SHA=$(sha256sum "$ARCHIVO" | cut -d' ' -f1)
echo "$SHA  $(basename "$ARCHIVO")" > "$ARCHIVO.sha256"

# verificación: el archivo se puede leer y trae las 5 colecciones
COLECCIONES=$(mongorestore --host="$HOST" "${TLS_ARGS[@]}" --username=app_respaldo --authenticationDatabase=medired \
  --config="$CONF" --gzip --archive="$ARCHIVO" --dryRun --verbose --nsInclude='medired.*' 2>&1 \
  | grep -oE 'medired\.(expedientes|consultas|medicos_red|referencias|auditoria)' | sort -u | wc -l)
[ "$COLECCIONES" -ge 5 ] || { echo "ERROR: el respaldo no contiene las 5 colecciones" >&2; exit 1; }

# copia semanal (domingo) y retención
if [ "$(date -u +%u)" = "7" ]; then cp "$ARCHIVO" "$ARCHIVO.sha256" "$DIR/semanales/"; fi
ls -1t "$DIR"/diarios/*.archive.gz 2>/dev/null | tail -n +8 | while read -r f; do rm -f "$f" "$f.sha256"; done || true
ls -1t "$DIR"/semanales/*.archive.gz 2>/dev/null | tail -n +5 | while read -r f; do rm -f "$f" "$f.sha256"; done || true

# copia remota (fuera de la VM)
REMOTO="no"
if [ -n "${RCLONE_DESTINO:-}" ]; then
  rclone copy "$ARCHIVO" "$RCLONE_DESTINO/diarios/" && rclone copy "$ARCHIVO.sha256" "$RCLONE_DESTINO/diarios/" && REMOTO="si"
fi

printf '{"motor":"mongodb","archivo":"%s","bytes":%s,"sha256":"%s","segundos":%s,"copia_remota":"%s","estado":"ok"}\n' \
  "$(basename "$ARCHIVO")" "$TAMANO" "$SHA" "$(( $(date +%s) - INICIO ))" "$REMOTO"
