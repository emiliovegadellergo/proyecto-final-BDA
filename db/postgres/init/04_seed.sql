-- =====================================================================
-- MediRed · 04_seed.sql : datos de prueba DETERMINISTAS
--   8 especialidades, 3 hospitales, 12 consultorios, 15 médicos,
--   22 horarios, 18 usuarios, 100 pacientes, 500 citas y sus cobros.
--
-- Los ids son fijos y se comparten con el seed de MongoDB
-- (db/seed/seed_pg.json se genera con db/postgres/herramientas/exportar_seed_json.sql).
-- Ventana de citas: 2026-09-21 a 2026-12-31. Las anteriores al
-- 2026-11-28 ya ocurrieron (atendida / no_asistio / cancelada).
--
-- Contraseña de los usuarios de la app para la demo: variable de entorno
-- MEDIRED_DEMO_PASSWORD (si no existe se usa 'MediRed2026!'; cámbiela en
-- producción con fn_cambiar_password).
-- =====================================================================

\set ON_ERROR_STOP on
SET client_min_messages = warning;
SET timezone TO 'America/Mexico_City';

\getenv demo_pw MEDIRED_DEMO_PASSWORD
\if :{?demo_pw}
\else
  \set demo_pw 'MediRed2026!'
\endif

BEGIN;

-- ---------------------------------------------------------------------
-- Catálogos
-- ---------------------------------------------------------------------
INSERT INTO especialidad (id_especialidad, nombre) VALUES
  (1, 'Medicina General'),
  (2, 'Cardiología'),
  (3, 'Pediatría'),
  (4, 'Neurología'),
  (5, 'Dermatología'),
  (6, 'Ginecología y Obstetricia'),
  (7, 'Traumatología y Ortopedia'),
  (8, 'Endocrinología');

INSERT INTO hospital (id_hospital, nombre, direccion, ciudad, telefono) VALUES
  (1, 'Hospital Centro',  'Av. Juárez 120, Col. Centro',          'Ciudad de México', '5551200100'),
  (2, 'Hospital del Valle', 'Av. Insurgentes Sur 1450, Col. del Valle', 'Ciudad de México', '5552400200'),
  (3, 'Clínica Norte',    'Calz. Vallejo 880, Col. Industrial Vallejo', 'Ciudad de México', '5553600300');

INSERT INTO consultorio (id_consultorio, id_hospital, numero, piso) VALUES
  ( 1, 1, '101', 1), ( 2, 1, '102', 1), ( 3, 1, '103', 1), ( 4, 1, '104', 1),
  ( 5, 2, '201', 2), ( 6, 2, '202', 2), ( 7, 2, '203', 2), ( 8, 2, '204', 2),
  ( 9, 3, '10',  1), (10, 3, '11',  1), (11, 3, '12',  1), (12, 3, '13',  1);

INSERT INTO medico (id_medico, cedula_profesional, nombre, apellidos, email, telefono) VALUES
  ( 1, '4521001', 'Carlos',       'Méndez Ruiz',       'carlos.mendez@medired.mx',     '5510000001'),
  ( 2, '4521002', 'Laura',        'Torres Vega',       'laura.torres@medired.mx',      '5510000002'),
  ( 3, '4521003', 'Jorge',        'Hernández Silva',   'jorge.hernandez@medired.mx',   '5510000003'),
  ( 4, '4521004', 'María Fernanda','Ríos Castillo',    'maria.rios@medired.mx',        '5510000004'),
  ( 5, '4521005', 'Ricardo',      'Salinas Ortega',    'ricardo.salinas@medired.mx',   '5510000005'),
  ( 6, '4521006', 'Sofía',        'Navarro Díaz',      'sofia.navarro@medired.mx',     '5510000006'),
  ( 7, '4521007', 'Andrés',       'Molina Paredes',    'andres.molina@medired.mx',     '5510000007'),
  ( 8, '4521008', 'Valeria',      'Cruz Medina',       'valeria.cruz@medired.mx',      '5510000008'),
  ( 9, '4521009', 'Diego',        'Ramírez Fuentes',   'diego.ramirez@medired.mx',     '5510000009'),
  (10, '4521010', 'Gabriela',     'Morales Peña',      'gabriela.morales@medired.mx',  '5510000010'),
  (11, '4521011', 'Fernando',     'Aguilar Rojas',     'fernando.aguilar@medired.mx',  '5510000011'),
  (12, '4521012', 'Ana',          'López Guerrero',    'ana.lopez@medired.mx',         '5510000012'),
  (13, '4521013', 'Miguel Ángel', 'Vargas Soto',       'miguel.vargas@medired.mx',     '5510000013'),
  (14, '4521014', 'Patricia',     'Herrera Luna',      'patricia.herrera@medired.mx',  '5510000014'),
  (15, '4521015', 'Roberto',      'Castañeda Ibarra',  'roberto.castaneda@medired.mx', '5510000015');

