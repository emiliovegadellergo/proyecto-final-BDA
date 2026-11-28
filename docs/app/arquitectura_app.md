# Arquitectura de la aplicación · para el PDF

## Capas (POO)

| Capa | Clases | Responsabilidad |
| --- | --- | --- |
| Interfaz | `ui/paginas/*.py` (Streamlit) | Formularios, tablas y mensajes; solo llama servicios |
| Servicios | `AgendaService`, `ConsultaService`, `CobroService`, `ReferenciaService`, `RedService`, `RespaldoService`, `ReporteService`, `CatalogoService`, `UsuarioService`, `PacienteService`, `SeguridadService`, `AuthService` | Reglas RN-01 a RN-11, transacciones y coordinación entre bases |
| Repositorios | `*RepoPG` (psycopg 3), `*RepoMongo` (pymongo) | SQL y consultas Mongo parametrizadas; control optimista |
| Modelos | `Paciente`, `Medico`, `Cita`, `NotaConsulta`, `Diagnostico`, `Referencia`, `Sesion` | Datos y validación de forma |
| Infraestructura | `ConexionFactory`, `Settings`, `errores.py` | Conexión por rol, pools, traducción de errores |

Cada servicio declara qué roles lo pueden usar (primera barrera); la segunda, que no depende de
la app, son los privilegios de cada usuario de base de datos.

## Conexión por rol

`ConexionFactory` mantiene un pool de PostgreSQL y un `MongoClient` por usuario de base de datos
(`app_admin`, `app_recepcion`, `app_medico`; `app_login` solo para iniciar sesión). Cada
transacción de PostgreSQL empieza con `SET TRANSACTION ISOLATION LEVEL …` y
`SELECT fn_abrir_sesion(token)`, de modo que la RLS sabe qué usuario de la app opera. Timeouts:
8 s de conexión, 15 s por sentencia, 5 s de espera de candados.

## Concurrencia desde la app

| Caso | Mecanismo | Lo que ve el usuario |
| --- | --- | --- |
| Dos recepcionistas, mismo hueco | Restricción de exclusión `cita_sin_choque_*` (la app no «consulta y luego inserta») | «Horario ya ocupado» + huecos libres |
| Reprogramar / cambiar estado | `UPDATE … WHERE id_cita = ? AND version = ?` (trigger incrementa `version`) | «El registro cambió mientras lo editabas» |
| Cobro simultáneo | `sp_registrar_cobro`: `SELECT … FOR UPDATE` | «RN-05: la cita ya tiene cobro» |
| Reportes | `SERIALIZABLE READ ONLY` | Foto consistente sin bloquear |
| Expediente (antecedentes, nueva nota) | `find_one_and_update({_id, version})` dentro de la transacción | Conflicto de versión, recargar |
| Corrección de nota | `update_one({_id, version, estado != reemplazada})` + nueva versión | Conflicto si alguien corrigió antes |
| Aceptar referencia dos veces | `find_one_and_update({_id, estado: "pendiente"})` | «La referencia ya fue respondida» |
| Conflictos transitorios Mongo | `with_transaction` reintenta `TransientTransactionError` | Transparente |

La versión que se compara es la que el usuario **leyó al abrir** la pantalla (se guarda en
`st.session_state`), no la de la última recarga; por eso el conflicto se detecta de verdad.

## Consistencia entre las dos bases (CU-06)

No hay transacción distribuida entre PostgreSQL y MongoDB. Atender una consulta se hace así:

1. MongoDB, una transacción (`readConcern snapshot`, `writeConcern majority`): valida la versión
   del expediente, inserta la consulta como `pendiente_sincronizar` y escribe la bitácora.
2. PostgreSQL, otra transacción: la cita pasa a `confirmada` (si estaba `agendada`) y a `atendida`.
3. Si 2 confirmó, la consulta pasa a `sincronizada`. Si falló, queda pendiente y
   `ConsultaService.sincronizar_pendientes()` la reintenta cada vez que el médico abre su agenda.
   El paso es idempotente.

Primero se guarda lo clínico (lo valioso y difícil de reconstruir) y después el estado de la
cita, que es fácil de reintentar. Las copias de nombres en MongoDB (paciente, médico) se refrescan
desde PostgreSQL, que es la fuente oficial, al abrir un expediente o al editar un médico.

## Manejo de errores

`errores.py` traduce los errores de los drivers a errores de dominio con mensaje para el usuario:
`ExclusionViolation` → HorarioOcupado; mensajes `RN-xx` de triggers → la regla correspondiente;
`InsufficientPrivilege` / Mongo código 13 → PermisoDenegado; validación `$jsonSchema` (121) →
DatosInvalidos; sin conexión → ErrorConexion. La interfaz muestra el título, el mensaje y, plegado,
el detalle técnico de la base.
