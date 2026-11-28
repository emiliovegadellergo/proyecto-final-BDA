# Diccionario de datos · PostgreSQL (base medired)

Generado desde el catálogo con `db/postgres/herramientas/diccionario_datos.sql`. Zona horaria de la base: America/Mexico_City. Tipos propios: `estado_cita` (agendada, confirmada, atendida, cancelada, no_asistio); `metodo_pago` (efectivo, tarjeta, transferencia); `rol_usuario` (admin, recepcion, medico); `timerange` (rango de time).

## cita

Cita médica; la exclusión sobre periodo impide doble reserva (RN-01, RN-02)

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_cita | integer | NO | IDENTITY | PK | Identificador de la cita; mismo valor que cita_id en consultas de MongoDB |
| 2 | id_paciente | integer | NO |  | FK→paciente | Paciente citado |
| 3 | id_medico | integer | NO |  | FK→medico, FK→medico_especialidad | Médico que atiende |
| 4 | id_consultorio | integer | NO |  | FK→consultorio | Consultorio donde ocurre |
| 5 | id_especialidad | integer | NO |  | FK→especialidad, FK→medico_especialidad | Especialidad de la consulta (debe ser del médico) |
| 6 | inicio | timestamp with time zone | NO |  |  | Fecha y hora de inicio |
| 7 | fin | timestamp with time zone | NO |  |  | Fecha y hora de fin (exclusiva) |
| 8 | periodo | tstzrange | SÍ | GENERADA: tstzrange(inicio, fin, '[)'::text) |  | Rango [inicio, fin) generado; base de las exclusiones RN-01 y RN-02 |
| 9 | estado | estado_cita | NO | 'agendada'::estado_cita |  | agendada, confirmada, atendida, cancelada o no_asistio (RN-04) |
| 10 | motivo | character varying(300) | SÍ |  |  | Motivo de la consulta |
| 11 | creada_por | integer | SÍ | fn_usuario_actual() | FK→usuario | Usuario de la app que agendó (sesión abierta con fn_abrir_sesion) |
| 12 | creada_en | timestamp with time zone | NO | now() |  | Momento en que se agendó |
| 13 | actualizada_en | timestamp with time zone | NO | now() |  | Último cambio (lo fija un trigger) |
| 14 | version | integer | NO | 1 |  | Se incrementa en cada UPDATE; control de concurrencia optimista |

**Restricciones:**
- `cita_creada_por_fkey`: FOREIGN KEY (creada_por) REFERENCES usuario(id_usuario)
- `cita_duracion_ck`: CHECK (((fin > inicio) AND ((fin - inicio) <= '04:00:00'::interval)))
- `cita_id_consultorio_fkey`: FOREIGN KEY (id_consultorio) REFERENCES consultorio(id_consultorio)
- `cita_id_especialidad_fkey`: FOREIGN KEY (id_especialidad) REFERENCES especialidad(id_especialidad)
- `cita_id_medico_fkey`: FOREIGN KEY (id_medico) REFERENCES medico(id_medico)
- `cita_id_paciente_fkey`: FOREIGN KEY (id_paciente) REFERENCES paciente(id_paciente)
- `cita_medico_especialidad_fk`: FOREIGN KEY (id_medico, id_especialidad) REFERENCES medico_especialidad(id_medico, id_especialidad)
- `cita_sin_choque_medico`: EXCLUDE USING gist (id_medico WITH =, periodo WITH &&) WHERE ((estado = ANY (ARRAY['agendada'::estado_cita, 'confirmada'::estado_cita, 'atendida'::estado_cita])))
- `cita_sin_choque_paciente`: EXCLUDE USING gist (id_paciente WITH =, periodo WITH &&) WHERE ((estado = ANY (ARRAY['agendada'::estado_cita, 'confirmada'::estado_cita, 'atendida'::estado_cita])))

**Índices adicionales:**
- `ix_cita_consultorio`: CREATE INDEX ix_cita_consultorio ON public.cita USING btree (id_consultorio)
- `ix_cita_especialidad_inicio`: CREATE INDEX ix_cita_especialidad_inicio ON public.cita USING btree (id_especialidad, inicio)
- `ix_cita_medico_inicio`: CREATE INDEX ix_cita_medico_inicio ON public.cita USING btree (id_medico, inicio)
- `ix_cita_paciente_inicio`: CREATE INDEX ix_cita_paciente_inicio ON public.cita USING btree (id_paciente, inicio)

**Triggers:** `tg_cita_10_reglas`, `tg_cita_20_horario`, `tg_cita_90_version`

