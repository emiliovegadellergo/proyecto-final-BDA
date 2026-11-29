-- Exporta los datos maestros del seed de PostgreSQL como JSON para que el
-- seed de MongoDB (db/mongo/init/03_seed.*) use exactamente los mismos ids.
-- Córrelo sobre una base recién sembrada (sin citas agregadas por la app).
-- Sale en una sola línea (~5 MB); el generador de MongoDB lo lee igual.
-- Uso:  psql -X -q -At -d medired -f exportar_seed_json.sql > db/seed/seed_pg.json
SET timezone TO 'America/Mexico_City';
SELECT jsonb_build_object(
  'generado_por', 'db/postgres/init/04_seed.sql',
  'zona_horaria', 'America/Mexico_City',
  'especialidades', (SELECT jsonb_agg(jsonb_build_object('id_especialidad', id_especialidad, 'nombre', nombre) ORDER BY id_especialidad) FROM especialidad),
  'hospitales', (SELECT jsonb_agg(jsonb_build_object('id_hospital', id_hospital, 'nombre', nombre, 'direccion', direccion, 'ciudad', ciudad) ORDER BY id_hospital) FROM hospital),
  'consultorios', (SELECT jsonb_agg(jsonb_build_object('id_consultorio', id_consultorio, 'id_hospital', id_hospital, 'numero', numero, 'piso', piso) ORDER BY id_consultorio) FROM consultorio),
  'medicos', (SELECT jsonb_agg(jsonb_build_object(
        'id_medico', m.id_medico, 'nombre', m.nombre, 'apellidos', m.apellidos,
        'cedula_profesional', m.cedula_profesional, 'email', m.email,
        'id_usuario', u.id_usuario, 'username', u.username,
        'especialidades', (SELECT jsonb_agg(me.id_especialidad ORDER BY me.id_especialidad) FROM medico_especialidad me WHERE me.id_medico = m.id_medico),
        'especialidades_nombre', (SELECT jsonb_agg(e.nombre ORDER BY e.id_especialidad) FROM medico_especialidad me JOIN especialidad e USING (id_especialidad) WHERE me.id_medico = m.id_medico),
        'horarios', (SELECT jsonb_agg(jsonb_build_object('id_consultorio', h.id_consultorio, 'id_hospital', c.id_hospital,
                        'dia_semana', h.dia_semana, 'hora_inicio', to_char(h.hora_inicio, 'HH24:MI'), 'hora_fin', to_char(h.hora_fin, 'HH24:MI'))
                        ORDER BY h.dia_semana, h.hora_inicio)
                       FROM horario_atencion h JOIN consultorio c USING (id_consultorio) WHERE h.id_medico = m.id_medico)
      ) ORDER BY m.id_medico) FROM medico m LEFT JOIN usuario u ON u.id_medico = m.id_medico),
  'usuarios', (SELECT jsonb_agg(jsonb_build_object('id_usuario', id_usuario, 'username', username, 'rol', rol, 'id_medico', id_medico) ORDER BY id_usuario) FROM usuario),
  'pacientes', (SELECT jsonb_agg(jsonb_build_object('id_paciente', id_paciente, 'curp', curp, 'nombre', nombre, 'apellidos', apellidos,
        'fecha_nacimiento', fecha_nacimiento, 'sexo', sexo, 'telefono', telefono, 'email', email) ORDER BY id_paciente) FROM paciente),
  'citas_atendidas', (SELECT jsonb_agg(jsonb_build_object('id_cita', id_cita, 'id_paciente', id_paciente, 'id_medico', id_medico,
        'id_especialidad', id_especialidad, 'id_consultorio', id_consultorio,
        'inicio', to_char(inicio, 'YYYY-MM-DD"T"HH24:MI:SSOF":00"'), 'fin', to_char(fin, 'YYYY-MM-DD"T"HH24:MI:SSOF":00"'),
        'motivo', motivo) ORDER BY id_cita) FROM cita WHERE estado = 'atendida'),
  'resumen_citas', (SELECT jsonb_object_agg(estado, n) FROM (SELECT estado::text, count(*) n FROM cita GROUP BY 1) s)
)::text;
