-- =====================================================================
-- MediRed · 02_objetos.sql
-- Índices, triggers con las reglas de negocio, vistas y la función
-- transaccional sp_registrar_cobro.
-- =====================================================================

\set ON_ERROR_STOP on
SET client_min_messages = warning;

-- ---------------------------------------------------------------------
-- 1. Índices (justificación y EXPLAIN ANALYZE en docs/evidencia/)
-- ---------------------------------------------------------------------
-- Agenda de un médico por rango de fechas (v_agenda_dia, RF-05)
CREATE INDEX ix_cita_medico_inicio   ON cita (id_medico, inicio);
-- Historial de citas de un paciente (RF-08 / expediente)
CREATE INDEX ix_cita_paciente_inicio ON cita (id_paciente, inicio);
-- Reporte de citas por especialidad y periodo (RF-12)
CREATE INDEX ix_cita_especialidad_inicio ON cita (id_especialidad, inicio);
-- Ingresos por periodo (v_ingresos_periodo, RF-12). Índice de expresión
-- sobre la fecha local (la misma expresión que agrupa la vista) para que
-- "WHERE fecha BETWEEN ..." lo use; INCLUDE permite un index-only scan.
CREATE INDEX ix_cobro_fecha ON cobro (((fecha AT TIME ZONE 'America/Mexico_City')::date))
  INCLUDE (monto, metodo_pago);
-- Búsqueda de pacientes por apellidos y nombre, sin importar mayúsculas,
-- con LIKE 'prefijo%'  -> lower(apellidos) LIKE lower('gar') || '%'
CREATE INDEX ix_paciente_apellidos_nombre
  ON paciente (lower(apellidos) text_pattern_ops, lower(nombre) text_pattern_ops);
-- Búsqueda de médicos por especialidad (la PK cubre id_medico primero)
CREATE INDEX ix_medico_especialidad_esp ON medico_especialidad (id_especialidad);
-- Llaves foráneas usadas en joins frecuentes
CREATE INDEX ix_cita_consultorio     ON cita (id_consultorio);
CREATE INDEX ix_horario_consultorio  ON horario_atencion (id_consultorio);
-- Cola de respaldos solicitados que sondea el contenedor de respaldo
CREATE INDEX ix_respaldo_pendiente   ON respaldo_log (solicitado_en)
  WHERE estado IN ('solicitado', 'en_proceso');

-- Nota: las restricciones de exclusión de 01_schema.sql ya crean índices
-- GiST (id_medico, periodo) e (id_paciente, periodo), que también sirven
-- para buscar huecos libres con periodo && tstzrange(...).

-- ---------------------------------------------------------------------
-- 2. Triggers de cita
-- ---------------------------------------------------------------------

