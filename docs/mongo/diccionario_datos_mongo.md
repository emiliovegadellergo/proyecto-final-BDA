# Diccionario de datos · MongoDB (base `medired`)

MongoDB 7, replica set `rs0`. Cinco colecciones y una vista. Cada colección tiene un validador `$jsonSchema` con `validationLevel: strict` y `validationAction: error` (`db/mongo/init/01_colecciones.js`), así que un documento que no cumple esta tabla es rechazado por la base, no por la app. Ninguna colección acepta campos fuera de los listados (`additionalProperties: false`), salvo `consultas.campos_especialidad`, que es libre a propósito.

Convenciones: **Req.** = obligatorio. `int` acepta int32 o int64. Todas las fechas son BSON `date` en UTC. Los ids `paciente_id`, `medico_id`, `cita_id` y `hospital_id` son los mismos enteros que en PostgreSQL (la llave que comparten las dos bases).

## expedientes

Un documento por paciente con lo clínico que cambia poco. Las consultas van en su propia colección para que el expediente no crezca sin límite (tope de 16 MB por documento).

| Campo | Tipo | Req. | Descripción y reglas |
| --- | --- | --- | --- |
| `_id` | objectId | sí | Identificador del expediente |
| `paciente_id` | int ≥ 1 | sí | `paciente.id_paciente` de PostgreSQL. Único (`ux_paciente`) |
| `nombre_paciente` | string 1–160 | sí | Copia del nombre; la fuente oficial es PostgreSQL |
| `datos_generales.fecha_nacimiento` | date | sí | Fecha de nacimiento |
| `datos_generales.sexo` | enum `F`, `M`, `X` | sí | Sexo registrado |
| `datos_generales.tipo_sangre` | enum `A+` … `O-` o null | no | Grupo y Rh |
| `antecedentes.alergias[]` | array de objetos | sí | `{sustancia` (req.), `reaccion`, `severidad`: leve, moderada, grave`}` |
| `antecedentes.cronicas[]` | array de objetos | sí | `{cie10` (req., patrón CIE-10), `descripcion` (req.), `desde}` |
| `antecedentes.quirurgicos[]` | array de objetos | sí | `{procedimiento` (req.), `fecha}` |
| `antecedentes.familiares[]` | array de objetos | sí | `{parentesco, padecimiento}` ambos req. |
| `acceso[]` | array de objetos | sí | Médicos que pueden leer el expediente (RN-07, RN-08) |
| `acceso[].medico_id` | int ≥ 1 | sí | Médico con acceso |
| `acceso[].motivo` | enum `tratante`, `referencia` | sí | Por qué tiene acceso |
| `acceso[].referencia_id` | objectId o null | no | Referencia que dio el acceso |
| `acceso[].desde` | date | sí | Desde cuándo |
| `creado_en`, `actualizado_en` | date | sí | Sellos de tiempo |
| `version` | int ≥ 1 | sí | Control optimista: todo update filtra por la versión leída y la incrementa |

Índices: `ux_paciente {paciente_id}` único; `ix_acceso_medico {acceso.medico_id, nombre_paciente}` para "mis pacientes".

## consultas

Una consulta atendida, con nota SOAP. Las notas no se borran (RN-11): una corrección es un documento nuevo que apunta a la versión anterior con `reemplaza_a`, y la anterior queda en estado `reemplazada`.

| Campo | Tipo | Req. | Descripción y reglas |
| --- | --- | --- | --- |
| `_id` | objectId | sí | Identificador de la consulta |
| `expediente_id` | objectId | sí | `_id` del expediente |
| `paciente_id` | int ≥ 1 | sí | Paciente (PostgreSQL) |
| `medico_id` | int ≥ 1 | sí | Médico que atendió (RN-06) |
| `cita_id` | int ≥ 1 | sí | `cita.id_cita` de PostgreSQL |
| `especialidad` | string 1–80 | sí | Nombre de la especialidad de la cita |
| `fecha` | date | sí | Inicio de la cita |
| `signos_vitales` | objeto | no | `ta_sistolica` 40–300, `ta_diastolica` 20–200, `fc` 20–250, `fr` 5–80, `temp_c` 30–45, `spo2` 50–100, `peso_kg` 0.3–400, `talla_cm` 20–250 |
| `nota.subjetivo`, `nota.objetivo`, `nota.analisis`, `nota.plan` | string 1–5000 | sí | Nota en formato SOAP |
| `diagnosticos[]` | array, mínimo 1 | sí | `{cie10` patrón `^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$`, `descripcion}` |
| `receta[]` | array de objetos | no | `{medicamento, dosis, frecuencia` req., `duracion}` |
| `estudios[]` | array de objetos | no | `{tipo`: laboratorio, imagen, gabinete; `nombre` req.; `resultado}` |
| `campos_especialidad` | objeto libre | no | Lo flexible: cardiología guarda fracción de eyección y ECG; pediatría percentiles; endocrinología HbA1c, etc. |
| `estado` | enum `pendiente_sincronizar`, `sincronizada`, `reemplazada` | sí | `pendiente_sincronizar` mientras PostgreSQL no marque la cita como atendida |
| `version` | int ≥ 1 | sí | Control optimista |
| `reemplaza_a` | objectId o null | sí | Versión anterior de la nota (RN-11) |
| `creada_en` | date | sí | Momento de captura |

