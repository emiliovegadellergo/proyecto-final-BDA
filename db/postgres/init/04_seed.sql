-- =====================================================================
-- MediRed · 04_seed.sql : datos de prueba DETERMINISTAS
--   12 especialidades, 3 hospitales, 12 consultorios, 25 médicos,
--   horarios semanales, 28 usuarios, 3 000 pacientes y ~29 000 citas
--   (junio 2026 a febrero 2027) con sus cobros.
--
-- Los ids son fijos y se comparten con el seed de MongoDB
-- (db/seed/seed_pg.json se genera con db/postgres/herramientas/exportar_seed_json.sql).
--
-- Cómo se arma una agenda realista:
--   * Cada paciente tiene un médico de cabecera (pediatra si es menor de 15)
--     y, según su edad y sexo, algunos especialistas: ese es el "panel" de
--     cada médico.
--   * Las citas salen de los bloques de 30 min de horario_atencion (RN-03),
--     sin días festivos ni la semana de vacaciones de cada médico.
--   * Ocupación: ~85 % de los bloques antes del corte (2026-11-30); después
--     baja con la distancia: 80 % la primera semana, 65 %, 45 %, 22 % y 8 %
--     a partir de la octava semana.
--   * Cada médico recorre su panel en orden, así un paciente vuelve cada
--     tantas semanas como pacientes tenga el panel (seguimiento).
--   * Un paciente nunca queda en dos citas a la misma hora (RN-02).
--   * Antes del corte: ~86 % atendidas, 7 % no asistió, 7 % canceladas.
--     Después: agendadas o confirmadas (4 % canceladas).
--   * Cobro de cada atendida, salvo algunas recientes que quedan pendientes.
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

-- Número pseudoaleatorio determinista en [0, 1) a partir de un texto
CREATE FUNCTION pg_temp.azar(t text) RETURNS double precision
LANGUAGE sql IMMUTABLE AS
$$ SELECT ('x' || substr(md5(t), 1, 8))::bit(32)::bigint / 4294967296.0 $$;

-- ---------------------------------------------------------------------
-- Catálogos
-- ---------------------------------------------------------------------
INSERT INTO especialidad (id_especialidad, nombre) VALUES
  ( 1, 'Medicina General'),
  ( 2, 'Cardiología'),
  ( 3, 'Pediatría'),
  ( 4, 'Neurología'),
  ( 5, 'Dermatología'),
  ( 6, 'Ginecología y Obstetricia'),
  ( 7, 'Traumatología y Ortopedia'),
  ( 8, 'Endocrinología'),
  ( 9, 'Gastroenterología'),
  (10, 'Neumología'),
  (11, 'Oftalmología'),
  (12, 'Psiquiatría');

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
  (15, '4521015', 'Roberto',      'Castañeda Ibarra',  'roberto.castaneda@medired.mx', '5510000015'),
  (16, '4521016', 'Alejandro',    'Domínguez Reyes',   'alejandro.dominguez@medired.mx', '5510000016'),
  (17, '4521017', 'Claudia',      'Ibarra Montes',     'claudia.ibarra@medired.mx',    '5510000017'),
  (18, '4521018', 'Natalia',      'Ponce Arellano',    'natalia.ponce@medired.mx',     '5510000018'),
  (19, '4521019', 'Héctor',       'Villalobos Garza',  'hector.villalobos@medired.mx', '5510000019'),
  (20, '4521020', 'Mónica',       'Esquivel Lara',     'monica.esquivel@medired.mx',   '5510000020'),
  (21, '4521021', 'Arturo',       'Zamora Quiroz',     'arturo.zamora@medired.mx',     '5510000021'),
  (22, '4521022', 'Lorena',       'Beltrán Ochoa',     'lorena.beltran@medired.mx',    '5510000022'),
  (23, '4521023', 'Emiliano',     'Cervantes Rubio',   'emiliano.cervantes@medired.mx', '5510000023'),
  (24, '4521024', 'Daniela',      'Fuentes Robles',    'daniela.fuentes@medired.mx',   '5510000024'),
  (25, '4521025', 'Raúl',         'Pacheco Lozano',    'raul.pacheco@medired.mx',      '5510000025');

INSERT INTO medico_especialidad (id_medico, id_especialidad) VALUES
  (1, 1), (2, 1), (3, 1), (4, 3), (5, 3), (6, 4), (7, 4), (8, 5),
  (9, 6), (10, 6), (11, 7), (12, 2), (13, 2), (13, 1), (14, 8), (15, 7),
  (16, 1), (17, 1), (18, 3), (19, 9), (20, 9), (21, 10), (22, 11), (23, 12),
  (24, 2), (25, 8);