-- 2.1 RN-04: estados válidos y transiciones permitidas
--   agendada   -> confirmada | cancelada | no_asistio
--   confirmada -> atendida   | cancelada | no_asistio
--   atendida, cancelada, no_asistio son estados finales.
CREATE FUNCTION fn_tg_cita_reglas() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  v_es_medico boolean;
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.estado NOT IN ('agendada', 'confirmada') THEN
      RAISE EXCEPTION 'RN-04: una cita nueva solo puede crearse como agendada o confirmada (recibido: %)', NEW.estado
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;

  -- UPDATE
  IF NEW.id_paciente <> OLD.id_paciente THEN
    RAISE EXCEPTION 'RN-04: no se puede cambiar el paciente de una cita; cancele y agende otra'
      USING ERRCODE = 'check_violation';
  END IF;

  IF OLD.estado IN ('atendida', 'cancelada', 'no_asistio') THEN
    RAISE EXCEPTION 'RN-04: la cita % está % y ya no admite cambios', OLD.id_cita, OLD.estado
      USING ERRCODE = 'check_violation';
  END IF;

  IF NEW.estado <> OLD.estado THEN
    IF NOT (
         (OLD.estado = 'agendada'   AND NEW.estado IN ('confirmada', 'cancelada', 'no_asistio'))
      OR (OLD.estado = 'confirmada' AND NEW.estado IN ('atendida', 'cancelada', 'no_asistio'))
    ) THEN
      RAISE EXCEPTION 'RN-04: transición no permitida de % a %', OLD.estado, NEW.estado
        USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.estado = 'atendida' THEN
      -- RN-06: solo el médico marca la consulta como atendida.
      -- (Un superusuario, p. ej. al cargar el seed, también puede.)
      SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_medico')
             AND pg_has_role(current_user, 'rol_medico', 'MEMBER')
        INTO v_es_medico;
      IF NOT v_es_medico
         AND NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
        RAISE EXCEPTION 'RN-06: solo el médico puede marcar una cita como atendida'
          USING ERRCODE = 'insufficient_privilege';
      END IF;
      IF (NEW.inicio AT TIME ZONE 'America/Mexico_City')::date
         > (now() AT TIME ZONE 'America/Mexico_City')::date THEN
        RAISE EXCEPTION 'RN-04: no se puede atender una cita de un día futuro'
          USING ERRCODE = 'check_violation';
      END IF;
    END IF;
  END IF;

  RETURN NEW;
END $$;

-- 2.2 RN-03: la cita debe caer dentro de un horario de atención del médico
--            en ese consultorio (mismo día de la semana y dentro del bloque).
CREATE FUNCTION fn_tg_cita_horario() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  v_ini timestamp := NEW.inicio AT TIME ZONE 'America/Mexico_City';
  v_fin timestamp := NEW.fin    AT TIME ZONE 'America/Mexico_City';
BEGIN
  -- Las citas canceladas o cerradas no se revalidan
  IF NEW.estado NOT IN ('agendada', 'confirmada') THEN
    RETURN NEW;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM medico m WHERE m.id_medico = NEW.id_medico AND m.activo) THEN
    RAISE EXCEPTION 'RN-03: el médico % no está activo', NEW.id_medico
      USING ERRCODE = 'check_violation';
  END IF;

  IF v_ini::date <> v_fin::date AND v_fin::time <> time '00:00' THEN
    RAISE EXCEPTION 'RN-03: la cita debe empezar y terminar el mismo día'
      USING ERRCODE = 'check_violation';
  END IF;

  IF NOT EXISTS (
    SELECT 1
      FROM horario_atencion h
     WHERE h.id_medico      = NEW.id_medico
       AND h.id_consultorio = NEW.id_consultorio
       AND h.dia_semana     = extract(isodow FROM v_ini)
       AND h.hora_inicio   <= v_ini::time
       AND v_fin::time     <= h.hora_fin
  ) THEN
    RAISE EXCEPTION 'RN-03: el médico % no atiende en el consultorio % el % de % a %',
      NEW.id_medico, NEW.id_consultorio,
      (ARRAY['lunes','martes','miércoles','jueves','viernes','sábado','domingo'])[extract(isodow FROM v_ini)::int]
        || ' ' || to_char(v_ini, 'DD/MM/YYYY'),
      to_char(v_ini, 'HH24:MI'), to_char(v_fin, 'HH24:MI')
      USING ERRCODE = 'check_violation';
  END IF;

  RETURN NEW;
END $$;

-- 2.3 Control optimista: cada UPDATE incrementa version.
--     La app actualiza con  ... WHERE id_cita = $1 AND version = $2
--     y si afecta 0 filas avisa "la cita cambió, recargue".
CREATE FUNCTION fn_tg_cita_version() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.version        := OLD.version + 1;
  NEW.actualizada_en := now();
  RETURN NEW;
END $$;

-- Los triggers BEFORE se disparan en orden alfabético del nombre.
CREATE TRIGGER tg_cita_10_reglas
  BEFORE INSERT OR UPDATE ON cita
  FOR EACH ROW EXECUTE FUNCTION fn_tg_cita_reglas();