Índices: `ix_historial {paciente_id, fecha -1}`; `ix_diagnostico {diagnosticos.cie10, paciente_id}`; `ix_medico_fecha {medico_id, fecha -1}`; `ux_cita_vigente {cita_id}` único parcial (solo estados vigentes: una nota vigente por cita); `ix_pendientes {estado, creada_en}` parcial para el proceso de reintento.

## medicos_red

Un médico como nodo de la red de referencias. `_id` es el `id_medico` de PostgreSQL.

| Campo | Tipo | Req. | Descripción y reglas |
| --- | --- | --- | --- |
| `_id` | int ≥ 1 | sí | `medico.id_medico` |
| `nombre` | string 1–160 | sí | Copia del nombre completo |
| `especialidades[]` | array de string, mínimo 1, sin repetidos | sí | Nombres de especialidad |
| `ubicaciones[]` | array de objetos | sí | `{hospital_id, hospital, consultorio, dias[]}` todos req.; `dias` en `Lun` … `Dom` sin repetidos |
| `conexiones[]` | array de objetos | sí | Aristas salientes del grafo |
| `conexiones[].medico_id` | int ≥ 1 | sí | Médico conectado. Regla `$expr`: no puede ser el propio `_id` |
| `conexiones[].tipo` | enum `colega`, `refiere_a` | sí | `colega` se guarda en ambos sentidos; `refiere_a` es dirigida |
| `conexiones[].desde` | date | sí | Desde cuándo |
| `activo` | bool | sí | `$graphLookup` solo recorre médicos activos |
| `actualizado_en` | date | sí | Último cambio |

Índices: `ix_especialidad {especialidades}`; `ix_hospital {ubicaciones.hospital_id}`; `ix_conexiones {conexiones.medico_id}` (quién me tiene en su red). `especialidades` y `ubicaciones` son arreglos, y MongoDB no permite un índice compuesto sobre dos arreglos del mismo documento ("parallel arrays"), por eso van en índices separados.

## referencias

Un paciente referido de un médico a otro de su red (RN-08).

| Campo | Tipo | Req. | Descripción y reglas |
| --- | --- | --- | --- |
| `_id` | objectId | sí | Identificador |
| `paciente_id` | int ≥ 1 | sí | Paciente referido |
| `expediente_id` | objectId | sí | Expediente compartido |
| `de_medico_id`, `a_medico_id` | int ≥ 1 | sí | Origen y destino. Regla `$expr`: deben ser distintos |
| `especialidad_destino` | string | no | Especialidad buscada |
| `motivo` | string 1–1000 | sí | Motivo clínico |
| `urgencia` | enum `baja`, `media`, `alta` | sí | Prioridad |
| `estado` | enum `pendiente`, `aceptada`, `rechazada` | sí | Ciclo de vida |
| `motivo_rechazo` | string | sí si `rechazada` | Regla del validador: no hay rechazo sin motivo |
| `creada_en` | date | sí | Alta |
| `respondida_en` | date o null | no | Aceptación o rechazo |
| `cita_id` | int o null | no | Cita agendada en PostgreSQL con el médico destino |
| `version` | int ≥ 1 | sí | Control optimista |

Índices: `ix_bandeja_entrada {a_medico_id, estado, creada_en -1}`; `ix_enviadas {de_medico_id, creada_en -1}`; `ux_pendiente {paciente_id, a_medico_id}` único parcial sobre `estado: pendiente` (impide dos referencias pendientes iguales aunque lleguen al mismo tiempo).

## auditoria

Bitácora de lecturas y cambios del expediente (RN-10). Ningún usuario de la app tiene `update` ni `remove` sobre ella.

| Campo | Tipo | Req. | Descripción y reglas |
| --- | --- | --- | --- |
| `_id` | objectId | sí | Identificador |
| `ts` | date | sí | Momento del evento |
| `usuario` | string 1–60 | sí | `usuario.username` de PostgreSQL |
| `rol` | enum `admin`, `recepcion`, `medico`, `respaldo`, `sistema` | sí | Rol de la sesión |
| `accion` | enum `leer`, `crear`, `modificar`, `referir`, `aceptar`, `rechazar`, `conectar`, `desconectar`, `login`, `respaldo` | sí | Qué se hizo |
| `coleccion` | enum de colecciones o `sistema` | sí | Dónde |
| `documento_id` | objectId, int, string o null | no | Documento afectado |
| `paciente_id` | int o null | no | Paciente afectado |
| `detalle` | objeto | no | Datos adicionales (cita, campos cambiados) |

Índices: `ix_paciente_ts {paciente_id, ts -1}`; `ix_usuario_ts {usuario, ts -1}`; `ix_ts {ts -1}`.

## reporte_diagnosticos (vista)

Vista sobre `consultas` vigentes: `{cie10, especialidad, descripcion, pacientes, consultas}`. Existe para que el administrador vea cuántos pacientes tienen cada diagnóstico (RF-12) sin poder leer notas ni datos del paciente: tiene `find` sobre la vista y ningún privilegio sobre `consultas`.
