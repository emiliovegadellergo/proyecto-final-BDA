#!/usr/bin/env bash
# =====================================================================
# Demostración de concurrencia en PostgreSQL (RNF-02, escena del video)
#   1) Dos recepcionistas agendan el MISMO hueco al mismo tiempo:
#      gana una; la otra recibe SQLSTATE 23P01 (cita_sin_choque_medico).
#   2) Dos recepcionistas cobran la MISMA cita al mismo tiempo:
#      la segunda espera el bloqueo FOR UPDATE y luego recibe RN-05.
#   3) Control optimista: dos médicos/recepcionistas actualizan con la
#      misma version; el segundo UPDATE afecta 0 filas.
# Requiere: PGHOST, PGPORT (opcional), PGDATABASE=medired,
#           PG_APP_LOGIN_PASSWORD, PG_APP_RECEPCION_PASSWORD,
#           MEDIRED_DEMO_PASSWORD (contraseña de recepcion1/recepcion2).
# Para conexión remota con SSL agregue PGSSLMODE=require.
# =====================================================================
set -u
: "${PGDATABASE:=medired}"; export PGDATABASE
DEMO_PW="${MEDIRED_DEMO_PASSWORD:-MediRed2026!}"

token() {  # token de sesión para un usuario de la app
  PGPASSWORD="$PG_APP_LOGIN_PASSWORD" psql -X -At -U app_login \
    -c "SELECT token FROM fn_autenticar('$1', '$DEMO_PW')"
}

# Primer hueco libre del médico 1 en un día hábil de la próxima semana
FECHA=$( \
  PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion \
  -c "SELECT (current_date + ((9 - extract(isodow FROM current_date)::int) % 7 + 1))")
TOK1=$(token recepcion1); TOK2=$(token recepcion2)
HUECO=$(PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion \
  -c "SELECT id_consultorio || '|' || inicio || '|' || fin FROM fn_huecos_libres(1, DATE '$FECHA') LIMIT 1")
IFS='|' read -r CONS INI FIN <<< "$HUECO"
echo "== 1) Dos recepcionistas agendan médico 1, consultorio $CONS, $INI"

agendar() {  # $1 token, $2 paciente, $3 etiqueta
  PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion <<SQL 2>&1 | sed "s/^/[$3] /"
SELECT fn_abrir_sesion('$1') \gset
BEGIN;
INSERT INTO cita (id_paciente, id_medico, id_consultorio, id_especialidad, inicio, fin, motivo)
VALUES ($2, 1, $CONS, 1, '$INI', '$FIN', 'Demo concurrencia') RETURNING 'insertó cita ' || id_cita;
SELECT pg_sleep(2);   -- la otra recepcionista intenta mientras esta transacción sigue abierta
COMMIT;
SQL
}
agendar "$TOK1" 11 recepcion1 &
sleep 0.5
agendar "$TOK2" 12 recepcion2 &
wait
echo

echo "== 2) Dos recepcionistas cobran la misma cita atendida"
CITA=$(PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion \
  -c "SELECT c.id_cita FROM cita c WHERE c.estado = 'atendida' AND NOT EXISTS (SELECT 1 FROM cobro b WHERE b.id_cita = c.id_cita) ORDER BY 1 LIMIT 1")
cobrar() {
  PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion <<SQL 2>&1 | sed "s/^/[$2] /"
SELECT fn_abrir_sesion('$1') \gset
BEGIN;
SELECT 'cobro registrado ' || sp_registrar_cobro($CITA, 500, 'efectivo');
SELECT pg_sleep(2);
COMMIT;
SQL
}
echo "Cita a cobrar: $CITA"
cobrar "$TOK1" recepcion1 &
sleep 0.5
cobrar "$TOK2" recepcion2 &
wait
echo

echo "== 3) Control optimista sobre la versión de la cita"
CV=$(PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion \
  -c "SELECT id_cita || '|' || version FROM cita WHERE estado = 'agendada' ORDER BY inicio DESC LIMIT 1")
IFS='|' read -r ID VER <<< "$CV"
echo "Ambas leyeron la cita $ID con version $VER"
for who in recepcion1 recepcion2; do
  PGPASSWORD="$PG_APP_RECEPCION_PASSWORD" psql -X -At -U app_recepcion \
    -c "UPDATE cita SET motivo = 'Editado por $who' WHERE id_cita = $ID AND version = $VER" 2>&1 | sed "s/^/[$who] /"
done
echo "(UPDATE 1 = ganó; UPDATE 0 = la app debe avisar 'la cita cambió, recargue')"