-- dia_semana ISO: 1=lun 2=mar 3=mié 4=jue 5=vie 6=sáb
-- Los médicos 1 a 15 conservan sus horarios originales (las pruebas los usan).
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
    (15,  7, ARRAY[1,3,5],     time '15:00', time '20:00'),
    (16,  6, ARRAY[1,2,3,4,5], time '08:00', time '14:00'),
    (17, 10, ARRAY[1,2,3,4,5], time '08:00', time '14:00'),
    (17, 10, ARRAY[6],         time '14:30', time '18:30'),
    (18,  4, ARRAY[1,2,3,4,5], time '15:00', time '20:00'),
    (19,  3, ARRAY[2,4],       time '09:00', time '14:00'),
    (19,  8, ARRAY[1,5],       time '15:00', time '20:00'),
    (20, 11, ARRAY[2,4],       time '09:00', time '14:00'),
    (21,  8, ARRAY[2,3,4],     time '15:00', time '20:00'),
    (22,  4, ARRAY[1,3,5],     time '09:00', time '14:00'),
    (22, 12, ARRAY[2,4],       time '15:00', time '20:00'),
    (23, 11, ARRAY[1,3,5],     time '15:00', time '20:00'),
    (24,  9, ARRAY[1,2,3,4],   time '15:00', time '20:00'),
    (25,  7, ARRAY[1,3,5],     time '09:00', time '14:00'),
    (25, 12, ARRAY[1,3,5],     time '15:00', time '20:00')
  ) AS v(id_medico, id_consultorio, dias, ini, fin)
  CROSS JOIN LATERAL unnest(v.dias) AS d;

