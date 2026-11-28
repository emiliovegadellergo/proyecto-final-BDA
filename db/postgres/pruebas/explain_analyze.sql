-- =====================================================================
-- Evidencia de eficiencia (RNF-06): mismas consultas SIN y CON índices.
-- Se ejecuta en medired_perf (ver eficiencia.sh), nunca en la real.
-- =====================================================================
\set ON_ERROR_STOP on
SET timezone TO 'America/Mexico_City';
SET max_parallel_workers_per_gather = 0;   -- planes más fáciles de leer
\pset pager off

\echo '################ FASE 1: SIN índices secundarios ################'
DROP INDEX ix_cita_medico_inicio, ix_cita_paciente_inicio, ix_cita_especialidad_inicio,
           ix_cobro_fecha, ix_paciente_apellidos_nombre;
ANALYZE;
\ir explain_consultas.sql

\echo '################ FASE 2: CON índices (definidos en 02_objetos.sql) ################'
CREATE INDEX ix_cita_medico_inicio       ON cita (id_medico, inicio);
CREATE INDEX ix_cita_paciente_inicio     ON cita (id_paciente, inicio);
CREATE INDEX ix_cita_especialidad_inicio ON cita (id_especialidad, inicio);
CREATE INDEX ix_cobro_fecha ON cobro (((fecha AT TIME ZONE 'America/Mexico_City')::date)) INCLUDE (monto, metodo_pago);
CREATE INDEX ix_paciente_apellidos_nombre
  ON paciente (lower(apellidos) text_pattern_ops, lower(nombre) text_pattern_ops);
VACUUM ANALYZE;
\ir explain_consultas.sql
