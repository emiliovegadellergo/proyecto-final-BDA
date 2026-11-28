-- Consultas frecuentes de la app (necesidades de información)
\echo '--- Q1 Agenda del día de un médico (RF-05)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id_cita, hora_inicio, paciente, estado
  FROM v_agenda_dia
 WHERE id_medico = 7 AND inicio >= DATE '2024-06-10' AND inicio < DATE '2024-06-11'
 ORDER BY inicio;

\echo '--- Q2 Historial de citas de un paciente (RF-08)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT c.id_cita, c.inicio, c.estado, m.apellidos AS medico
  FROM cita c JOIN medico m USING (id_medico)
 WHERE c.id_paciente = 4321
 ORDER BY c.inicio DESC;

\echo '--- Q3 Ingresos de un mes (RF-12, v_ingresos_periodo)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT fecha, total, num_cobros
  FROM v_ingresos_periodo
 WHERE fecha BETWEEN DATE '2024-03-01' AND DATE '2024-03-31'
 ORDER BY fecha;

\echo '--- Q4 Búsqueda de paciente por apellidos y nombre (RF-02)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT id_paciente, nombre, apellidos
  FROM paciente
 WHERE lower(apellidos) LIKE 'gómez%' AND lower(nombre) LIKE 'mar%';

\echo '--- Q5 Citas por especialidad en un trimestre (RF-12)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT e.nombre, count(*) AS citas
  FROM cita c JOIN especialidad e USING (id_especialidad)
 WHERE c.id_especialidad = 4 AND c.inicio >= DATE '2024-01-01' AND c.inicio < DATE '2024-04-01'
 GROUP BY e.nombre;