**Políticas RLS:** `p_cita_medico_select` (SELECT para rol_medico); `p_cita_medico_update` (UPDATE para rol_medico); `p_cita_personal` (ALL para rol_admin, rol_recepcion)

## cobro

Pago de una cita atendida; máximo uno por cita (RN-05)

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_cobro | integer | NO | IDENTITY | PK | Identificador del cobro |
| 2 | id_cita | integer | NO |  | UQ, FK→cita | Cita cobrada (una sola vez) |
| 3 | monto | numeric(10,2) | NO |  |  | Importe en pesos, mayor a cero |
| 4 | metodo_pago | metodo_pago | NO |  |  | efectivo, tarjeta o transferencia |
| 5 | fecha | timestamp with time zone | NO | now() |  | Momento del cobro |
| 6 | registrado_por | integer | NO |  | FK→usuario | Usuario de la app que registró el cobro |

**Restricciones:**
- `cobro_cita_uk`: UNIQUE (id_cita)
- `cobro_id_cita_fkey`: FOREIGN KEY (id_cita) REFERENCES cita(id_cita)
- `cobro_monto_check`: CHECK ((monto > (0)::numeric))
- `cobro_registrado_por_fkey`: FOREIGN KEY (registrado_por) REFERENCES usuario(id_usuario)

**Índices adicionales:**
- `ix_cobro_fecha`: CREATE INDEX ix_cobro_fecha ON public.cobro USING btree ((((fecha AT TIME ZONE 'America/Mexico_City'::text))::date)) INCLUDE (monto, metodo_pago)

**Triggers:** `tg_cobro_10_reglas`

## consultorio

Consultorio físico dentro de un hospital

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_consultorio | integer | NO | IDENTITY | PK | Identificador del consultorio |
| 2 | id_hospital | integer | NO |  | UQ, FK→hospital | Hospital al que pertenece |
| 3 | numero | character varying(10) | NO |  | UQ | Número o clave visible del consultorio, único por hospital |
| 4 | piso | smallint | NO | 1 |  | Piso donde se ubica |

**Restricciones:**
- `consultorio_hospital_numero_uk`: UNIQUE (id_hospital, numero)
- `consultorio_id_hospital_fkey`: FOREIGN KEY (id_hospital) REFERENCES hospital(id_hospital)
- `consultorio_piso_check`: CHECK (((piso >= '-5'::integer) AND (piso <= 50)))

## especialidad

Catálogo de especialidades médicas

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_especialidad | integer | NO | IDENTITY | PK | Identificador de la especialidad |
| 2 | nombre | character varying(80) | NO |  | UQ | Nombre único de la especialidad |

**Restricciones:**
- `especialidad_nombre_uk`: UNIQUE (nombre)

## horario_atencion

Bloques semanales en que un médico atiende en un consultorio (RN-03, RN-09)

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_horario | integer | NO | IDENTITY | PK | Identificador del bloque de horario |
| 2 | id_medico | integer | NO |  | FK→medico | Médico que atiende |
| 3 | id_consultorio | integer | NO |  | FK→consultorio | Consultorio donde atiende |
| 4 | dia_semana | smallint | NO |  |  | Día ISO: 1=lunes ... 7=domingo |
| 5 | hora_inicio | time without time zone | NO |  |  | Hora local de inicio del bloque |
| 6 | hora_fin | time without time zone | NO |  |  | Hora local de fin del bloque (exclusiva) |
| 7 | horas | timerange | SÍ | GENERADA: timerange(hora_inicio, hora_fin, '[)'::text) |  | Rango [hora_inicio, hora_fin) generado; base de las exclusiones de horario |

**Restricciones:**
- `horario_atencion_dia_semana_check`: CHECK (((dia_semana >= 1) AND (dia_semana <= 7)))
- `horario_atencion_id_consultorio_fkey`: FOREIGN KEY (id_consultorio) REFERENCES consultorio(id_consultorio)
- `horario_atencion_id_medico_fkey`: FOREIGN KEY (id_medico) REFERENCES medico(id_medico) ON DELETE CASCADE
- `horario_horas_ck`: CHECK ((hora_fin > hora_inicio))
- `horario_sin_choque_consultorio`: EXCLUDE USING gist (id_consultorio WITH =, dia_semana WITH =, horas WITH &&)
- `horario_sin_choque_medico`: EXCLUDE USING gist (id_medico WITH =, dia_semana WITH =, horas WITH &&)

**Índices adicionales:**
- `ix_horario_consultorio`: CREATE INDEX ix_horario_consultorio ON public.horario_atencion USING btree (id_consultorio)