CREATE TRIGGER tg_cita_20_horario
  BEFORE INSERT OR UPDATE OF inicio, fin, id_medico, id_consultorio, estado ON cita
  FOR EACH ROW EXECUTE FUNCTION fn_tg_cita_horario();

CREATE TRIGGER tg_cita_90_version
  BEFORE UPDATE ON cita
  FOR EACH ROW EXECUTE FUNCTION fn_tg_cita_version();

-- ---------------------------------------------------------------------
-- 3. Trigger de cobro (RN-05, también para INSERT directos)
-- ---------------------------------------------------------------------
CREATE FUNCTION fn_tg_cobro_reglas() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  v_estado estado_cita;
BEGIN
  SELECT estado INTO v_estado FROM cita WHERE id_cita = NEW.id_cita;
  IF v_estado IS DISTINCT FROM 'atendida' THEN
    RAISE EXCEPTION 'RN-05: solo se cobra una cita atendida (cita %, estado %)',
      NEW.id_cita, coalesce(v_estado::text, 'inexistente')
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER tg_cobro_10_reglas
  BEFORE INSERT OR UPDATE OF id_cita ON cobro
  FOR EACH ROW EXECUTE FUNCTION fn_tg_cobro_reglas();

-- ---------------------------------------------------------------------
-- 4. sp_registrar_cobro: transacción con bloqueo pesimista
-- ---------------------------------------------------------------------
-- Flujo:
--   1) SELECT ... FOR UPDATE bloquea la fila de la cita. Si dos cajeros
--      cobran la misma cita a la vez, el segundo espera aquí.
--   2) Cuando el primero confirma, el segundo continúa, ve el cobro ya
--      existente y recibe 'RN-05: ... ya fue cobrada'.
--   3) INSERT del cobro. Si algo falla después (p_simular_error = true para
--      la demo), toda la función se revierte: no queda cobro a medias.
-- Usuario que registra: el de la sesión abierta con fn_abrir_sesion
-- (03_seguridad.sql); p_registrado_por solo lo acepta un superusuario sin sesión.
CREATE FUNCTION sp_registrar_cobro(
  p_id_cita         integer,
  p_monto           numeric,
  p_metodo          text,
  p_registrado_por  integer DEFAULT NULL,
  p_simular_error   boolean DEFAULT false
) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
  v_estado   estado_cita;
  v_usuario  integer;
  v_id_cobro integer;
BEGIN
  -- Solo recepción o administración (la función corre como dueño, ver 03)
  IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname = session_user)
     AND NOT EXISTS (SELECT 1 FROM pg_roles r
                      WHERE r.rolname IN ('rol_recepcion', 'rol_admin')
                        AND pg_has_role(session_user, r.oid, 'MEMBER')) THEN
    RAISE EXCEPTION 'RN-05: el usuario de base % no puede registrar cobros', session_user
      USING ERRCODE = 'insufficient_privilege';
  END IF;

  v_usuario := fn_usuario_actual();
  -- Sin sesión, solo un superusuario (scripts/seed) puede indicar el usuario
  IF v_usuario IS NULL AND (SELECT rolsuper FROM pg_roles WHERE rolname = session_user) THEN
    v_usuario := p_registrado_por;
  END IF;
  IF v_usuario IS NULL THEN
    RAISE EXCEPTION 'RN-05: no hay usuario de sesión para registrar el cobro'
      USING ERRCODE = 'insufficient_privilege';
  END IF;

  IF p_monto IS NULL OR p_monto <= 0 THEN
    RAISE EXCEPTION 'RN-05: el monto debe ser mayor a cero' USING ERRCODE = 'check_violation';
  END IF;

  IF p_metodo IS NULL OR p_metodo NOT IN ('efectivo', 'tarjeta', 'transferencia') THEN
    RAISE EXCEPTION 'RN-05: método de pago inválido: %', p_metodo USING ERRCODE = 'check_violation';
  END IF;

  -- (1) bloqueo pesimista de la cita
  SELECT estado INTO v_estado
    FROM cita
   WHERE id_cita = p_id_cita
     FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'RN-05: la cita % no existe', p_id_cita USING ERRCODE = 'no_data_found';
  END IF;

  IF v_estado <> 'atendida' THEN
    RAISE EXCEPTION 'RN-05: la cita % está % y solo se cobra una cita atendida', p_id_cita, v_estado
      USING ERRCODE = 'check_violation';
  END IF;

  -- (2) ya cobrada (lo vemos aunque otro cajero haya confirmado hace un instante)
  IF EXISTS (SELECT 1 FROM cobro WHERE id_cita = p_id_cita) THEN
    RAISE EXCEPTION 'RN-05: la cita % ya fue cobrada', p_id_cita USING ERRCODE = 'unique_violation';
  END IF;

  -- (3) registrar
  INSERT INTO cobro (id_cita, monto, metodo_pago, registrado_por)
  VALUES (p_id_cita, round(p_monto, 2), p_metodo::metodo_pago, v_usuario)
  RETURNING id_cobro INTO v_id_cobro;

  IF p_simular_error THEN
    RAISE EXCEPTION 'Error simulado después del INSERT del cobro % (demostración de rollback)', v_id_cobro;
  END IF;

  RETURN v_id_cobro;
