# MediRed · Base relacional (PostgreSQL 16)

Rol: experto en base de datos relacional. Esta carpeta contiene la creación de la base, la seguridad, los datos de prueba, la configuración remota, el respaldo y la evidencia de eficiencia.

## Estructura

| Ruta | Qué es |
|---|---|
| `init/01_schema.sql` | Extensiones, tipos y tablas con llaves, CHECK y restricciones de exclusión |
| `init/02_objetos.sql` | Índices, triggers de reglas de negocio, vistas, `sp_registrar_cobro`, `fn_huecos_libres` |
| `init/03_seguridad.sql` | Roles, usuarios de base, privilegios por tabla y columna, token de sesión firmado y RLS |
| `init/04_seed.sql` | Datos de prueba deterministas (ids compartidos con MongoDB): 25 médicos, 3 000 pacientes y ~27 000 citas de junio 2026 a febrero 2027 |
| `config/postgresql.conf`, `config/pg_hba.conf` | SSL, autenticación scram-sha-256 y reglas de acceso remoto |
| `config/generar_certificados.sh` | CA propia y certificado del servidor |
| `respaldo/respaldo_pg.sh`, `respaldo/restaurar_pg.sh` | pg_dump / pg_restore con bitácora, sha256, retención y copia remota |
| `pruebas/pruebas_reglas.sql` | 17 pruebas automáticas de las reglas (se revierten al final) |
| `pruebas/demo_concurrencia.sh` | Escena del video: doble reserva, doble cobro y control optimista |
| `pruebas/eficiencia.sh` | EXPLAIN ANALYZE sin y con índices sobre 200 000 citas |
| `herramientas/exportar_seed_json.sql` | Genera `db/seed/seed_pg.json` para el seed de MongoDB |
| `herramientas/diccionario_datos.sql` | Genera `docs/diccionario_datos_postgres.md` desde el catálogo |

## Instalación

En Docker, `init/` se monta en `/docker-entrypoint-initdb.d` y corre una sola vez con la base vacía (`POSTGRES_DB=medired`). El contenedor necesita estas variables, que nunca se guardan en el repositorio:

```
PG_APP_ADMIN_PASSWORD  PG_APP_RECEPCION_PASSWORD  PG_APP_MEDICO_PASSWORD
PG_APP_RESPALDO_PASSWORD  PG_APP_LOGIN_PASSWORD   MEDIRED_DEMO_PASSWORD (opcional)
```

A mano, con un superusuario: `createdb medired` y luego `psql -d medired -f init/0N_*.sql` en orden.

### Datos de prueba

`04_seed.sql` siembra en ~13 s una clínica con agendas realistas:

| | |
|---|---|
| Catálogos | 12 especialidades, 3 hospitales, 12 consultorios, 25 médicos con horarios semanales |
| Pacientes | 3 000 (de 2 a 86 años). Cada uno tiene médico de cabecera o pediatra, y especialistas según edad y sexo |
| Citas | 27 056 entre el 2026-06-01 y el 2027-02-27, en bloques de 30 min de los horarios reales, sin festivos ni la semana de vacaciones de cada médico |
| Ocupación | ~85 % antes del corte (2026-11-30). Después: 80 % la primera semana, 65 %, 45 %, 22 % y 8 % desde la octava |
| Estados | 19 884 atendidas, 1 627 no asistió, 1 787 canceladas, 1 338 confirmadas, 2 420 agendadas |
| Cobros | 19 657; quedan ~230 atendidas sin cobrar (sobre todo de los últimos días) para la demo de cobro |

Un médico general ve ~48 pacientes por semana y cada paciente vuelve de 3 a 6 veces en el periodo, porque el médico recorre su panel en orden. Nunca hay dos citas del mismo médico o del mismo paciente a la misma hora (RN-01, RN-02).

Si cambia el seed, regenera el de MongoDB con los mismos ids:

```bash
psql -X -q -At -d medired -f herramientas/exportar_seed_json.sql > ../seed/seed_pg.json   # base recién sembrada
python3 ../mongo/seed/generar_seed.py
```

Usuarios de la app para la demo (contraseña `MEDIRED_DEMO_PASSWORD`, por omisión `MediRed2026!`): `admin`, `recepcion1`, `recepcion2` y un médico por apellido (`dr.lopez` es la médica 12, cardióloga).

## Modelo

Diez tablas del contrato (`especialidad`, `hospital`, `consultorio`, `medico`, `medico_especialidad`, `horario_atencion`, `paciente`, `usuario`, `cita`, `cobro`) más dos de soporte: `respaldo_log` (RF-14) y `seguridad_secreto` (llave HMAC). El diccionario completo está en [`docs/diccionario_datos_postgres.md`](../../docs/diccionario_datos_postgres.md).

