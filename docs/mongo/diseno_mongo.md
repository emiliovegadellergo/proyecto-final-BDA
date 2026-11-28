# Diseño de la base no relacional (MongoDB) · secciones para el PDF

MongoDB guarda lo que en SQL sería rígido o costoso: el expediente con campos que cambian por especialidad, la red de médicos como grafo y la bitácora. Cada punto de la rúbrica tiene un mecanismo en la base y un script que lo demuestra (`db/mongo/demos/`). Todos los resultados de abajo salen de correr esos scripts contra `mongod 7.0.34`.

## 1. Por qué este modelo

- **Expediente y consultas separados.** Un paciente con años de consultas haría crecer un solo documento sin límite (tope de 16 MB). El expediente guarda lo estable (antecedentes, permisos) y cada consulta es su propio documento, enlazado por `expediente_id` y `paciente_id`.
- **`campos_especialidad` libre.** Un cardiólogo guarda fracción de eyección y ECG; un pediatra, percentiles; un endocrinólogo, HbA1c. En SQL serían 8 tablas o decenas de columnas vacías. El resto del documento sí está validado con `$jsonSchema`.
- **La red como grafo.** Cada médico guarda sus aristas salientes (`conexiones`), y `$graphLookup` recorre N niveles en una sola consulta.
- **Copias de nombres.** `nombre_paciente` y `nombre` del médico se copian desde PostgreSQL (fuente oficial) para no cruzar bases en cada lectura; la app actualiza la copia al editar.

## 2. Transacciones

Atender una consulta escribe tres documentos en tres colecciones dentro de una transacción (`readConcern: snapshot`, `writeConcern: majority`): la consulta nueva, el expediente (versión + 1) y el evento de auditoría. Las transacciones multi-documento exigen replica set; por eso MongoDB corre como `rs0` aunque sea de un nodo.

Resultado de `demos/05_transacciones.js`:

| Escena | Pasos que corrieron | Resultado |
| --- | --- | --- |
| B: la auditoría viola el validador | consulta insertada, expediente a v2, auditoría rechazada | `ABORT`: el paciente sigue con 4 consultas y el expediente en v1 |
| A: todo correcto | los tres | `COMMIT`: 5 consultas, expediente v2, un evento más |

Entre bases (CU-06), la consulta se escribe en MongoDB con estado `pendiente_sincronizar` y la app luego marca la cita `atendida` en PostgreSQL. Si eso falla, el índice parcial `ix_pendientes` permite a un proceso encontrar y reintentar las pendientes (consistencia eventual).

## 3. Concurrencia

MongoDB bloquea a nivel documento (WiredTiger) y cada escritura a un documento es atómica. Encima de eso el diseño usa cuatro mecanismos, todos probados en `demos/06_concurrencia.js`:

| Problema | Mecanismo | Lo que pasa |
| --- | --- | --- |
| Dos médicos editan el mismo expediente (actualización perdida) | Control optimista: `updateOne({_id, version: v}, {$inc: {version: 1}, ...})` | A guarda (v1 a v2); B recibe `matchedCount: 0` y el mensaje "el expediente cambió, recarga"; tras recargar guarda v3 |
| Dos correcciones de la misma nota | Transacción que marca la nota `reemplazada` solo si sigue vigente y en su versión, más índice único parcial `ux_cita_vigente` | Solo una corrección queda vigente; la otra recibe "la nota ya fue corregida" |
| Dos transacciones sobre el mismo documento | Detección de conflictos de WiredTiger | La segunda recibe `WriteConflict` con la etiqueta `TransientTransactionError`; el driver la reintenta completa |
| Doble clic en "Aceptar" o dos referencias iguales | Filtro por estado `{_id, estado: "pendiente"}` e índice único parcial `ux_pendiente` | El segundo clic no modifica nada; la referencia duplicada recibe `E11000` |

`writeConcern: majority` garantiza que lo confirmado no se pierde si el nodo se reinicia.

## 4. Seguridad

- **Autenticación** SCRAM-SHA-256 obligatoria (`security.authorization: enabled`). Sin usuario no se ejecuta ni un `find`.
- **Mínimo privilegio por colección.** Tres roles personalizados y un usuario de base por rol de la app; la app nunca usa root.

