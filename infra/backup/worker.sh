#!/usr/bin/env bash
# Proceso principal del contenedor de respaldo.
#  1. Programa: todos los días a las $BACKUP_HORA respalda ambas bases
#     (equivale a la línea de cron "0 3 * * *").
#  2. Cola: cada 30 s atiende las solicitudes 'solicitado' que deja el botón
#     "Respaldar ahora" de la app en respaldo_log.
set -uo pipefail
HORA="${BACKUP_HORA:-03:00}"
ULTIMO=""
echo "Servicio de respaldo iniciado. Respaldo diario a las $HORA ($TZ)."

while true; do
  touch /tmp/worker_vivo
  HOY="$(date +%F)"
  if [[ "$(date +%H:%M)" == "$HORA" && "$ULTIMO" != "$HOY" ]]; then
    ULTIMO="$HOY"
    backup.sh postgres programado
    backup.sh mongo programado
  fi

  # FOR UPDATE SKIP LOCKED: si hubiera dos workers, cada solicitud la toma uno solo.
  PENDIENTES=$(psql -X -q -t -A -F' ' -c "
      UPDATE respaldo_log SET estado = 'en_proceso'
       WHERE id_respaldo IN (SELECT id_respaldo FROM respaldo_log WHERE estado = 'solicitado'
                              ORDER BY id_respaldo FOR UPDATE SKIP LOCKED)
      RETURNING id_respaldo, motor" 2>/dev/null)
  while read -r id motor; do
    [[ -z "${id:-}" ]] && continue
    if [[ "$motor" == "ambos" ]]; then
      backup.sh postgres manual "$id"; backup.sh mongo manual
    else
      backup.sh "$motor" manual "$id"
    fi
  done <<< "$PENDIENTES"
  sleep 30
done