## hospital

Hospitales o clínicas donde hay consultorios

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_hospital | integer | NO | IDENTITY | PK | Identificador del hospital |
| 2 | nombre | character varying(120) | NO |  | UQ | Nombre único del hospital o clínica |
| 3 | direccion | character varying(200) | NO |  |  | Calle, número y colonia |
| 4 | ciudad | character varying(80) | NO |  |  | Ciudad |
| 5 | telefono | character varying(20) | SÍ |  |  | Teléfono del conmutador |

**Restricciones:**
- `hospital_nombre_uk`: UNIQUE (nombre)

## medico

Médicos de la red; fuente oficial de su nombre (MongoDB guarda copia)

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_medico | integer | NO | IDENTITY | PK | Identificador del médico; mismo valor que _id en medicos_red de MongoDB |
| 2 | cedula_profesional | character varying(10) | NO |  | UQ | Cédula profesional (7 a 10 dígitos), única |
| 3 | nombre | character varying(80) | NO |  |  | Nombre(s) |
| 4 | apellidos | character varying(120) | NO |  |  | Apellidos |
| 5 | email | character varying(120) | NO |  | UQ | Correo de contacto, único |
| 6 | telefono | character varying(20) | SÍ |  |  | Teléfono de contacto |
| 7 | activo | boolean | NO | true |  | Falso si ya no recibe citas (RN-03 lo valida) |