| Operación | app_recepcion | app_medico | app_admin |
| --- | --- | --- | --- |
| Leer expediente clínico | no | sí | no |
| Leer notas de consultas | no | sí | no |
| Ver la red de médicos | sí | sí | sí |
| Reporte por diagnóstico (vista) | no | sí | sí |
| Leer la bitácora | no | no | sí |
| Borrar o modificar la bitácora | no | no | no |
| Borrar una consulta | no | no | no |
| Eliminar una colección | no | no | no |

Esta tabla es la salida real de `demos/07_seguridad.js`. Detalles que vale la pena mencionar: recepción tiene `insert` y `update` en expedientes pero no `find` (crea el expediente vacío y actualiza el nombre sin poder leer lo clínico); el administrador lee la vista `reporte_diagnosticos` sin tener ningún privilegio sobre `consultas`.

- **Seguridad por fila.** MongoDB no tiene RLS. RN-07 se aplica filtrando siempre por `acceso.medico_id` (consulta Q4 de `04_consultas.js`): un médico sin acceso no recibe nada.
- **Secretos fuera del código.** Las contraseñas llegan por variables de entorno (`MONGO_APP_*_PASSWORD`); certificados y keyFile están en `.gitignore`.
- **Endurecimiento.** `javascriptEnabled: false`, `maxIncomingConnections: 200`, TLS 1.0 y 1.1 deshabilitados.

## 5. Conexión remota

- `net.tls.mode: requireTLS`: una conexión sin TLS se cierra en el handshake.
- CA propia generada por `config/gen_certs.sh`; el certificado lleva en el SAN el nombre y la IP públicos de la VM. Los clientes validan con `tlsCAFile`.
- `bindIpAll` más el firewall de la VM, que solo abre 27017 a las IPs autorizadas (la de la app publicada y la de la demo).
- Cadena de conexión de la app: `mongodb://app_medico:<pwd>@<host>:27017/medired?authSource=medired&tls=true&tlsCAFile=ca.pem&directConnection=true`.

## 6. Respaldo remoto

| Decisión | Por qué |
| --- | --- |
| `mongodump --oplog` | Volcado en caliente y consistente: captura lo que se escribe mientras corre |
| `--archive --gzip` + sha256 | Un archivo por respaldo, comprimido (≈ 47 KB con los datos de prueba) y verificable |
| Usuario `app_respaldo` con roles `backup`/`restore` | No usa root |
| Verificación con `mongorestore --dryRun` | Un respaldo que no se puede leer no cuenta |
| Retención 7 diarios + 4 semanales | Un mes de historia con poco espacio |
| Copia con `rclone` a un proveedor distinto | Si se pierde la VM, los respaldos siguen existiendo |
| Cron diario 03:15 en el contenedor `backup` | Sin intervención manual |

Prueba de restauración hecha: se borraron todas las consultas y la colección `expedientes`, y `restaurar_mongo.sh` las devolvió con sus 285 consultas, 100 expedientes, índices y validadores.

## 7. Eficiencia

`demos/08_explain.js` multiplica las consultas a 100,130 documentos y compara cada consulta sin índice (forzando `COLLSCAN`) y con su índice:

| Consulta | Sin índice: docs leídos / ms | Con índice: docs leídos / ms | Plan con índice |
| --- | --- | --- | --- |
| Historial de un paciente | 100,130 / 49 | 4 / 1 | `FETCH > IXSCAN(ix_historial)` |
| Pacientes con diagnóstico I10 | 100,130 / 72 | 0 / 8 | `PROJECTION_COVERED > IXSCAN(ix_diagnostico)` |
| Últimas 20 consultas de un médico | 100,130 / 54 | 20 / 1 | `LIMIT > FETCH > IXSCAN(ix_medico_fecha)` |

La consulta por diagnóstico queda **cubierta**: se responde solo con el índice, sin leer un documento. El perfilador (`slowOpThresholdMs: 100`) deja en el log cualquier consulta que pase de 100 ms.
