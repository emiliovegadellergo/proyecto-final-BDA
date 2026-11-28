# Guion del video · MediRed (≈ 15 minutos)

Cada escena cubre un punto de la rúbrica de «Evidencia de funcionalidad». Prepara antes:

- La app publicada abierta en **dos ventanas** del navegador (o una normal y una de incógnito,
  para tener dos sesiones).
- Una terminal en la VM (o en la Mac) dentro de `infra/`, y otra terminal **en otra máquina**
  con `psql` y `mongosh` (o pgAdmin y MongoDB Compass) para mostrar la conexión remota y los
  cambios en los datos.
- Variables cómodas en esa terminal:
  ```bash
  export PGURI="host=<IP> dbname=medired user=app_admin sslmode=verify-ca sslrootcert=ca.crt"
  export MURI="mongodb://app_admin:<pwd>@<IP>:27017/medired?tls=true&tlsCAFile=ca.crt&directConnection=true"
  ```

## 1. Presentación (1 min)
Contexto: red de consultorios; PostgreSQL para agenda y cobros, MongoDB para expediente, red de
médicos, referencias y bitácora. Muestra la arquitectura (diagrama del PDF) y el repo.

## 2. Conexión remota (1.5 min) — RNF-03
1. En la app, *Inicio* como `recepcion1`: PostgreSQL conectado como `app_recepcion` con SSL
   **sí**; MongoDB como `app_recepcion`, replica set `rs0`, TLS **sí**. La app corre en Streamlit
   Cloud y las bases en la VM: ya es una conexión remota.
2. Desde la otra máquina: `psql "$PGURI" -c "select current_user, ssl from pg_stat_ssl where pid=pg_backend_pid()"`
   y `mongosh "$MURI" --eval 'db.runCommand({connectionStatus:1}).authInfo'`.
3. Muestra que sin cifrado se rechaza: `psql "host=<IP> dbname=medired user=app_admin sslmode=disable"`
   → «pg_hba.conf rejects connection … no encryption»; y como `postgres` por red → rechazado.

## 3. Funcionamiento y cambios en los datos (4 min)
1. **Recepción** registra un paciente → en la otra terminal:
   `select * from paciente order by id_paciente desc limit 1;` y
   `db.auditoria.find().sort({ts:-1}).limit(1)` (expediente vacío creado).
2. Agenda una cita para hoy con `dr.lopez` → `select * from v_agenda_dia order by id_cita desc limit 1;`
3. **Médico** (`dr.lopez`): *Mi agenda* → *Atender* → antecedentes, nota SOAP, diagnóstico I10,
   receta y un campo de especialidad (`fraccion_eyeccion = 55`). Guarda.
   → `db.consultas.find().sort({creada_en:-1}).limit(1)` (documento con campos variables) y
   `select estado, version from cita where id_cita = …;` → `atendida`.
4. **Recepción** cobra la cita → `select * from cobro order by id_cobro desc limit 1;`
5. **Médico** abre *Mi red* (2 niveles, `$graphLookup`), refiere al paciente; con el médico
   destino (otra ventana) acepta → `db.expedientes.findOne({paciente_id: …}, {acceso:1})`
   muestra el nuevo acceso.
6. **Administrador**: *Reportes* (ingresos, citas por especialidad, diagnósticos) y *Bitácora*.

## 4. Modelo de seguridad (3 min) — RNF-04
1. *Laboratorio de seguridad* como **recepción**: lee citas y cobros, pero «not authorized» en
   notas clínicas de MongoDB y «permission denied» en hashes de contraseñas y en borrar citas.
2. Mismo laboratorio como **médico**: lee notas clínicas, pero no cobros; y «Falsificar la
   sesión» con `set_config('app.id_medico','1')` sigue contando solo sus citas (RLS con token
   firmado).
3. Como **administrador**: lee la bitácora pero no expedientes; nadie puede borrar ni editar la
   bitácora.
4. **Médico** intenta abrir el expediente de un paciente que no es suyo (*Expedientes → Buscar*)
   → «No tienes acceso… (RN-07)»; en *Bitácora* del admin aparece el intento DENEGADO.
5. Credenciales: contraseña incorrecta → acceso denegado; tras 5 intentos, bloqueo de 60 s.

## 5. Concurrencia (3 min) — RNF-02
1. **Dos recepcionistas, mismo hueco.** Ventana A (`recepcion1`) y B (`recepcion2`) eligen el
   mismo médico, fecha y hueco. En A sube el control «mantener la transacción abierta» a 8 s y
   pulsa *Agendar*; de inmediato pulsa *Agendar* en B. B queda esperando el candado; cuando A
   confirma, B recibe «Horario ya ocupado» y la lista de huecos libres. Explica la restricción de
   exclusión `cita_sin_choque_medico`.
2. **Control optimista en PostgreSQL.** A y B abren la misma cita en *Agenda del día*; A la
   reprograma; B intenta confirmarla → «El registro cambió mientras lo editabas (versión 1 → 2)».
3. **Control optimista en MongoDB.** Abre la misma cita en *Atender* en dos ventanas del mismo
   médico; guarda antecedentes en una; en la otra guarda la nota → conflicto de versión del
   expediente.
4. **Cobro doble.** Dos ventanas cobran la misma cita: la segunda recibe «RN-05: la cita ya tiene
   cobro» (FOR UPDATE).

## 6. Transacciones (1.5 min) — RNF-01
1. *Cobros* → marca «Simular falla después del INSERT» → error; la app comprueba que el cobro
   **no existe**: `select count(*) from cobro where id_cita = …;` → 0.
2. *Atender* → «Simular falla en MongoDB» → no queda ni la nota ni la bitácora
   (`db.consultas.countDocuments({cita_id: …})` → 0).
3. *Atender* → «Simular falla en PostgreSQL» → la nota queda en MongoDB como
   `pendiente_sincronizar`; al volver a *Mi agenda* se sincroniza sola y pasa a `sincronizada`.

## 7. Respaldo (2 min) — RNF-05
1. *Respaldos* → *Respaldar ahora*; en ~30 s aparecen dos filas `ok` con archivo y destino remoto.
   Muestra los archivos en el almacenamiento remoto (Google Drive) y la hora programada (03:00).
2. En la VM: `docker compose exec -u postgres postgres psql -d medired -c "delete from cobro"`
   y en mongosh como root `db.consultas.deleteMany({})`. Muestra los conteos en 0.
3. `./restaurar.sh listar`, luego `./restaurar.sh postgres <archivo> --si` y
   `./restaurar.sh mongo <archivo> --si`. Muestra los conteos de vuelta y la fila
   `restauracion` en el historial de la app.

## 8. Cierre (30 s)
Resume: dos bases con transacciones, concurrencia, seguridad, conexión remota y respaldo, una
app en capas, y la app sigue publicada para que el profesor la pruebe.
