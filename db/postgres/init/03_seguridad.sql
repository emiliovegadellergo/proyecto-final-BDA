-- =====================================================================
-- MediRed · 03_seguridad.sql
-- Roles, usuarios de base, privilegios por tabla/columna, funciones de
-- sesión con token firmado y seguridad por fila (RLS).
--
-- Las contraseñas de los usuarios de base NO están en el repositorio:
-- se leen de variables de entorno con \getenv (psql 15+):
--   PG_APP_ADMIN_PASSWORD, PG_APP_RECEPCION_PASSWORD, PG_APP_MEDICO_PASSWORD,
--   PG_APP_RESPALDO_PASSWORD, PG_APP_LOGIN_PASSWORD
-- =====================================================================

\set ON_ERROR_STOP on
SET client_min_messages = warning;
SET password_encryption = 'scram-sha-256';

-- ---------------------------------------------------------------------
-- 0. Leer contraseñas del entorno (falla si falta alguna)
-- ---------------------------------------------------------------------
\getenv pw_admin     PG_APP_ADMIN_PASSWORD
\getenv pw_recepcion PG_APP_RECEPCION_PASSWORD
\getenv pw_medico    PG_APP_MEDICO_PASSWORD
\getenv pw_respaldo  PG_APP_RESPALDO_PASSWORD
\getenv pw_login     PG_APP_LOGIN_PASSWORD

\if :{?pw_admin}
\else
  \warn 'Falta la variable de entorno PG_APP_ADMIN_PASSWORD'
  SELECT 1/0 AS falta_variable_de_entorno;
\endif
\if :{?pw_recepcion}
\else
  \warn 'Falta la variable de entorno PG_APP_RECEPCION_PASSWORD'
  SELECT 1/0 AS falta_variable_de_entorno;
\endif
\if :{?pw_medico}
\else
  \warn 'Falta la variable de entorno PG_APP_MEDICO_PASSWORD'
  SELECT 1/0 AS falta_variable_de_entorno;
\endif
\if :{?pw_respaldo}
\else
  \warn 'Falta la variable de entorno PG_APP_RESPALDO_PASSWORD'
  SELECT 1/0 AS falta_variable_de_entorno;
\endif
\if :{?pw_login}
\else
  \warn 'Falta la variable de entorno PG_APP_LOGIN_PASSWORD'
  SELECT 1/0 AS falta_variable_de_entorno;
\endif

-- ---------------------------------------------------------------------
-- 1. Roles de grupo (NOLOGIN): concentran los privilegios
-- ---------------------------------------------------------------------
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['rol_admin', 'rol_recepcion', 'rol_medico', 'rol_respaldo'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN', r);
    END IF;
  END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- 2. Usuarios de base (LOGIN) con los que se conecta la aplicación.
--    Ninguno es superusuario ni puede crear bases o roles.
-- ---------------------------------------------------------------------
DO $$
DECLARE u text;
BEGIN
  FOREACH u IN ARRAY ARRAY['app_admin', 'app_recepcion', 'app_medico', 'app_respaldo', 'app_login'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = u) THEN
      EXECUTE format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', u);
    END IF;
  END LOOP;
END $$;

-- INHERIT para que hereden los privilegios de su grupo
ALTER ROLE app_admin     LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS CONNECTION LIMIT 10 PASSWORD :'pw_admin';
ALTER ROLE app_recepcion LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS CONNECTION LIMIT 20 PASSWORD :'pw_recepcion';
ALTER ROLE app_medico    LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS CONNECTION LIMIT 30 PASSWORD :'pw_medico';
ALTER ROLE app_login     LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS CONNECTION LIMIT 10 PASSWORD :'pw_login';
-- pg_dump necesita leer todas las filas aunque haya RLS -> BYPASSRLS
-- (es un atributo del usuario, no se hereda de un grupo)
ALTER ROLE app_respaldo  LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS   CONNECTION LIMIT 3  PASSWORD :'pw_respaldo';

GRANT rol_admin     TO app_admin;
GRANT rol_recepcion TO app_recepcion;
GRANT rol_medico    TO app_medico;
GRANT rol_respaldo  TO app_respaldo;
GRANT pg_read_all_data TO rol_respaldo;   -- rol predefinido de PG14+: SELECT en todo

-- Límites por usuario: protegen la disponibilidad durante la evaluación
ALTER ROLE app_admin     SET statement_timeout = '60s';
ALTER ROLE app_recepcion SET statement_timeout = '30s';
ALTER ROLE app_medico    SET statement_timeout = '30s';
ALTER ROLE app_login     SET statement_timeout = '5s';
ALTER ROLE app_admin     SET lock_timeout = '5s';
ALTER ROLE app_recepcion SET lock_timeout = '5s';
ALTER ROLE app_medico    SET lock_timeout = '5s';
ALTER ROLE app_admin     SET idle_in_transaction_session_timeout = '60s';
ALTER ROLE app_recepcion SET idle_in_transaction_session_timeout = '60s';
ALTER ROLE app_medico    SET idle_in_transaction_session_timeout = '60s';
ALTER ROLE app_respaldo  SET statement_timeout = 0;

-- ---------------------------------------------------------------------
-- 3. Cerrar todo lo que PostgreSQL da a PUBLIC por omisión
-- ---------------------------------------------------------------------
DO $$
BEGIN
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO app_admin, app_recepcion, app_medico, app_respaldo, app_login',
                 current_database());
