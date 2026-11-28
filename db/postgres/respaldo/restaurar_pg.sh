#!/usr/bin/env bash
# =====================================================================
# MediRed · restauración de PostgreSQL con pg_restore (RNF-05)
#
# Uso (dentro del contenedor postgres, como superusuario):
#   ./restaurar_pg.sh <archivo.dump>                 # restaura en medired_restaurada (prueba)
#   ./restaurar_pg.sh <archivo.dump> medired --reemplazar
#                                                    # reemplaza la base real (escena del video)
# Los roles (rol_*, app_*) son globales del servidor y ya existen; el
# volcado trae los GRANT y las políticas RLS.
# =====================================================================
set -euo pipefail
ARCHIVO="${1:?Indique el archivo .dump}"
DESTINO="${2:-medired_restaurada}"
REEMPLAZAR="${3:-}"
export PGUSER="${PGUSER_RESTAURA:-postgres}"   # superusuario por socket local

[[ -f "$ARCHIVO" ]] || { echo "No existe $ARCHIVO"; exit 1; }
if [[ -f "$ARCHIVO.sha256" ]]; then
  ( cd "$(dirname "$ARCHIVO")" && sha256sum -c "$(basename "$ARCHIVO").sha256" ) \
    || { echo "La suma sha256 no coincide: el archivo está dañado"; exit 1; }
fi

if [[ "$DESTINO" == "medired" && "$REEMPLAZAR" != "--reemplazar" ]]; then
  echo "Para sobrescribir la base medired agregue --reemplazar"; exit 1
fi

INICIO=$(date -Iseconds)
echo "Cerrando conexiones a $DESTINO..."
psql -X -q -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
                           WHERE datname = '$DESTINO' AND pid <> pg_backend_pid()" > /dev/null
dropdb --if-exists "$DESTINO"
createdb "$DESTINO"
psql -X -q -d "$DESTINO" -c "ALTER DATABASE \"$DESTINO\" SET timezone TO 'America/Mexico_City'"

# --single-transaction: si algo falla no queda una base a medias
pg_restore --exit-on-error --single-transaction -d "$DESTINO" "$ARCHIVO"

# Los permisos de base (CONNECT) no viajan en el volcado de -d: se reponen
psql -X -q -d "$DESTINO" -c "REVOKE ALL ON DATABASE \"$DESTINO\" FROM PUBLIC;
  GRANT CONNECT ON DATABASE \"$DESTINO\" TO app_admin, app_recepcion, app_medico, app_respaldo, app_login;"

echo "Verificación de conteos en $DESTINO:"
psql -X -d "$DESTINO" -c "
  SELECT 'paciente' AS tabla, count(*) FROM paciente UNION ALL
  SELECT 'medico', count(*) FROM medico UNION ALL
  SELECT 'cita', count(*) FROM cita UNION ALL
  SELECT 'cobro', count(*) FROM cobro UNION ALL
  SELECT 'usuario', count(*) FROM usuario"

# El volcado se tomó mientras su propia fila decía 'en_proceso': se cierra
ID_ORIGEN=$(basename "$ARCHIVO" .dump | grep -oE '_[0-9]+$' | tr -d '_' || true)
if [[ -n "$ID_ORIGEN" ]]; then
  psql -X -q -d "$DESTINO" -c "UPDATE respaldo_log SET estado = 'ok', archivo = '$(basename "$ARCHIVO")', fin = coalesce(fin, inicio)
                               WHERE id_respaldo = $ID_ORIGEN AND estado = 'en_proceso'"
fi

psql -X -q -d "$DESTINO" -c "INSERT INTO respaldo_log (motor, tipo, estado, archivo, inicio, fin, detalle, ejecutado_por)
  VALUES ('postgres', 'restauracion', 'ok', '$(basename "$ARCHIVO")', '$INICIO', now(),
          'Restaurado en la base $DESTINO', current_user)"
echo "Restauración completa en $DESTINO"
