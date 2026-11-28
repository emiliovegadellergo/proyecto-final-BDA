#!/usr/bin/env bash
# Restaura un respaldo de MediRed. Se corre en el servidor (Mac o VM), en infra/:
#
#   ./restaurar.sh listar
#   ./restaurar.sh postgres medired_pg_20261201_030000.dump
#   ./restaurar.sh mongo    medired_mongo_20261201_030000.archive.gz
#   (agrega --si al final para no preguntar)
#
# El archivo sale del volumen de respaldos (o se baja de $RCLONE_REMOTE) y se
# pasa por una tubería al contenedor de la base, donde se restaura con el
# superusuario por socket local: el superusuario nunca entra por red y sus
# credenciales no viven en el contenedor de respaldo.
set -euo pipefail
cd "$(dirname "$0")"
set -a; source .env; set +a

MOTOR="${1:?uso: restaurar.sh listar | postgres <archivo> | mongo <archivo>}"
if [[ "$MOTOR" == "listar" ]]; then
  docker compose exec -T backup sh -c 'ls -lh /backups/diario /backups/semanal'
  exit 0
fi
ARCHIVO="${2:?falta el nombre del archivo}"

RUTA=$(docker compose exec -T backup sh -c "find /backups -name '$ARCHIVO' | head -1" </dev/null)
if [[ -z "$RUTA" ]]; then
  echo "No está local; bajando de ${RCLONE_REMOTE:?no hay copia local ni RCLONE_REMOTE}"
  docker compose exec -T backup sh -c "mkdir -p /backups/restaurar && \
    (rclone copy '$RCLONE_REMOTE/diario/$ARCHIVO' /backups/restaurar/ || \
     rclone copy '$RCLONE_REMOTE/semanal/$ARCHIVO' /backups/restaurar/)" </dev/null
  RUTA="/backups/restaurar/$ARCHIVO"
fi

if [[ "${3:-}" != "--si" ]]; then
  read -r -p "Esto REEMPLAZA los datos actuales de $MOTOR con $ARCHIVO. ¿Continuar? (si/no) " ok
  [[ "$ok" == "si" ]] || exit 1
fi

case "$MOTOR" in
  postgres)
    # --clean --if-exists borra y recrea cada objeto; --single-transaction: todo o nada.
    docker compose exec -T backup cat "$RUTA" | \
      docker compose exec -T -u postgres postgres \
        pg_restore --clean --if-exists --single-transaction -d medired ;;
  mongo)
    docker compose exec -T backup cat "$RUTA" | \
      docker compose exec -T mongo mongorestore --quiet \
        --uri "mongodb://${MONGO_ROOT_USER:-root}:${MONGO_ROOT_PASSWORD}@localhost:27017/?authSource=admin&tls=true&tlsCAFile=/etc/mongo/secrets/ca.pem&directConnection=true" \
        --gzip --archive --drop --nsInclude 'medired.*' ;;
  *) echo "motor inválido: $MOTOR"; exit 2 ;;
esac

docker compose exec -T -u postgres postgres psql -q -d medired </dev/null -c \
  "INSERT INTO respaldo_log (motor, tipo, estado, archivo, inicio, fin, ejecutado_por, detalle)
   VALUES ('$MOTOR', 'restauracion', 'ok', '$ARCHIVO', now(), now(), 'restaurar.sh', 'restauración manual')"
echo "Restauración de $MOTOR terminada."