END $$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO rol_admin, rol_recepcion, rol_medico, rol_respaldo, app_login;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;

-- ---------------------------------------------------------------------
-- 4. Funciones de sesión (SECURITY DEFINER: corren con permisos del dueño)
-- ---------------------------------------------------------------------
-- Idea: la app tiene UN usuario de base por rol (app_medico para los 15
-- médicos). Para que la RLS sepa QUÉ médico es, la base emite un token
-- firmado con HMAC-SHA256 al autenticar; la app lo presenta con
-- fn_abrir_sesion en cada conexión. Un set_config manual no sirve porque
-- las políticas revalidan la firma con una llave que la app no puede leer.

-- 4.1 Firma (uso interno)
CREATE FUNCTION fn_firmar(p_payload text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT encode(hmac(convert_to(p_payload, 'UTF8'), s.llave, 'sha256'), 'hex')
    FROM seguridad_secreto s WHERE s.id = 1;
$$;

-- 4.2 Login (RF-01). Solo la ejecuta app_login.
--   Devuelve el usuario y un token "id_usuario:rol:expira_epoch:firma" (12 h).
CREATE FUNCTION fn_autenticar(p_username text, p_password text)
RETURNS TABLE (id_usuario integer, username text, rol text, id_medico integer, token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  u usuario%ROWTYPE;
  v_payload text;
BEGIN
  SELECT * INTO u FROM usuario x WHERE x.username = lower(p_username) AND x.activo;
  IF NOT FOUND OR crypt(p_password, u.password_hash) <> u.password_hash THEN
    RETURN;   -- sin filas = credenciales inválidas (no se dice cuál falló)
  END IF;
  v_payload := u.id_usuario || ':' || u.rol || ':' ||
               extract(epoch FROM now() + interval '12 hours')::bigint;
  RETURN QUERY SELECT u.id_usuario, u.username::text, u.rol::text, u.id_medico,
                      v_payload || ':' || fn_firmar(v_payload);
END $$;

-- 4.3 Valida un token y devuelve el id_usuario si la firma es correcta,
--     no ha expirado, el usuario sigue activo y el usuario de base que
--     llama pertenece al grupo de ese rol (un token de médico no sirve en
--     la conexión de recepción). NULL en cualquier otro caso.
CREATE FUNCTION fn_validar_token(p_token text) RETURNS integer
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_partes text[];
  v_id     integer;
BEGIN
  IF p_token IS NULL OR p_token = '' THEN
    RETURN NULL;
  END IF;
  v_partes := string_to_array(p_token, ':');
  IF array_length(v_partes, 1) <> 4 OR v_partes[1] !~ '^[0-9]+$' OR v_partes[3] !~ '^[0-9]+$' THEN
    RETURN NULL;
  END IF;
  IF fn_firmar(v_partes[1] || ':' || v_partes[2] || ':' || v_partes[3]) <> v_partes[4] THEN
    RETURN NULL;
  END IF;
  IF to_timestamp(v_partes[3]::bigint) < now() THEN
    RETURN NULL;
  END IF;
  IF NOT pg_has_role(session_user, 'rol_' || v_partes[2], 'MEMBER') THEN
    RETURN NULL;
  END IF;
  SELECT u.id_usuario INTO v_id
    FROM usuario u
   WHERE u.id_usuario = v_partes[1]::integer AND u.activo AND u.rol::text = v_partes[2];
  RETURN v_id;
END $$;

-- 4.4 La app la llama al tomar cada conexión de rol:
--       SELECT fn_abrir_sesion(%s)   -- token de fn_autenticar
--     Fija app.token (lo que revisa la RLS) y, como apoyo informativo,
--     app.id_usuario y app.id_medico.
CREATE FUNCTION fn_abrir_sesion(p_token text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_id integer := fn_validar_token(p_token);
  v_medico integer;
BEGIN
  IF v_id IS NULL THEN
    RAISE EXCEPTION 'Sesión inválida o expirada para el usuario de base %', session_user
      USING ERRCODE = 'invalid_authorization_specification';
  END IF;
  SELECT id_medico INTO v_medico FROM usuario WHERE id_usuario = v_id;
  PERFORM set_config('app.token',      p_token, false);
  PERFORM set_config('app.id_usuario', v_id::text, false);
  PERFORM set_config('app.id_medico',  coalesce(v_medico::text, ''), false);
  RETURN v_id;
END $$;

-- 4.5 Usuario de la app de la sesión actual (NULL si no hay sesión válida)
CREATE FUNCTION fn_usuario_actual() RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT fn_validar_token(current_setting('app.token', true));
$$;

-- 4.6 Médico de la sesión actual: base de las políticas RLS
CREATE FUNCTION fn_medico_actual() RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.id_medico
    FROM usuario u
   WHERE u.id_usuario = fn_usuario_actual()
     AND u.rol = 'medico'
     AND pg_has_role(session_user, 'rol_medico', 'MEMBER');
$$;

-- 4.7 Alta de usuarios de la app (CU-03, solo administrador)
CREATE FUNCTION fn_crear_usuario(p_username text, p_password text, p_rol text, p_id_medico integer DEFAULT NULL)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE v_id integer;
BEGIN
  IF NOT pg_has_role(session_user, 'rol_admin', 'MEMBER')
     AND NOT (SELECT rolsuper FROM pg_roles WHERE rolname = session_user) THEN
    RAISE EXCEPTION 'Solo el administrador puede crear usuarios' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF length(coalesce(p_password, '')) < 8 THEN
    RAISE EXCEPTION 'La contraseña debe tener al menos 8 caracteres' USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO usuario (username, password_hash, rol, id_medico)
  VALUES (lower(p_username), crypt(p_password, gen_salt('bf', 10)), p_rol::rol_usuario, p_id_medico)
  RETURNING id_usuario INTO v_id;
  RETURN v_id;
END $$;

-- 4.8 Cambio de contraseña (administrador)
CREATE FUNCTION fn_cambiar_password(p_id_usuario integer, p_password text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF NOT pg_has_role(session_user, 'rol_admin', 'MEMBER') THEN
    RAISE EXCEPTION 'Solo el administrador puede cambiar contraseñas' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF length(coalesce(p_password, '')) < 8 THEN
    RAISE EXCEPTION 'La contraseña debe tener al menos 8 caracteres' USING ERRCODE = 'check_violation';
  END IF;
  UPDATE usuario SET password_hash = crypt(p_password, gen_salt('bf', 10)) WHERE id_usuario = p_id_usuario;
END $$;

-- creada_por se llena solo con el usuario de la sesión
ALTER TABLE cita ALTER COLUMN creada_por SET DEFAULT fn_usuario_actual();

-- sp_registrar_cobro corre como dueño: así la recepción NO tiene INSERT
-- directo sobre cobro y todo cobro pasa por la función (bloqueo + reglas).
ALTER FUNCTION sp_registrar_cobro(integer, numeric, text, integer, boolean)
  SECURITY DEFINER SET search_path = public, pg_temp;

-- ---------------------------------------------------------------------
-- 5. EXECUTE de funciones: nadie por omisión, luego solo quien lo necesita
-- ---------------------------------------------------------------------
REVOKE EXECUTE ON FUNCTION
  fn_firmar(text), fn_autenticar(text, text), fn_validar_token(text), fn_abrir_sesion(text),
  fn_usuario_actual(), fn_medico_actual(), fn_crear_usuario(text, text, text, integer),
  fn_cambiar_password(integer, text), sp_registrar_cobro(integer, numeric, text, integer, boolean),
  fn_huecos_libres(integer, date, integer)
FROM PUBLIC;

GRANT EXECUTE ON FUNCTION fn_autenticar(text, text) TO app_login;
GRANT EXECUTE ON FUNCTION fn_abrir_sesion(text), fn_usuario_actual(), fn_medico_actual()
  TO rol_admin, rol_recepcion, rol_medico;
GRANT EXECUTE ON FUNCTION fn_crear_usuario(text, text, text, integer), fn_cambiar_password(integer, text)
  TO rol_admin;
GRANT EXECUTE ON FUNCTION sp_registrar_cobro(integer, numeric, text, integer, boolean)
  TO rol_recepcion, rol_admin;
GRANT EXECUTE ON FUNCTION fn_huecos_libres(integer, date, integer)
  TO rol_admin, rol_recepcion, rol_medico;
-- fn_firmar y fn_validar_token solo se usan desde otras funciones del dueño

-- ---------------------------------------------------------------------
-- 6. Privilegios por tabla (y por columna donde importa)
-- ---------------------------------------------------------------------
-- Administrador: catálogos completos, lectura de operación e ingresos,
-- usuarios sin poder leer el hash de contraseña.
GRANT SELECT, INSERT, UPDATE, DELETE
   ON especialidad, hospital, consultorio, medico, medico_especialidad, horario_atencion
   TO rol_admin;
GRANT SELECT ON paciente, cita, cobro TO rol_admin;
GRANT SELECT (id_usuario, username, rol, id_medico, activo, creado_en) ON usuario TO rol_admin;
GRANT UPDATE (rol, id_medico, activo) ON usuario TO rol_admin;
GRANT SELECT, INSERT ON respaldo_log TO rol_admin;
GRANT SELECT ON v_agenda_dia, v_ingresos_periodo, v_ingresos_especialidad, v_citas_por_especialidad
   TO rol_admin;

-- Recepción: pacientes, agenda y cobros (estos solo vía sp_registrar_cobro)
GRANT SELECT ON especialidad, hospital, consultorio, medico, medico_especialidad, horario_atencion
   TO rol_recepcion;
GRANT SELECT, INSERT, UPDATE, DELETE ON paciente TO rol_recepcion;
GRANT SELECT ON cita TO rol_recepcion;
GRANT INSERT (id_paciente, id_medico, id_consultorio, id_especialidad, inicio, fin, estado, motivo)
   ON cita TO rol_recepcion;
GRANT UPDATE (id_medico, id_consultorio, id_especialidad, inicio, fin, estado, motivo)
   ON cita TO rol_recepcion;           -- sin DELETE: una cita se cancela, no se borra
GRANT SELECT ON cobro TO rol_recepcion;  -- sin INSERT directo
GRANT SELECT ON v_agenda_dia TO rol_recepcion;

-- Médico: su agenda y sus pacientes (RLS), y solo puede cambiar el estado
GRANT SELECT ON especialidad, hospital, consultorio, medico, medico_especialidad, horario_atencion
   TO rol_medico;
GRANT SELECT ON paciente TO rol_medico;
GRANT SELECT ON cita TO rol_medico;
GRANT UPDATE (estado) ON cita TO rol_medico;
GRANT SELECT ON v_agenda_dia TO rol_medico;
-- (sin acceso a cobro ni a vistas de ingresos)

-- Respaldo: lectura total por pg_read_all_data + su bitácora
GRANT SELECT, INSERT, UPDATE ON respaldo_log TO rol_respaldo;

-- La llave de firma no la ve ningún rol de la app
REVOKE ALL ON seguridad_secreto FROM PUBLIC, rol_admin, rol_recepcion, rol_medico;

-- ---------------------------------------------------------------------
-- 7. Seguridad por fila (RLS)
-- ---------------------------------------------------------------------
ALTER TABLE cita     ENABLE ROW LEVEL SECURITY;
ALTER TABLE paciente ENABLE ROW LEVEL SECURITY;

-- Personal administrativo: todas las filas
CREATE POLICY p_cita_personal ON cita
  FOR ALL TO rol_admin, rol_recepcion
  USING (true) WITH CHECK (true);

-- Médico: solo sus citas. (SELECT fn_medico_actual()) se evalúa una vez
-- por consulta (InitPlan), no por fila.
CREATE POLICY p_cita_medico_select ON cita
  FOR SELECT TO rol_medico
  USING (id_medico = (SELECT fn_medico_actual()));

CREATE POLICY p_cita_medico_update ON cita
  FOR UPDATE TO rol_medico
  USING (id_medico = (SELECT fn_medico_actual()))
  WITH CHECK (id_medico = (SELECT fn_medico_actual()));

CREATE POLICY p_paciente_personal ON paciente
  FOR ALL TO rol_admin, rol_recepcion
  USING (true) WITH CHECK (true);

-- Médico: solo pacientes con quienes tiene (o tuvo) alguna cita.
-- Un paciente referido aparece en cuanto recepción le agenda la cita (CU-09).
CREATE POLICY p_paciente_medico ON paciente
  FOR SELECT TO rol_medico
  USING (EXISTS (SELECT 1 FROM cita c
                  WHERE c.id_paciente = paciente.id_paciente
                    AND c.id_medico = (SELECT fn_medico_actual())));

COMMENT ON POLICY p_cita_medico_select ON cita IS 'RN-07: el médico solo ve sus propias citas';
COMMENT ON POLICY p_paciente_medico ON paciente IS 'RN-07: el médico solo ve pacientes que ha atendido o tiene agendados';