END $$;

COMMENT ON FUNCTION sp_registrar_cobro(integer, numeric, text, integer, boolean) IS
  'RN-05/RNF-01: bloquea la cita (FOR UPDATE), valida que esté atendida y sin cobro, e inserta el cobro de forma atómica';

-- ---------------------------------------------------------------------
-- 5. Vistas
-- ---------------------------------------------------------------------
-- security_invoker = true: la vista se evalúa con los permisos y la RLS de
-- quien consulta, así el médico solo ve su propia agenda.

-- Agenda (RF-05). Para usar el índice ix_cita_medico_inicio filtre por
-- rango:  WHERE id_medico = $1 AND inicio >= $2::date AND inicio < $2::date + 1
CREATE VIEW v_agenda_dia WITH (security_invoker = true) AS
SELECT c.id_cita,
       (c.inicio AT TIME ZONE 'America/Mexico_City')::date AS fecha,
       to_char(c.inicio AT TIME ZONE 'America/Mexico_City', 'HH24:MI') AS hora_inicio,
       to_char(c.fin    AT TIME ZONE 'America/Mexico_City', 'HH24:MI') AS hora_fin,
       c.inicio,
       c.fin,
       c.estado,
       c.motivo,
       c.version,
       c.id_medico,
       m.nombre || ' ' || m.apellidos  AS medico,
       c.id_consultorio,
       co.numero                       AS consultorio,
       h.id_hospital,
       h.nombre                        AS hospital,
       c.id_paciente,
       p.nombre || ' ' || p.apellidos  AS paciente,
       c.id_especialidad,
       e.nombre                        AS especialidad
  FROM cita c
  JOIN medico       m  ON m.id_medico        = c.id_medico
  JOIN paciente     p  ON p.id_paciente      = c.id_paciente
  JOIN consultorio  co ON co.id_consultorio  = c.id_consultorio
  JOIN hospital     h  ON h.id_hospital      = co.id_hospital
  JOIN especialidad e  ON e.id_especialidad  = c.id_especialidad;

COMMENT ON VIEW v_agenda_dia IS 'Agenda con nombres legibles; RLS de cita aplica al médico (security_invoker)';

