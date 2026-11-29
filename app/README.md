# MediRed · aplicación (Python 3.12 + Streamlit)

Interfaz web del EMR. Arquitectura en capas con POO: la interfaz solo llama
servicios, los servicios aplican las reglas de negocio (RN-01 a RN-11) y solo
los repositorios hablan con las bases.

```
app/
  streamlit_app.py          punto de entrada; menú según el rol
  requirements.txt
  medired/
    config.py               lee st.secrets o variables de entorno
    conexion.py             ConexionFactory: pool por usuario de BD del rol, transacciones Mongo
    errores.py              errores de dominio y traducción de errores de psycopg / pymongo
    modelos.py              dataclasses con validación (Paciente, Cita, NotaConsulta, ...)
    repositorios/postgres.py  UsuarioRepoPG, PacienteRepoPG, CatalogoRepoPG, CitaRepoPG, CobroRepoPG, ...
    repositorios/mongo.py     ExpedienteRepoMongo, ConsultaRepoMongo, RedRepoMongo, ReferenciaRepoMongo, AuditoriaRepoMongo
    servicios/              AgendaService, ConsultaService, CobroService, ReferenciaService, RedService,
                            RespaldoService, ReporteService, CatalogoService, PacienteService, SeguridadService
    ui/tema.py              identidad visual: paleta, tipografía y colores por estado de cita
    ui/calendario.py        agenda en calendario (día / semana / mes / lista) con streamlit-calendar
    ui/paginas/             recepcion.py, medico.py, admin.py, comunes.py
  tests/                    pruebas de integración contra las bases reales (docker compose)
```

## Correr en local

```bash
cd infra && cp .env.example .env    # cambia las contraseñas
./certs/gen_certs.sh && docker compose up -d --build && cd ..
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt
set -a; source infra/.env; set +a
export PG_HOST=localhost PG_SSLMODE=verify-full PG_SSLROOTCERT=$PWD/infra/certs/ca.crt \
       MONGO_HOST=localhost MONGO_TLS_CA=$PWD/infra/certs/ca.crt
streamlit run app/streamlit_app.py
```

Usuarios de demostración (contraseña `MEDIRED_DEMO_PASSWORD` del `.env`, por omisión `MediRed2026!`):
`admin`, `recepcion1`, `recepcion2`, `dr.lopez` (Cardiología) y `dr.<primer apellido>` para los 15 médicos.

## Interfaz

- **Agenda en calendario.** Recepción («Agenda») y médicos («Mi agenda») ven las citas en vista de
  día, semana, mes o lista. La navegación pide a PostgreSQL solo el rango visible. Al hacer clic en
  una cita se abre su ficha con las acciones (confirmar, cancelar, no asistió, reprogramar, atender).
- **Colores por estado**, iguales en calendario, leyenda y fichas: agendada (contorno azul),
  confirmada (azul lleno), atendida (verde gris), no asistió (ámbar rayado), cancelada (rojo tachado).
- **Agendar cita** muestra junto al formulario el día del médico, con su horario de atención
  sombreado. Administración ve el horario semanal de cada médico en «Catálogos → Horarios».
- Cada página indica con una etiqueta qué base interviene (PostgreSQL, MongoDB o ambas).
- El componente de calendario (FullCalendar) se carga desde el paquete `streamlit-calendar`; la
  tipografía (Atkinson Hyperlegible Next) desde Google Fonts, con fuentes del sistema de respaldo.

## Pruebas

Con las bases arriba (idealmente recién creadas con `docker compose down -v && docker compose up -d`):

```bash
pip install pytest && python -m pytest app/tests -v
```

Cubren: login y credenciales inválidas, conexión con el usuario del rol por SSL/TLS, privilegios
de cada rol en ambas bases, RLS que no se puede falsificar, dos recepcionistas agendando el mismo
hueco (solo una gana), RN-03, control optimista en citas y expedientes, rollback del cobro y de la
consulta, sincronización pendiente entre bases, RN-07, referencias con doble aceptación,
reportes y solicitud de respaldo.

## Cómo se conecta cada rol

| Rol de la app | PostgreSQL | MongoDB |
| --- | --- | --- |
| (login) | `app_login`, solo ejecuta `fn_autenticar` | — |
| Administrador | `app_admin` | `app_admin` |
| Recepción | `app_recepcion` | `app_recepcion` |
| Médico | `app_medico` + token firmado (RLS) | `app_medico` |

`fn_autenticar` valida la contraseña con bcrypt dentro de PostgreSQL y devuelve un token firmado
con HMAC. Cada vez que la app toma una conexión del pool ejecuta `fn_abrir_sesion(token)`, y las
políticas RLS revalidan la firma: un `set_config` manual no da acceso (lo prueba el laboratorio de
seguridad).
