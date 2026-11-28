#!/usr/bin/env bash
# =====================================================================
# MediRed · restauración de MongoDB con mongorestore        (RNF-05)
#
# Uso:  db/mongo/respaldo/restaurar_mongo.sh <archivo.archive.gz> [--solo-medired]
#
# - Verifica el sha256 antes de restaurar.
# - Modo por defecto (recuperación ante desastre): restaura TODO el volcado
#   con --drop y reaplica el oplog capturado durante el respaldo
#   (--oplogReplay), así el estado es consistente al instante en que terminó
#   mongodump. Incluye usuarios y roles tal como estaban en el respaldo.
# - --solo-medired: restaura solo las colecciones de medired (--nsInclude).
#   mongorestore no permite --oplogReplay con filtros, así que este modo no
#   reaplica el oplog; sirve para recuperar datos borrados por error.
# Variables: MONGO_HOST, MONGO_TLS_CA, MONGO_APP_RESPALDO_PASSWORD
# =====================================================================
set -euo pipefail
ARCHIVO="${1:?Indica el archivo .archive.gz a restaurar}"
HOST="${MONGO_HOST:-localhost:27017}"
: "${MONGO_APP_RESPALDO_PASSWORD:?Falta MONGO_APP_RESPALDO_PASSWORD}"
MODO=(--oplogReplay)
[ "${2:-}" = "--solo-medired" ] && MODO=(--nsInclude='medired.*')

if [ -f "$ARCHIVO.sha256" ]; then
  (cd "$(dirname "$ARCHIVO")" && sha256sum -c "$(basename "$ARCHIVO").sha256" --quiet) \
    || { echo "ERROR: el sha256 no coincide; archivo dañado" >&2; exit 1; }
fi

TLS_ARGS=()
if [ -n "${MONGO_TLS_CA:-}" ]; then TLS_ARGS=(--ssl --sslCAFile="$MONGO_TLS_CA"); fi
CONF="$(mktemp)"; trap 'rm -f "$CONF"' EXIT
printf 'password: "%s"\n' "$MONGO_APP_RESPALDO_PASSWORD" > "$CONF"

mongorestore --host="$HOST" "${TLS_ARGS[@]}" \
  --username=app_respaldo --authenticationDatabase=medired --config="$CONF" \
  --gzip --archive="$ARCHIVO" "${MODO[@]}" --drop --stopOnError --quiet

echo "Restauración terminada desde $(basename "$ARCHIVO")"