Dónde se cumple cada regla de negocio:

| Regla | Mecanismo en la base |
|---|---|
| RN-01 médico sin citas encimadas | `EXCLUDE USING gist (id_medico WITH =, periodo WITH &&)` sobre citas activas |
| RN-02 paciente sin citas encimadas | `EXCLUDE USING gist (id_paciente WITH =, periodo WITH &&)` |
| RN-03 dentro del horario | Trigger `tg_cita_20_horario` contra `horario_atencion`; además los horarios no se enciman por médico ni por consultorio (exclusión sobre un rango `timerange`) |
| RN-04 estados | Trigger `tg_cita_10_reglas`: solo transiciones válidas; las citas cerradas no cambian; cancelar libera el horario porque la exclusión solo cuenta citas activas |
| RN-05 un cobro por cita atendida | `UNIQUE (id_cita)`, trigger de cobro y `sp_registrar_cobro` con `FOR UPDATE` |
| RN-06 solo el médico atiende | El trigger exige el rol `rol_medico` para pasar a `atendida`; la RLS limita al médico a sus citas |
| RN-07 acceso del médico | RLS en `cita` y `paciente` |
| Médico con la especialidad | FK compuesta `(id_medico, id_especialidad)` hacia `medico_especialidad` |

## Concurrencia (texto para el PDF)

El problema clásico de una agenda es la **doble reserva**: dos recepcionistas ven el mismo hueco libre, ambas insertan y ninguna validación de la aplicación lo impide, porque cada una consultó antes de que la otra confirmara. Leer y luego escribir no es atómico.

MediRed lo resuelve en tres capas, todas dentro de PostgreSQL:

1. **Restricción de exclusión (pesimismo implícito).** `cita.periodo` es un `tstzrange` generado, y `cita_sin_choque_medico` / `cita_sin_choque_paciente` son índices GiST que prohíben dos rangos que se traslapen para el mismo médico o paciente. Cuando dos transacciones insertan el mismo hueco, la segunda **espera** a que la primera termine; si la primera confirma, la segunda falla con `SQLSTATE 23P01` y la app muestra "Horario ya ocupado" con `fn_huecos_libres`. Si la primera revierte, la segunda pasa. Funciona en `READ COMMITTED` y no depende de que la app valide bien.
2. **Bloqueo de fila en el cobro.** `sp_registrar_cobro` hace `SELECT … FOR UPDATE` sobre la cita. Dos cajeros que cobran la misma cita se serializan: el segundo espera, luego ve el cobro del primero y recibe `RN-05: la cita ya fue cobrada`. El `UNIQUE (id_cita)` es la última defensa.
3. **Control optimista en ediciones.** Cada `UPDATE` de una cita incrementa `version` por trigger. La app actualiza con `WHERE id_cita = $1 AND version = $2`; si otra persona la cambió primero, afecta 0 filas y la app pide recargar. Así no se pierden actualizaciones sin mantener bloqueos mientras el usuario piensa.

Para reportes, la app lee con `REPEATABLE READ` (una sola foto de los datos para totales y detalle). Para no bloquear la operación, cada usuario de base tiene `lock_timeout = 5s`, `statement_timeout` e `idle_in_transaction_session_timeout`, y `pg_dump` respalda en caliente con su propia foto consistente.

Comprobación: `pruebas/demo_concurrencia.sh` produce

```
[recepcion1] insertó cita 501
[recepcion2] ERROR:  conflicting key value violates exclusion constraint "cita_sin_choque_medico"
[recepcion1] cobro registrado 241
[recepcion2] ERROR:  RN-05: la cita 7 ya fue cobrada
[recepcion1] UPDATE 1
[recepcion2] UPDATE 0
```

## Transacciones

- Agendar: una transacción con el `INSERT`; las exclusiones y triggers la revierten completa si algo falla.
- Cobrar: `sp_registrar_cobro(id_cita, monto, metodo, registrado_por, simular_error)` es atómica. Con `simular_error = true` lanza un error después del `INSERT` y se comprueba que no quedó cobro (escena RNF-01).

## Seguridad