-- ---------------------------------------------------------------------
-- Usuarios de la app (bcrypt costo 10)
--   1 admin, 2-3 recepción, 4-28 médicos (id_usuario = id_medico + 3)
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
-- 3 000 pacientes generados de forma determinista.
-- Los primeros 100 son los mismos de la versión anterior del seed.
-- ---------------------------------------------------------------------
WITH n AS (
  SELECT i,
         CASE WHEN i <= 100 THEN
           (ARRAY['María','Guadalupe','Juana','Margarita','Verónica','Leticia','Rosa','Elena','Lucía','Daniela',
                  'Fernanda','Alejandra','Mariana','Isabel','Carmen','Teresa','Patricia','Claudia','Silvia','Paola'])[(i * 7) % 20 + 1]
         ELSE
           (ARRAY['María','Guadalupe','Juana','Margarita','Verónica','Leticia','Rosa','Elena','Lucía','Daniela',
                  'Fernanda','Alejandra','Mariana','Isabel','Carmen','Teresa','Patricia','Claudia','Silvia','Paola',
                  'Ximena','Valentina','Regina','Renata','Camila','Sofía','Andrea','Karla','Gabriela','Adriana',
                  'Beatriz','Lorena','Mónica','Rocío','Sandra','Yolanda','Irma','Ana Laura','Natalia','Victoria'])[1 + floor(pg_temp.azar('nf' || i) * 40)::int]
         END AS nom_f,
         CASE WHEN i <= 100 THEN
           (ARRAY['José','Juan','Luis','Miguel','Francisco','Antonio','Alejandro','Pedro','Manuel','Ricardo',
                  'Eduardo','Javier','Rafael','Arturo','Héctor','Sergio','Raúl','Óscar','Emilio','Tomás'])[(i * 7) % 20 + 1]
         ELSE
           (ARRAY['José','Juan','Luis','Miguel','Francisco','Antonio','Alejandro','Pedro','Manuel','Ricardo',
                  'Eduardo','Javier','Rafael','Arturo','Héctor','Sergio','Raúl','Óscar','Emilio','Tomás',
                  'Santiago','Mateo','Sebastián','Diego','Daniel','Gael','Leonardo','Iker','Rodrigo','Andrés',
                  'Fernando','Jorge','Alberto','Enrique','Ernesto','Ignacio','Joaquín','Martín','Rubén','Salvador'])[1 + floor(pg_temp.azar('nm' || i) * 40)::int]
         END AS nom_m,
         (ARRAY['García','Martínez','López','González','Rodríguez','Pérez','Sánchez','Ramírez','Cruz','Flores',
                'Gómez','Morales','Vázquez','Jiménez','Reyes','Díaz','Torres','Gutiérrez','Ruiz','Mendoza',
                'Aguilar','Ortiz','Moreno','Castillo','Romero','Álvarez','Chávez','Rivera','Juárez','Domínguez',
                'Herrera','Medina','Castro','Vargas','Ramos','Guzmán','Salazar','Rojas','Navarro','Delgado',
                'Contreras','Luna','Ríos','Mejía','Acosta','Cabrera','Campos','Vega','Soto','Fuentes',
                'Cortés','Peña','Estrada','Ávila','Ibarra','Lara','Miranda','Robles','Sandoval','Valdez'])
           [CASE WHEN i <= 100 THEN (i * 11) % 30 + 1 ELSE 1 + floor(pg_temp.azar('a1' || i) * 60)::int END] AS ap1,
         (ARRAY['García','Martínez','López','González','Rodríguez','Pérez','Sánchez','Ramírez','Cruz','Flores',
                'Gómez','Morales','Vázquez','Jiménez','Reyes','Díaz','Torres','Gutiérrez','Ruiz','Mendoza',
                'Aguilar','Ortiz','Moreno','Castillo','Romero','Álvarez','Chávez','Rivera','Juárez','Domínguez',
                'Herrera','Medina','Castro','Vargas','Ramos','Guzmán','Salazar','Rojas','Navarro','Delgado',
                'Contreras','Luna','Ríos','Mejía','Acosta','Cabrera','Campos','Vega','Soto','Fuentes',
                'Cortés','Peña','Estrada','Ávila','Ibarra','Lara','Miranda','Robles','Sandoval','Valdez'])
           [CASE WHEN i <= 100 THEN (i * 17 + 5) % 30 + 1 ELSE 1 + floor(pg_temp.azar('a2' || i) * 60)::int END] AS ap2,
         CASE WHEN i % 2 = 1 THEN 'F' ELSE 'M' END AS sexo,
         -- fechas distintas por paciente (pasos coprimos): edades de 2 a 86 años
         CASE WHEN i <= 100 THEN date '1948-01-01' + ((i * 2713) % 25500)
              ELSE date '1940-01-01' + ((i * 7919) % 31000) END AS nacimiento
    FROM generate_series(1, 3000) AS i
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
         || chr(65 + (i / 10) % 26) || (i % 10)::text,
       nombre,
       ap1 || ' ' || ap2,
       nacimiento,
       sexo,
       '55' || lpad(((i * 7919) % 90000000 + 10000000)::text, 8, '0'),
       lower(translate(split_part(nombre, ' ', 1) || '.' || ap1, 'ÁÉÍÓÚÜÑáéíóúüñ', 'AEIOUUNaeiouun')) || i || '@correo.mx'
  FROM sin_acentos;

-- ---------------------------------------------------------------------
-- Paneles: qué pacientes atiende cada médico y con qué especialidad.
--   Menores de 15: un pediatra. Adultos: un médico general.
--   Especialistas según probabilidad (más alta con la edad en cardiología,
--   endocrinología, neumología, oftalmología y traumatología).
-- ---------------------------------------------------------------------
CREATE TEMP TABLE tmp_paciente AS
SELECT id_paciente, sexo, extract(year FROM age(date '2026-11-30', fecha_nacimiento))::int AS edad
  FROM paciente;

CREATE TEMP TABLE tmp_panel AS
-- medicos/pesos: el médico se elige en proporción a sus horas de consulta,
-- y p se calibró para que cada paciente tenga de 3 a 6 citas en el periodo.
WITH reglas (id_especialidad, medicos, pesos, sexo, edad_min, edad_max, p, edad_extra, p_extra) AS (VALUES
  ( 1, ARRAY[1, 2, 3, 13, 16, 17], ARRAY[1.0, 1.0, 1.0, 0.5, 1.0, 1.15], NULL, 15, 200, 1.00, 200, 0.00),
  ( 3, ARRAY[4, 5, 18],     ARRAY[1.0, 0.6, 1.0], NULL,  0,  14, 1.00, 200, 0.00),
  ( 2, ARRAY[12, 13, 24],   ARRAY[0.75, 0.5, 1.0], NULL, 18, 200, 0.08,  45, 0.22),
  ( 8, ARRAY[14, 25],       ARRAY[0.67, 1.0],     NULL, 12, 200, 0.12,  40, 0.12),
  ( 4, ARRAY[6, 7],         ARRAY[1.2, 1.0],      NULL,  5, 200, 0.10,  60, 0.08),
  ( 5, ARRAY[8],            ARRAY[1.0],           NULL,  0, 200, 0.08, 200, 0.00),
  ( 6, ARRAY[9, 10],        ARRAY[1.0, 1.0],      'F',  15,  75, 0.40, 200, 0.00),
  ( 7, ARRAY[11, 15],       ARRAY[1.7, 1.0],      NULL,  5, 200, 0.10,  55, 0.08),
  ( 9, ARRAY[19, 20],       ARRAY[2.0, 1.0],      NULL, 15, 200, 0.13, 200, 0.00),
  (10, ARRAY[21],           ARRAY[1.0],           NULL,  0, 200, 0.04,  60, 0.06),
  (11, ARRAY[22],           ARRAY[1.0],           NULL,  0, 200, 0.06,  50, 0.10),
  (12, ARRAY[23],           ARRAY[1.0],           NULL, 15, 200, 0.06, 200, 0.00)
), elegibles AS (
  SELECT r.*, p.id_paciente,
         pg_temp.azar('med' || r.id_especialidad || '-' || p.id_paciente)
           * (SELECT sum(w) FROM unnest(r.pesos) w) AS u
    FROM reglas r
    JOIN tmp_paciente p
      ON p.edad BETWEEN r.edad_min AND r.edad_max
     AND (r.sexo IS NULL OR p.sexo = r.sexo)
   WHERE pg_temp.azar('esp' || r.id_especialidad || '-' || p.id_paciente)
         < r.p + CASE WHEN p.edad >= r.edad_extra THEN r.p_extra ELSE 0 END
)
SELECT (SELECT x.m
          FROM (SELECT m, sum(w) OVER (ORDER BY o) AS acumulado
                  FROM unnest(e.medicos, e.pesos) WITH ORDINALITY AS z(m, w, o)) x
         WHERE x.acumulado >= e.u
         ORDER BY x.acumulado LIMIT 1) AS id_medico,
       e.id_especialidad, e.id_paciente
  FROM elegibles e;

-- Orden de visita dentro de cada panel (k = 0 .. n-1)
CREATE TEMP TABLE tmp_panel_orden AS
SELECT id_medico, id_especialidad, id_paciente,
       (row_number() OVER w - 1)::int AS k,
       count(*) OVER (PARTITION BY id_medico)::int AS n
  FROM tmp_panel
WINDOW w AS (PARTITION BY id_medico ORDER BY pg_temp.azar('orden' || id_medico || '-' || id_paciente), id_paciente);
CREATE INDEX ON tmp_panel_orden (id_medico, k);

-- ---------------------------------------------------------------------
-- Citas: bloques de 30 min de los horarios reales (RN-03) entre el
-- 2026-06-01 y el 2027-02-27, sin festivos ni vacaciones.
-- ---------------------------------------------------------------------
CREATE TEMP TABLE tmp_bloque AS
WITH dias AS (
  SELECT d::date AS fecha
    FROM generate_series(date '2026-06-01', date '2027-02-27', interval '1 day') AS d
   WHERE d::date NOT IN (date '2026-09-16', date '2026-11-16', date '2026-12-25',
                         date '2027-01-01', date '2027-02-01')          -- días festivos
), bloques AS (
  SELECT h.id_medico, h.id_consultorio, d.fecha,
         (d.fecha + h.hora_inicio + k * interval '30 minutes') AT TIME ZONE 'America/Mexico_City' AS inicio
    FROM horario_atencion h
    JOIN dias d ON extract(isodow FROM d.fecha) = h.dia_semana
   CROSS JOIN LATERAL generate_series(0, (extract(epoch FROM h.hora_fin - h.hora_inicio) / 1800)::int - 1) AS k
   -- una semana de vacaciones por médico entre julio y agosto
   WHERE d.fecha NOT BETWEEN date '2026-07-06' + ((h.id_medico * 3) % 8) * 7
                         AND date '2026-07-06' + ((h.id_medico * 3) % 8) * 7 + 6
)
SELECT b.*, b.fecha - date '2026-11-30' AS dias_al_corte
  FROM bloques b
 WHERE pg_temp.azar('ocupa' || b.id_medico || '-' || b.inicio)
       < CASE WHEN b.fecha < date '2026-11-30'                 THEN 0.85
              WHEN b.fecha < date '2026-11-30' + 7             THEN 0.80
              WHEN b.fecha < date '2026-11-30' + 14            THEN 0.65
              WHEN b.fecha < date '2026-11-30' + 28            THEN 0.45
              WHEN b.fecha < date '2026-11-30' + 56            THEN 0.22
              ELSE 0.08 END;

-- Paciente del panel en turno (round robin) y descarte de choques del paciente (RN-02)
CREATE TEMP TABLE tmp_cita AS
WITH numerados AS (
  SELECT b.*, (row_number() OVER (PARTITION BY b.id_medico ORDER BY b.inicio) - 1)::int AS j
    FROM tmp_bloque b
), asignados AS (
  SELECT x.id_medico, x.id_consultorio, x.inicio, x.dias_al_corte, po.id_paciente, po.id_especialidad
    FROM numerados x
    JOIN LATERAL (SELECT max(n) AS n FROM tmp_panel_orden WHERE id_medico = x.id_medico) t ON true
    JOIN tmp_panel_orden po ON po.id_medico = x.id_medico AND po.k = x.j % t.n
), sin_choque AS (
  SELECT a.*, row_number() OVER (PARTITION BY id_paciente, inicio ORDER BY id_medico) AS rep
    FROM asignados a
)
SELECT row_number() OVER (ORDER BY inicio, id_medico)::int AS id_cita,
       id_medico, id_consultorio, id_especialidad, id_paciente, inicio,
       inicio + interval '30 minutes' AS fin, dias_al_corte,
       row_number() OVER (PARTITION BY id_paciente, id_medico ORDER BY inicio) = 1 AS primera_vez
  FROM sin_choque
 WHERE rep = 1;

-- Destino de cada cita (estado final que tendrá en el seed)
ALTER TABLE tmp_cita ADD COLUMN destino estado_cita;
UPDATE tmp_cita t
   SET destino = CASE
         WHEN t.dias_al_corte < 0 THEN
           CASE WHEN a < 0.07 THEN 'cancelada' WHEN a < 0.14 THEN 'no_asistio' ELSE 'atendida' END
         ELSE
           CASE WHEN a < 0.04 THEN 'cancelada'
                WHEN (t.dias_al_corte < 3 AND a < 0.85) OR a < 0.30 THEN 'confirmada'
                ELSE 'agendada' END
       END::estado_cita
  FROM (SELECT id_cita, pg_temp.azar('estado' || id_cita) AS a FROM tmp_cita) z
 WHERE z.id_cita = t.id_cita;

INSERT INTO cita (id_cita, id_paciente, id_medico, id_consultorio, id_especialidad,
                  inicio, fin, estado, motivo, creada_por, creada_en)
SELECT t.id_cita,
       t.id_paciente,
       t.id_medico,
       t.id_consultorio,
       t.id_especialidad,
       t.inicio,
       t.fin,
       CASE WHEN t.destino IN ('atendida', 'confirmada') THEN 'confirmada' ELSE 'agendada' END::estado_cita,
       CASE WHEN t.primera_vez THEN 'Consulta de primera vez'
            ELSE (ARRAY['Seguimiento', 'Revisión de estudios', 'Control de tratamiento', 'Dolor persistente',
                        'Chequeo anual', 'Valoración prequirúrgica', 'Ajuste de medicamento', 'Seguimiento'])[t.id_cita % 8 + 1] END,
       2 + t.id_cita % 2,
       least(t.inicio - (1 + floor(pg_temp.azar('alta' || t.id_cita) * 28)::int) * interval '1 day',
             timestamptz '2026-11-28 13:00 America/Mexico_City' - floor(pg_temp.azar('alta' || t.id_cita) * 20)::int * interval '1 day')
  FROM tmp_cita t
 ORDER BY t.id_cita;

-- Cerrar las citas (las transiciones pasan por el trigger RN-04)
UPDATE cita c SET estado = t.destino
  FROM tmp_cita t
 WHERE t.id_cita = c.id_cita AND t.destino IN ('cancelada', 'no_asistio', 'atendida');

-- ---------------------------------------------------------------------
-- Cobros de las citas atendidas. Quedan pendientes algunas de los últimos
-- días y unas pocas antiguas (para demostrar CU-07 y la concurrencia de cobro).
-- ---------------------------------------------------------------------
INSERT INTO cobro (id_cita, monto, metodo_pago, fecha, registrado_por)
SELECT c.id_cita,
       (ARRAY[500, 1200, 700, 1300, 900, 1000, 1100, 1000, 1100, 1000, 900, 1200])[c.id_especialidad]::numeric(10,2),
       (ARRAY['efectivo', 'tarjeta', 'tarjeta', 'transferencia'])[c.id_cita % 4 + 1]::metodo_pago,
       c.fin + interval '10 minutes',
       2 + c.id_cita % 2
  FROM cita c
 WHERE c.estado = 'atendida'
   AND NOT (c.inicio >= timestamptz '2026-11-26 00:00 America/Mexico_City' AND pg_temp.azar('cobro' || c.id_cita) < 0.40)
   AND pg_temp.azar('cobro' || c.id_cita) >= 0.005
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