INSERT INTO medico_especialidad (id_medico, id_especialidad) VALUES
  (1, 1), (2, 1), (3, 1), (4, 3), (5, 3), (6, 4), (7, 4), (8, 5),
  (9, 6), (10, 6), (11, 7), (12, 2), (13, 2), (13, 1), (14, 8), (15, 7);

-- dia_semana ISO: 1=lun 2=mar 3=mié 4=jue 5=vie 6=sáb
INSERT INTO horario_atencion (id_horario, id_medico, id_consultorio, dia_semana, hora_inicio, hora_fin)
SELECT row_number() OVER (ORDER BY v.id_medico, v.id_consultorio, d), v.id_medico, v.id_consultorio, d, v.ini, v.fin
  FROM (VALUES
    ( 1,  1, ARRAY[1,2,3,4,5], time '08:00', time '14:00'),
    ( 2,  5, ARRAY[1,2,3,4,5], time '08:00', time '14:00'),
    ( 3,  9, ARRAY[1,2,3,4,5], time '08:00', time '14:00'),
    ( 4,  2, ARRAY[1,2,3,4,5], time '09:00', time '14:00'),
    ( 5,  6, ARRAY[1,3,5],     time '15:00', time '20:00'),
    ( 6,  3, ARRAY[1,3],       time '09:00', time '14:00'),
    ( 6,  7, ARRAY[2,4],       time '09:00', time '14:00'),
    ( 7, 10, ARRAY[1,2,3,4],   time '15:00', time '19:00'),
    ( 8,  4, ARRAY[2,4],       time '09:00', time '14:00'),
    ( 8, 11, ARRAY[6],         time '09:00', time '13:00'),
    ( 9,  8, ARRAY[1,2,3,4,5], time '09:00', time '14:00'),
    (10, 12, ARRAY[1,2,3,4,5], time '09:00', time '14:00'),
    (11,  1, ARRAY[1,2,3,4,5], time '15:00', time '20:00'),
    (12,  2, ARRAY[1,3],       time '15:00', time '20:00'),
    (12,  9, ARRAY[5],         time '15:00', time '20:00'),
    (13,  5, ARRAY[1,2,3,4,5], time '15:00', time '20:00'),
    (14,  3, ARRAY[2,4],       time '15:00', time '20:00'),
    (14, 11, ARRAY[1,3],       time '09:00', time '14:00'),
    (15,  7, ARRAY[1,3,5],     time '15:00', time '20:00')
  ) AS v(id_medico, id_consultorio, dias, ini, fin)
  CROSS JOIN LATERAL unnest(v.dias) AS d;

-- ---------------------------------------------------------------------
-- Usuarios de la app (bcrypt costo 10)
--   1 admin, 2-3 recepción, 4-18 médicos (id_usuario = id_medico + 3)
-- ---------------------------------------------------------------------
INSERT INTO usuario (id_usuario, username, password_hash, rol, id_medico) VALUES
  (1, 'admin',      crypt(:'demo_pw', gen_salt('bf', 10)), 'admin',     NULL),
  (2, 'recepcion1', crypt(:'demo_pw', gen_salt('bf', 10)), 'recepcion', NULL),
  (3, 'recepcion2', crypt(:'demo_pw', gen_salt('bf', 10)), 'recepcion', NULL);