- **Usuarios de base por rol**, sin superusuario en la app: `app_admin`, `app_recepcion`, `app_medico`, `app_respaldo` y `app_login` (solo puede ejecutar `fn_autenticar`). Heredan de los grupos `rol_admin`, `rol_recepcion`, `rol_medico`, `rol_respaldo`. Contraseñas con `scram-sha-256`, leídas del entorno.
- **PUBLIC sin privilegios**: sin `CONNECT`, sin uso del esquema y sin `EXECUTE` en nuestras funciones.
- **Privilegios por columna**: recepción no puede escribir `creada_por` ni borrar citas; el médico solo puede cambiar `estado`; el administrador no puede leer `password_hash`; nadie de la app ve `seguridad_secreto`.
- **Cobros solo por función**: recepción no tiene `INSERT` en `cobro`; `sp_registrar_cobro` es `SECURITY DEFINER` y valida el rol de quien la llama.
- **Contraseñas de la app** con bcrypt (`crypt` + `gen_salt('bf', 10)`).
- **Sesión firmada para RLS**: `fn_autenticar` devuelve un token `id:rol:expira:HMAC-SHA256` (12 h). La app llama `fn_abrir_sesion(token)` en cada conexión. Las políticas usan `fn_medico_actual()`, que revalida la firma con una llave que la app no puede leer y comprueba que el usuario de base pertenezca al rol del token. Un `set_config` manual no da acceso (probado: 0 filas).
- **RLS**: el médico solo ve sus citas y los pacientes con quienes tiene cita; recepción y administración ven todo; `app_respaldo` tiene `BYPASSRLS` para que `pg_dump` sea completo.

Escena del video (probado): recepción intenta `INSERT` directo en `cobro` → `permission denied`; recepción consulta `v_ingresos_periodo` → `permission denied`; el administrador sí; la médica 12 ve 719 de 27 056 citas.

## Conexión remota

`config/postgresql.conf` activa `ssl = on` (TLS 1.2 mínimo), `password_encryption = scram-sha-256` y bitácora de conexiones. `config/pg_hba.conf` acepta solo `hostssl` para los usuarios `app_*`, rechaza cualquier conexión sin cifrar y al superusuario por red, y limita `app_respaldo` a la red interna de Docker. Streamlit Community Cloud no tiene IP fija, por eso la regla remota es `0.0.0.0/0` con SSL obligatorio; para la demo "desde otra máquina" puede cerrarse a una IP. El cliente usa `sslmode=verify-full sslrootcert=ca.crt` (probado: TLS 1.3, y un nombre de host distinto se rechaza).

## Respaldo

`respaldo/respaldo_pg.sh` (cron diario 03:00 en el contenedor de respaldo, o a petición de la app):

1. Registra o toma la solicitud en `respaldo_log` (`solicitado → en_proceso → ok | error`).
2. `pg_dump -Fc` con `app_respaldo`: foto consistente sin bloquear a los usuarios.
3. Verifica el archivo con `pg_restore --list` y guarda su `sha256`.
4. Copia diaria y, en domingo, semanal; conserva 7 diarios y 4 semanales.
5. Si `RCLONE_DESTINO` está definido, sube la carpeta a un almacenamiento fuera del servidor.

`respaldo/restaurar_pg.sh archivo.dump [base] [--reemplazar]` valida la suma, restaura en una sola transacción, repone el permiso `CONNECT` y muestra conteos. Probado: se borraron los 240 cobros y la restauración devolvió los 240, con RLS y tokens funcionando.

## Eficiencia

`pruebas/eficiencia.sh` crea `medired_perf` con 20 100 pacientes, 200 500 citas y 160 240 cobros, y corre las mismas consultas sin y con índices. Resultado completo en [`docs/evidencia/explain_postgres.txt`](../../docs/evidencia/explain_postgres.txt).

| Consulta | Sin índice | Con índice | Índice usado |
|---|---|---|---|
| Agenda del día de un médico | 12.7 ms, Seq Scan | 0.23 ms | `ix_cita_medico_inicio` |
| Historial de un paciente | 9.8 ms, Seq Scan | 0.11 ms | `ix_cita_paciente_inicio` |
| Ingresos de un mes | 36.9 ms, Seq Scan | 2.3 ms | `ix_cobro_fecha` (expresión sobre la fecha local + INCLUDE) |
| Búsqueda de paciente por apellido | 4.7 ms, Seq Scan | 1.3 ms | `ix_paciente_apellidos_nombre` (`text_pattern_ops`) |
| Citas por especialidad en un trimestre | 13.2 ms, Seq Scan | 0.83 ms, Index Only Scan | `ix_cita_especialidad_inicio` |

Para usar los índices, la app filtra la agenda por rango (`inicio >= fecha AND inicio < fecha + 1`) y busca pacientes con `lower(apellidos) LIKE lower(%s) || '%'`.