**Restricciones:**
- `medico_cedula_profesional_check`: CHECK (((cedula_profesional)::text ~ '^[0-9]{7,10}$'::text))
- `medico_cedula_uk`: UNIQUE (cedula_profesional)
- `medico_email_check`: CHECK (((email)::text ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'::text))
- `medico_email_uk`: UNIQUE (email)

## medico_especialidad

Especialidades que ejerce cada médico (N:M)

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_medico | integer | NO |  | PK, FK→medico | Médico |
| 2 | id_especialidad | integer | NO |  | PK, FK→especialidad | Especialidad que ejerce |

**Restricciones:**
- `medico_especialidad_id_especialidad_fkey`: FOREIGN KEY (id_especialidad) REFERENCES especialidad(id_especialidad)
- `medico_especialidad_id_medico_fkey`: FOREIGN KEY (id_medico) REFERENCES medico(id_medico) ON DELETE CASCADE

**Índices adicionales:**
- `ix_medico_especialidad_esp`: CREATE INDEX ix_medico_especialidad_esp ON public.medico_especialidad USING btree (id_especialidad)

## paciente

Datos demográficos del paciente; el expediente clínico vive en MongoDB

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_paciente | integer | NO | IDENTITY | PK | Identificador del paciente; mismo valor que paciente_id en MongoDB |
| 2 | curp | character(18) | NO |  | UQ | Clave Única de Registro de Población, 18 caracteres |
| 3 | nombre | character varying(80) | NO |  |  | Nombre(s) |
| 4 | apellidos | character varying(120) | NO |  |  | Apellidos |
| 5 | fecha_nacimiento | date | NO |  |  | Fecha de nacimiento |
| 6 | sexo | character(1) | NO |  |  | F o M |
| 7 | telefono | character varying(20) | SÍ |  |  | Teléfono de contacto |
| 8 | email | character varying(120) | SÍ |  |  | Correo de contacto |
| 9 | creado_en | timestamp with time zone | NO | now() |  | Fecha de registro |

**Restricciones:**
- `paciente_curp_check`: CHECK ((curp ~ '^[A-Z]{4}[0-9]{6}[HM][A-Z]{5}[0-9A-Z][0-9]$'::text))
- `paciente_curp_uk`: UNIQUE (curp)
- `paciente_email_check`: CHECK (((email)::text ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'::text))
- `paciente_fecha_nacimiento_check`: CHECK ((fecha_nacimiento >= '1900-01-01'::date))
- `paciente_sexo_check`: CHECK ((sexo = ANY (ARRAY['F'::bpchar, 'M'::bpchar])))

**Índices adicionales:**
- `ix_paciente_apellidos_nombre`: CREATE INDEX ix_paciente_apellidos_nombre ON public.paciente USING btree (lower((apellidos)::text) text_pattern_ops, lower((nombre)::text) text_pattern_ops)

**Políticas RLS:** `p_paciente_medico` (SELECT para rol_medico); `p_paciente_personal` (ALL para rol_admin, rol_recepcion)

## respaldo_log

Bitácora de respaldos y restauraciones de ambas bases (RF-14)

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_respaldo | integer | NO | IDENTITY | PK | Identificador del respaldo |
| 2 | motor | character varying(10) | NO |  |  | postgres, mongo o ambos |
| 3 | tipo | character varying(12) | NO | 'programado'::character varying |  | manual, programado o restauracion |
| 4 | estado | character varying(12) | NO | 'solicitado'::character varying |  | solicitado (botón de la app) -> en_proceso (contenedor backup) -> ok | error |
| 5 | solicitado_en | timestamp with time zone | NO | now() |  | Momento en que se pidió (botón de la app o cron) |
| 6 | archivo | character varying(300) | SÍ |  |  | Nombre del archivo generado |
| 7 | tamano_bytes | bigint | SÍ |  |  | Tamaño del archivo |
| 8 | destino | character varying(300) | SÍ |  |  | Ubicación remota o local de la copia |
| 9 | inicio | timestamp with time zone | SÍ |  |  | Inicio del proceso |
| 10 | fin | timestamp with time zone | SÍ |  |  | Fin del proceso |
| 11 | detalle | text | SÍ |  |  | Suma sha256 o mensaje de error |
| 12 | ejecutado_por | text | NO | CURRENT_USER |  | Usuario de base que lo ejecutó |

**Restricciones:**
- `respaldo_fechas_ck`: CHECK (((fin IS NULL) OR ((inicio IS NOT NULL) AND (fin >= inicio))))
- `respaldo_log_estado_check`: CHECK (((estado)::text = ANY ((ARRAY['solicitado'::character varying, 'en_proceso'::character varying, 'ok'::character varying, 'error'::character varying])::text[])))
- `respaldo_log_motor_check`: CHECK (((motor)::text = ANY ((ARRAY['postgres'::character varying, 'mongo'::character varying, 'ambos'::character varying])::text[])))
- `respaldo_log_tamano_bytes_check`: CHECK ((tamano_bytes >= 0))
- `respaldo_log_tipo_check`: CHECK (((tipo)::text = ANY ((ARRAY['manual'::character varying, 'programado'::character varying, 'restauracion'::character varying])::text[])))
- `respaldo_ok_ck`: CHECK ((((estado)::text <> 'ok'::text) OR ((archivo IS NOT NULL) AND (fin IS NOT NULL))))

**Índices adicionales:**
- `ix_respaldo_pendiente`: CREATE INDEX ix_respaldo_pendiente ON public.respaldo_log USING btree (solicitado_en) WHERE ((estado)::text = ANY ((ARRAY['solicitado'::character varying, 'en_proceso'::character varying])::text[]))

## seguridad_secreto

Llave HMAC para firmar tokens de sesión; inaccesible para la app

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id | smallint | NO | 1 | PK | Siempre 1 (una sola fila) |
| 2 | llave | bytea | NO | gen_random_bytes(32) |  | 32 bytes aleatorios para HMAC-SHA256 |

**Restricciones:**
- `seguridad_secreto_id_check`: CHECK ((id = 1))

## usuario

Usuarios de la aplicación con contraseña bcrypt y rol

| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |
|---|---|---|---|---|---|---|
| 1 | id_usuario | integer | NO | IDENTITY | PK | Identificador del usuario de la app |
| 2 | username | character varying(40) | NO |  | UQ | Nombre de acceso en minúsculas, único |
| 3 | password_hash | character varying(100) | NO |  |  | Hash bcrypt (pgcrypto crypt/gen_salt('bf') o bcrypt de Python) |
| 4 | rol | rol_usuario | NO |  |  | admin, recepcion o medico; define el usuario de base con que se conecta la app |
| 5 | id_medico | integer | SÍ |  | UQ, FK→medico | Médico asociado (obligatorio solo si rol = medico) |
| 6 | activo | boolean | NO | true |  | Falso bloquea el inicio de sesión |
| 7 | creado_en | timestamp with time zone | NO | now() |  | Fecha de alta |

**Restricciones:**
- `usuario_id_medico_fkey`: FOREIGN KEY (id_medico) REFERENCES medico(id_medico)
- `usuario_medico_uk`: UNIQUE (id_medico)
- `usuario_password_hash_check`: CHECK (((password_hash)::text ~~ '$2%'::text))
- `usuario_rol_medico_ck`: CHECK (((rol = 'medico'::rol_usuario) = (id_medico IS NOT NULL)))
- `usuario_username_check`: CHECK (((username)::text ~ '^[a-z0-9._-]{3,40}$'::text))
- `usuario_username_uk`: UNIQUE (username)