-- Ingresos por día (RF-12). Para un periodo:
--   SELECT * FROM v_ingresos_periodo WHERE fecha BETWEEN $1 AND $2
-- Se recomienda leerla en REPEATABLE READ para que totales y detalle
-- salgan de la misma foto de los datos.
CREATE VIEW v_ingresos_periodo WITH (security_invoker = true) AS
SELECT (cb.fecha AT TIME ZONE 'America/Mexico_City')::date               AS fecha,
       sum(cb.monto)                                                     AS total,
       count(*)                                                          AS num_cobros,
       coalesce(sum(cb.monto) FILTER (WHERE cb.metodo_pago = 'efectivo'), 0)      AS total_efectivo,
       coalesce(sum(cb.monto) FILTER (WHERE cb.metodo_pago = 'tarjeta'), 0)       AS total_tarjeta,
       coalesce(sum(cb.monto) FILTER (WHERE cb.metodo_pago = 'transferencia'), 0) AS total_transferencia
  FROM cobro cb
 GROUP BY 1;

COMMENT ON VIEW v_ingresos_periodo IS 'Ingresos por día; filtrar por fecha para un periodo';

-- Ingresos por especialidad y hospital, por mes (RF-12)
CREATE VIEW v_ingresos_especialidad WITH (security_invoker = true) AS
SELECT date_trunc('month', cb.fecha AT TIME ZONE 'America/Mexico_City')::date AS mes,
       e.nombre  AS especialidad,
       h.nombre  AS hospital,
       sum(cb.monto) AS total,
       count(*)      AS num_cobros
  FROM cobro cb
  JOIN cita         c  ON c.id_cita          = cb.id_cita
  JOIN especialidad e  ON e.id_especialidad  = c.id_especialidad
  JOIN consultorio  co ON co.id_consultorio  = c.id_consultorio
  JOIN hospital     h  ON h.id_hospital      = co.id_hospital
 GROUP BY 1, 2, 3;

-- Citas por especialidad y mes (RF-12 / necesidad de información)
CREATE VIEW v_citas_por_especialidad WITH (security_invoker = true) AS
SELECT date_trunc('month', c.inicio AT TIME ZONE 'America/Mexico_City')::date AS mes,
       c.id_especialidad,
       e.nombre                                         AS especialidad,
       count(*)                                         AS total,
       count(*) FILTER (WHERE c.estado = 'atendida')    AS atendidas,
       count(*) FILTER (WHERE c.estado IN ('agendada', 'confirmada')) AS pendientes,
       count(*) FILTER (WHERE c.estado = 'cancelada')   AS canceladas,
       count(*) FILTER (WHERE c.estado = 'no_asistio')  AS no_asistio
  FROM cita c
  JOIN especialidad e ON e.id_especialidad = c.id_especialidad
 GROUP BY 1, 2, 3;

-- Huecos libres de un médico en un día (ayuda al alterno 3a de CU-04:
-- "Horario ya ocupado, estos son los huecos libres").
CREATE FUNCTION fn_huecos_libres(p_id_medico integer, p_fecha date, p_minutos integer DEFAULT 30)
RETURNS TABLE (id_consultorio integer, inicio timestamptz, fin timestamptz)
LANGUAGE sql STABLE AS $$
  SELECT h.id_consultorio, s.inicio, s.inicio + make_interval(mins => p_minutos)
    FROM horario_atencion h
   CROSS JOIN LATERAL generate_series(
           (p_fecha + h.hora_inicio) AT TIME ZONE 'America/Mexico_City',
           (p_fecha + h.hora_fin)    AT TIME ZONE 'America/Mexico_City' - make_interval(mins => p_minutos),
           make_interval(mins => p_minutos)) AS s(inicio)
   WHERE h.id_medico  = p_id_medico
     AND h.dia_semana = extract(isodow FROM p_fecha)
     AND NOT EXISTS (
           SELECT 1 FROM cita c
            WHERE c.id_medico = p_id_medico
              AND c.estado IN ('agendada', 'confirmada', 'atendida')
              AND c.periodo && tstzrange(s.inicio, s.inicio + make_interval(mins => p_minutos), '[)'))
   ORDER BY s.inicio;
$$;

COMMENT ON FUNCTION fn_huecos_libres(integer, date, integer) IS
  'Bloques libres de un médico en una fecha según su horario y sus citas activas';
