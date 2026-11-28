-- =====================================================================
-- Carga de VOLUMEN solo para medir eficiencia (base medired_perf).
-- NO se ejecuta en la base real. Agrega ~20 000 pacientes y ~200 000
-- citas históricas (2022-2025) para que los planes con y sin índice
-- muestren diferencias reales.
-- Los triggers se omiten con session_replication_role = replica para
-- cargar rápido; las restricciones de exclusión SÍ se validan.
-- =====================================================================
\set ON_ERROR_STOP on
SET timezone TO 'America/Mexico_City';
SET session_replication_role = replica;

INSERT INTO paciente (id_paciente, curp, nombre, apellidos, fecha_nacimiento, sexo)
SELECT i,
       'PERF' || to_char(date '1950-01-01' + (i % 25000), 'YYMMDD') || CASE WHEN i % 2 = 0 THEN 'H' ELSE 'M' END
         || 'DFXXX' || chr(65 + (i / 10) % 26) || (i % 10),
       (ARRAY['María','José','Juan','Guadalupe','Luis','Rosa','Miguel','Elena','Pedro','Lucía'])[i % 10 + 1],
       (ARRAY['García','Martínez','López','González','Rodríguez','Pérez','Sánchez','Ramírez','Cruz','Flores',
              'Gómez','Morales','Vázquez','Jiménez','Reyes','Díaz','Torres','Gutiérrez','Ruiz','Mendoza'])[(i * 7) % 20 + 1]
         || ' ' || (ARRAY['Aguilar','Ortiz','Moreno','Castillo','Romero','Álvarez','Chávez','Rivera','Juárez','Domínguez'])[(i * 3) % 10 + 1]
         || ' ' || i,
       date '1950-01-01' + (i % 25000),
       CASE WHEN i % 2 = 0 THEN 'M' ELSE 'F' END
  FROM generate_series(101, 20100) AS i;

-- 15 médicos x 16 bloques diarios x ~833 días hábiles ~= 200 000 citas.
-- En el bloque s los 15 médicos atienden a 15 pacientes distintos.
INSERT INTO cita (id_cita, id_paciente, id_medico, id_consultorio, id_especialidad, inicio, fin, estado, motivo, creada_en)
SELECT 100000 + n,
       101 + ((s * 15 + m) % 20000),
       m + 1,
       (SELECT min(h.id_consultorio) FROM horario_atencion h WHERE h.id_medico = m + 1),
       (SELECT min(me.id_especialidad) FROM medico_especialidad me WHERE me.id_medico = m + 1),
       ini, ini + interval '30 minutes',
       (ARRAY['atendida','atendida','atendida','atendida','atendida','atendida','atendida','cancelada','no_asistio','atendida'])[n % 10 + 1]::estado_cita,
       'Histórico', ini - interval '7 days'
  FROM (
    SELECT n, n % 15 AS m, n / 15 AS s,
           (date '2022-01-03' + ((n / 15) / 16 / 5) * 7 + ((n / 15) / 16) % 5   -- día hábil
              + time '08:00' + ((n / 15) % 16) * interval '30 minutes') AT TIME ZONE 'America/Mexico_City' AS ini
      FROM generate_series(0, 199999) AS n
  ) x;

INSERT INTO cobro (id_cita, monto, metodo_pago, fecha, registrado_por)
SELECT id_cita, 500 + (id_cita % 8) * 100, (ARRAY['efectivo','tarjeta','transferencia'])[id_cita % 3 + 1]::metodo_pago,
       fin + interval '10 minutes', 2
  FROM cita WHERE id_cita >= 100000 AND estado = 'atendida';

SET session_replication_role = origin;
SELECT setval(pg_get_serial_sequence('paciente', 'id_paciente'), (SELECT max(id_paciente) FROM paciente));
SELECT setval(pg_get_serial_sequence('cita', 'id_cita'), (SELECT max(id_cita) FROM cita));
VACUUM ANALYZE;
SELECT (SELECT count(*) FROM paciente) AS pacientes, (SELECT count(*) FROM cita) AS citas, (SELECT count(*) FROM cobro) AS cobros;
