-- =====================================================================
-- Pruebas automáticas de las reglas de negocio en PostgreSQL.
-- Corre como superusuario sobre una base con 01..04 cargados; todo ocurre
-- dentro de una transacción que se revierte al final (no deja cambios).
--   psql -X -d medired -f db/postgres/pruebas/pruebas_reglas.sql
-- Cada prueba imprime OK o termina con error.
-- =====================================================================
\set ON_ERROR_STOP on
SET client_min_messages = notice;
SET timezone TO 'America/Mexico_City';
BEGIN;

CREATE TEMP TABLE resultados (prueba text, ok boolean);
\o /dev/null

CREATE FUNCTION pg_temp.debe_fallar(p_nombre text, p_sql text, p_patron text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  BEGIN
    EXECUTE p_sql;
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM ~ p_patron OR SQLSTATE = p_patron THEN
      INSERT INTO resultados VALUES (p_nombre, true);
      RAISE NOTICE 'OK   %  -> % (%)', p_nombre, SQLERRM, SQLSTATE;
      RETURN;
    END IF;
    RAISE EXCEPTION 'FALLO % : error inesperado % (%)', p_nombre, SQLERRM, SQLSTATE;
  END;
  RAISE EXCEPTION 'FALLO % : se esperaba un error y no lo hubo', p_nombre;
END $$;

-- Cita base: la próxima cita agendada del médico 1
CREATE TEMP TABLE base AS
SELECT * FROM cita WHERE id_medico = 1 AND estado = 'agendada' ORDER BY inicio LIMIT 1;

-- RN-01: mismo médico, mismo horario, otro paciente
SELECT pg_temp.debe_fallar('RN-01 médico doble reserva',
  format($q$INSERT INTO cita (id_paciente,id_medico,id_consultorio,id_especialidad,inicio,fin)
            VALUES (%s, 1, %s, 1, %L, %L)$q$,
         (SELECT (id_paciente % 100) + 1 FROM base), (SELECT id_consultorio FROM base),
         (SELECT inicio + interval '10 min' FROM base), (SELECT fin + interval '10 min' FROM base)),
  '23P01');

-- RN-02: mismo paciente, misma hora, con otro médico que está libre a esa hora
--        (médicos 11 y 13 atienden ambos L-V de 15 a 20)
SELECT pg_temp.debe_fallar('RN-02 paciente en dos citas',
  $q$WITH c AS (SELECT * FROM cita c11
                 WHERE c11.id_medico = 11 AND c11.estado IN ('agendada','confirmada')
                   AND NOT EXISTS (SELECT 1 FROM cita c13 WHERE c13.id_medico = 13
                                      AND c13.estado IN ('agendada','confirmada','atendida')
                                      AND c13.periodo && c11.periodo)
                 ORDER BY inicio LIMIT 1)
     INSERT INTO cita (id_paciente,id_medico,id_consultorio,id_especialidad,inicio,fin)
     SELECT c.id_paciente, 13, 5, 2, c.inicio, c.fin FROM c$q$,
  'cita_sin_choque_paciente');

-- RN-03: fuera del horario (médico 1 a las 22:00)
SELECT pg_temp.debe_fallar('RN-03 fuera de horario',
  $q$INSERT INTO cita (id_paciente,id_medico,id_consultorio,id_especialidad,inicio,fin)
     VALUES (1, 1, 1, 1, '2026-12-08 22:00', '2026-12-08 22:30')$q$, '^RN-03');

-- RN-03: consultorio equivocado
SELECT pg_temp.debe_fallar('RN-03 otro consultorio',
  $q$INSERT INTO cita (id_paciente,id_medico,id_consultorio,id_especialidad,inicio,fin)
     VALUES (1, 1, 4, 1, '2026-12-08 09:00', '2026-12-08 09:30')$q$, '^RN-03');

-- Especialidad que el médico no tiene
SELECT pg_temp.debe_fallar('FK médico-especialidad',
  $q$INSERT INTO cita (id_paciente,id_medico,id_consultorio,id_especialidad,inicio,fin)
     VALUES (1, 1, 1, 2, '2026-12-08 09:00', '2026-12-08 09:30')$q$, '23503');

-- RN-04: crear directamente como atendida
SELECT pg_temp.debe_fallar('RN-04 alta como atendida',
  $q$INSERT INTO cita (id_paciente,id_medico,id_consultorio,id_especialidad,inicio,fin,estado)
     VALUES (1, 1, 1, 1, '2026-12-08 09:00', '2026-12-08 09:30', 'atendida')$q$, '^RN-04');

-- RN-04: agendada -> atendida (se salta confirmada)
SELECT pg_temp.debe_fallar('RN-04 transición inválida',
  format('UPDATE cita SET estado = %L WHERE id_cita = %s', 'atendida', (SELECT id_cita FROM base)), '^RN-04');

-- RN-04: modificar una cita cerrada
SELECT pg_temp.debe_fallar('RN-04 cita cerrada',
  $q$UPDATE cita SET motivo = 'x' WHERE id_cita = (SELECT min(id_cita) FROM cita WHERE estado = 'atendida')$q$, '^RN-04');

-- RN-04: atender una cita de un día futuro
SELECT pg_temp.debe_fallar('RN-04 atender en el futuro',
  $q$UPDATE cita SET estado = 'atendida' WHERE id_cita = (SELECT id_cita FROM cita WHERE estado = 'confirmada' AND inicio > now() + interval '2 days' ORDER BY inicio LIMIT 1)$q$,
  '^RN-04');

-- RN-05: cobrar cita no atendida
SELECT pg_temp.debe_fallar('RN-05 cobro de cita no atendida',
  format('SELECT sp_registrar_cobro(%s, 500, %L, 2)', (SELECT id_cita FROM base), 'efectivo'), '^RN-05');

-- RN-05: cobrar dos veces
SELECT pg_temp.debe_fallar('RN-05 doble cobro',
  $q$SELECT sp_registrar_cobro((SELECT min(id_cita) FROM cobro), 500, 'efectivo', 2)$q$, '^RN-05');

-- RN-05: INSERT directo de cobro sobre cita cancelada (trigger)
SELECT pg_temp.debe_fallar('RN-05 trigger de cobro',
  $q$INSERT INTO cobro (id_cita, monto, metodo_pago, registrado_por)
     VALUES ((SELECT min(id_cita) FROM cita WHERE estado = 'cancelada'), 100, 'efectivo', 2)$q$, '^RN-05');

-- RNF-01: error simulado después del INSERT -> no queda el cobro
DO $$
DECLARE v_cita integer; v_antes bigint; v_despues bigint;
BEGIN
  SELECT c.id_cita INTO v_cita FROM cita c
   WHERE c.estado = 'atendida' AND NOT EXISTS (SELECT 1 FROM cobro b WHERE b.id_cita = c.id_cita) LIMIT 1;
  SELECT count(*) INTO v_antes FROM cobro;
  BEGIN
    PERFORM sp_registrar_cobro(v_cita, 700, 'tarjeta', 2, true);
  EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'Error capturado: %', SQLERRM;
  END;
  SELECT count(*) INTO v_despues FROM cobro;
  IF v_antes <> v_despues THEN RAISE EXCEPTION 'FALLO RNF-01: quedó un cobro a medias'; END IF;
  INSERT INTO resultados VALUES ('RNF-01 rollback de cobro', true);
  RAISE NOTICE 'OK   RNF-01 rollback de cobro (cobros antes %, después %)', v_antes, v_despues;
END $$;

-- Camino feliz: confirmar, versión optimista y cobro correcto
DO $$
DECLARE v_id integer; v_ver integer; v_cita integer; v_cobro integer;
BEGIN
  SELECT id_cita, version INTO v_id, v_ver FROM base;
  UPDATE cita SET estado = 'confirmada' WHERE id_cita = v_id AND version = v_ver;
  IF NOT FOUND THEN RAISE EXCEPTION 'FALLO confirmar'; END IF;
  UPDATE cita SET motivo = 'otro' WHERE id_cita = v_id AND version = v_ver;   -- versión vieja
  IF FOUND THEN RAISE EXCEPTION 'FALLO control optimista'; END IF;
  SELECT c.id_cita INTO v_cita FROM cita c
   WHERE c.estado = 'atendida' AND NOT EXISTS (SELECT 1 FROM cobro b WHERE b.id_cita = c.id_cita) LIMIT 1;
  v_cobro := sp_registrar_cobro(v_cita, 650, 'transferencia', 2);
  INSERT INTO resultados VALUES ('Camino feliz', true);
  RAISE NOTICE 'OK   camino feliz: cita % confirmada, versión optimista, cobro %', v_id, v_cobro;
END $$;

-- Cancelar libera el horario (RN-04): se puede volver a agendar
DO $$
DECLARE b record; v_nueva integer;
BEGIN
  SELECT * INTO b FROM cita WHERE estado = 'agendada' AND id_medico = 2 ORDER BY inicio LIMIT 1;
  UPDATE cita SET estado = 'cancelada' WHERE id_cita = b.id_cita;
  INSERT INTO cita (id_paciente, id_medico, id_consultorio, id_especialidad, inicio, fin)
  VALUES ((b.id_paciente % 100) + 1, b.id_medico, b.id_consultorio, b.id_especialidad, b.inicio, b.fin)
  RETURNING id_cita INTO v_nueva;
  INSERT INTO resultados VALUES ('Cancelar libera horario', true);
  RAISE NOTICE 'OK   cancelar libera el horario (nueva cita %)', v_nueva;
END $$;

-- Horario encimado de un médico
SELECT pg_temp.debe_fallar('Horario médico encimado',
  $q$INSERT INTO horario_atencion (id_medico, id_consultorio, dia_semana, hora_inicio, hora_fin)
     VALUES (1, 12, 1, '10:00', '12:00')$q$, '23P01');

-- usuario médico sin id_medico
SELECT pg_temp.debe_fallar('usuario médico sin id_medico',
  $q$INSERT INTO usuario (username, password_hash, rol) VALUES ('dr.x', '$2a$10$x', 'medico')$q$, '23514');

\o
SELECT count(*) AS pruebas_ok FROM resultados WHERE ok;
ROLLBACK;