INSERT INTO usuario (id_usuario, username, password_hash, rol, id_medico)
SELECT m.id_medico + 3,
       'dr.' || lower(translate(split_part(m.apellidos, ' ', 1), 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNaeiouun')),
       crypt(:'demo_pw', gen_salt('bf', 10)), 'medico', m.id_medico
  FROM medico m;

-- ---------------------------------------------------------------------
-- 100 pacientes generados de forma determinista
-- ---------------------------------------------------------------------
WITH n AS (
  SELECT i,
         (ARRAY['María','Guadalupe','Juana','Margarita','Verónica','Leticia','Rosa','Elena','Lucía','Daniela',
                'Fernanda','Alejandra','Mariana','Isabel','Carmen','Teresa','Patricia','Claudia','Silvia','Paola'])[(i * 7) % 20 + 1] AS nom_f,
         (ARRAY['José','Juan','Luis','Miguel','Francisco','Antonio','Alejandro','Pedro','Manuel','Ricardo',
                'Eduardo','Javier','Rafael','Arturo','Héctor','Sergio','Raúl','Óscar','Emilio','Tomás'])[(i * 7) % 20 + 1] AS nom_m,
         (ARRAY['García','Martínez','López','González','Rodríguez','Pérez','Sánchez','Ramírez','Cruz','Flores',
                'Gómez','Morales','Vázquez','Jiménez','Reyes','Díaz','Torres','Gutiérrez','Ruiz','Mendoza',
                'Aguilar','Ortiz','Moreno','Castillo','Romero','Álvarez','Chávez','Rivera','Juárez','Domínguez'])[(i * 11) % 30 + 1] AS ap1,
         (ARRAY['García','Martínez','López','González','Rodríguez','Pérez','Sánchez','Ramírez','Cruz','Flores',
                'Gómez','Morales','Vázquez','Jiménez','Reyes','Díaz','Torres','Gutiérrez','Ruiz','Mendoza',
                'Aguilar','Ortiz','Moreno','Castillo','Romero','Álvarez','Chávez','Rivera','Juárez','Domínguez'])[(i * 17 + 5) % 30 + 1] AS ap2,
         CASE WHEN i % 2 = 1 THEN 'F' ELSE 'M' END AS sexo,
         date '1948-01-01' + ((i * 2713) % 25500) AS nacimiento
    FROM generate_series(1, 100) AS i
), p AS (
  SELECT i, sexo, nacimiento, ap1, ap2,
         CASE WHEN sexo = 'F' THEN nom_f ELSE nom_m END AS nombre
    FROM n
), sin_acentos AS (
  SELECT p.*,
         upper(translate(ap1,    'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUXaeiouux')) AS a1,
         upper(translate(ap2,    'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUXaeiouux')) AS a2,
         upper(translate(nombre, 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUXaeiouux')) AS nm
    FROM p
)
INSERT INTO paciente (id_paciente, curp, nombre, apellidos, fecha_nacimiento, sexo, telefono, email)
SELECT i,
       -- CURP con la estructura oficial; los 2 últimos caracteres usan el id para ser únicos
       substr(a1, 1, 1) || coalesce(substring(substr(a1, 2) FROM '[AEIOU]'), 'X') || substr(a2, 1, 1) || substr(nm, 1, 1)
         || to_char(nacimiento, 'YYMMDD')
         || CASE sexo WHEN 'F' THEN 'M' ELSE 'H' END
         || 'DF'
         || coalesce(substring(substr(a1, 2) FROM '[B-DF-HJ-NP-TV-Z]'), 'X')
         || coalesce(substring(substr(a2, 2) FROM '[B-DF-HJ-NP-TV-Z]'), 'X')
         || coalesce(substring(substr(nm, 2) FROM '[B-DF-HJ-NP-TV-Z]'), 'X')
         || chr(65 + i / 10) || (i % 10)::text,
       nombre,
       ap1 || ' ' || ap2,
       nacimiento,
       sexo,
       '55' || lpad(((i * 7919) % 90000000 + 10000000)::text, 8, '0'),
       lower(translate(split_part(nombre, ' ', 1) || '.' || ap1, 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNaeiouun')) || i || '@correo.mx'
  FROM sin_acentos;

-- ---------------------------------------------------------------------
-- 500 citas: se toman bloques de 30 min de los horarios reales de cada
-- médico (así respetan RN-03), repartidos de forma uniforme en la ventana.
-- id_cita sigue el orden cronológico. El paciente se asigna con un paso de
-- 7 (coprimo con 100), así las citas a la misma hora nunca repiten
-- paciente (RN-02) y las exclusiones no se disparan.
-- ---------------------------------------------------------------------
CREATE TEMP TABLE tmp_cita AS
WITH dias AS (
  SELECT d::date AS fecha
    FROM generate_series(date '2026-09-21', date '2026-12-31', interval '1 day') AS d
   WHERE d::date NOT IN (date '2026-11-16', date '2026-12-25')        -- días festivos
), bloques AS (
  SELECT h.id_medico, h.id_consultorio,
         (d.fecha + h.hora_inicio + k * interval '30 minutes') AT TIME ZONE 'America/Mexico_City' AS inicio
    FROM horario_atencion h
    JOIN dias d ON extract(isodow FROM d.fecha) = h.dia_semana
   CROSS JOIN LATERAL generate_series(0, (extract(epoch FROM h.hora_fin - h.hora_inicio) / 1800)::int - 1) AS k
), numerados AS (
  SELECT b.*,
         row_number() OVER (PARTITION BY id_medico ORDER BY inicio) AS rn,
         count(*)     OVER (PARTITION BY id_medico)                 AS total,
         CASE WHEN id_medico <= 10 THEN 34 ELSE 32 END              AS cuota
    FROM bloques b
), elegidos AS (
  SELECT x.*
    FROM numerados x
    JOIN LATERAL generate_series(0, x.cuota - 1) AS j ON x.rn = 1 + (j * x.total) / x.cuota
)
SELECT row_number() OVER (ORDER BY inicio, id_medico)::int AS id_cita,
       id_medico, id_consultorio, inicio, inicio + interval '30 minutes' AS fin
  FROM elegidos;

INSERT INTO cita (id_cita, id_paciente, id_medico, id_consultorio, id_especialidad,
                  inicio, fin, estado, motivo, creada_por, creada_en)
SELECT t.id_cita,
       (t.id_cita * 7) % 100 + 1,
       t.id_medico,
       t.id_consultorio,
       CASE WHEN t.id_medico = 13 THEN (ARRAY[2, 1])[t.id_cita % 2 + 1]
            ELSE (SELECT min(me.id_especialidad) FROM medico_especialidad me WHERE me.id_medico = t.id_medico) END,
       t.inicio,
       t.fin,
       CASE WHEN t.inicio < timestamptz '2026-11-28 00:00 America/Mexico_City' OR t.id_cita % 3 = 0
            THEN 'confirmada'::estado_cita ELSE 'agendada'::estado_cita END,
       (ARRAY['Consulta de primera vez', 'Seguimiento', 'Revisión de estudios', 'Control de tratamiento',
              'Dolor persistente', 'Chequeo anual', 'Valoración prequirúrgica', 'Ajuste de medicamento'])[t.id_cita % 8 + 1],
       2 + t.id_cita % 2,
       t.inicio - interval '7 days' - (t.id_cita % 5) * interval '1 day'
  FROM tmp_cita t;

-- Cerrar las citas pasadas (las transiciones pasan por el trigger RN-04)
UPDATE cita SET estado = 'cancelada'
 WHERE id_cita % 10 = 0;
UPDATE cita SET estado = 'no_asistio'
 WHERE inicio < timestamptz '2026-11-28 00:00 America/Mexico_City' AND id_cita % 10 = 5;
UPDATE cita SET estado = 'atendida'
 WHERE inicio < timestamptz '2026-11-28 00:00 America/Mexico_City' AND estado = 'confirmada';

-- ---------------------------------------------------------------------
-- Cobros de las citas atendidas (las de id múltiplo de 7 quedan pendientes
-- para demostrar CU-07 y la concurrencia de cobro)
-- ---------------------------------------------------------------------
INSERT INTO cobro (id_cita, monto, metodo_pago, fecha, registrado_por)
SELECT c.id_cita,
       (ARRAY[500, 1200, 700, 1300, 900, 1000, 1100, 1000])[c.id_especialidad]::numeric(10,2),
       (ARRAY['efectivo', 'tarjeta', 'transferencia'])[c.id_cita % 3 + 1]::metodo_pago,
       c.fin + interval '10 minutes',
       2 + c.id_cita % 2
  FROM cita c
 WHERE c.estado = 'atendida' AND c.id_cita % 7 <> 0
 ORDER BY c.id_cita;

-- Respaldo inicial de ejemplo para el historial (RF-14)
INSERT INTO respaldo_log (motor, tipo, estado, solicitado_en, archivo, tamano_bytes, destino, inicio, fin, detalle, ejecutado_por)
VALUES ('postgres', 'programado', 'ok', timestamptz '2026-11-27 03:00 America/Mexico_City',
        'medired_pg_20261127_0300.dump', 245760, 'remoto:medired-respaldos/diarios',
        timestamptz '2026-11-27 03:00 America/Mexico_City', timestamptz '2026-11-27 03:00:04 America/Mexico_City',
        'Registro de ejemplo del seed', 'app_respaldo');

-- ---------------------------------------------------------------------
-- Alinear las secuencias de identidad con los ids explícitos
-- ---------------------------------------------------------------------
SELECT setval(pg_get_serial_sequence('especialidad', 'id_especialidad'), (SELECT max(id_especialidad) FROM especialidad));
SELECT setval(pg_get_serial_sequence('hospital', 'id_hospital'),         (SELECT max(id_hospital) FROM hospital));
SELECT setval(pg_get_serial_sequence('consultorio', 'id_consultorio'),   (SELECT max(id_consultorio) FROM consultorio));
SELECT setval(pg_get_serial_sequence('medico', 'id_medico'),             (SELECT max(id_medico) FROM medico));
SELECT setval(pg_get_serial_sequence('horario_atencion', 'id_horario'),  (SELECT max(id_horario) FROM horario_atencion));
SELECT setval(pg_get_serial_sequence('usuario', 'id_usuario'),           (SELECT max(id_usuario) FROM usuario));
SELECT setval(pg_get_serial_sequence('paciente', 'id_paciente'),         (SELECT max(id_paciente) FROM paciente));
SELECT setval(pg_get_serial_sequence('cita', 'id_cita'),                 (SELECT max(id_cita) FROM cita));

COMMIT;

ANALYZE;
