# MongoDB · MediRed

Base no relacional del proyecto: expediente clínico flexible, red de médicos y referencias. MongoDB 7 en replica set de un nodo (`rs0`) con TLS obligatorio y autenticación SCRAM-SHA-256. Todo se probó contra `mongod 7.0.34` con `mongosh 2.3.8`.

Diccionario de datos: [`docs/mongo/diccionario_datos_mongo.md`](../../docs/mongo/diccionario_datos_mongo.md). Diseño de concurrencia, seguridad y respaldo para el PDF: [`docs/mongo/diseno_mongo.md`](../../docs/mongo/diseno_mongo.md).

## Archivos

| Archivo | Qué hace |
| --- | --- |
| `init/01_colecciones.js` | 5 colecciones con `$jsonSchema`, 16 índices y la vista `reporte_diagnosticos` |
| `init/02_seguridad.js` | Roles `rol_recepcion`, `rol_medico`, `rol_admin` por colección y usuarios `app_*` |
| `init/03_seed.js` + `init/03_seed.json.gz` | Datos de prueba con los mismos ids que PostgreSQL (generados, no editar): 25 médicos en la red, 3 000 expedientes, ~19 900 consultas, 160 referencias. El .js lee los documentos del .gz que está a su lado |
| `seed/generar_seed.py` | Genera `03_seed.js` y `03_seed.json.gz` desde `db/seed/seed_pg.json` (exportado del seed de PostgreSQL) |
| `04_consultas.js` | 11 consultas de negocio: red con `$graphLookup`, especialistas, expediente con permiso, diagnósticos, bitácora |
| `demos/05_transacciones.js` | Transacción consulta + expediente + auditoría; un error a la mitad revierte todo |
| `demos/06_concurrencia.js` | Control optimista con `version`, corrección concurrente de notas, `WriteConflict`, doble aceptación |
| `demos/07_seguridad.js` | Mismas operaciones con los tres usuarios: unas pasan y otras reciben "not authorized" |
| `demos/08_explain.js` | `.explain("executionStats")` sin índice y con índice sobre 100 mil consultas |
| `config/mongod.conf` | TLS `requireTLS`, auth, keyFile, replica set, perfilador de consultas lentas |
| `config/gen_certs.sh` | CA propia, certificado del servidor (SAN con host e IP públicos) y keyFile |
| `config/init_replica.sh` | `rs.initiate` una sola vez y espera a PRIMARY |
| `respaldo/respaldo_mongo.sh` | `mongodump --oplog --gzip`, sha256, verificación, retención 7 + 4, copia con `rclone` |
| `respaldo/restaurar_mongo.sh` | `mongorestore --oplogReplay --drop` (o `--solo-medired`) |

## Orden de ejecución

En Docker, `init/` se monta en `/docker-entrypoint-initdb.d` y corre solo la primera vez. A mano:

```bash
export MONGO_APP_ADMIN_PASSWORD=... MONGO_APP_RECEPCION_PASSWORD=... \
       MONGO_APP_MEDICO_PASSWORD=... MONGO_APP_RESPALDO_PASSWORD=...   # mínimo 12 caracteres
URI="mongodb://<root>:<pwd>@<host>:27017/admin?tls=true&tlsCAFile=ca.pem&directConnection=true"
mongosh "$URI" db/mongo/init/01_colecciones.js
mongosh "$URI" db/mongo/init/02_seguridad.js
mongosh "$URI" db/mongo/init/03_seed.js
mongosh "$URI" db/mongo/04_consultas.js            # MEDICO_ID=12 NIVELES=2 ESPECIALIDAD=Neurología
```

Los tres scripts son idempotentes: volver a correrlos actualiza validadores, roles y usuarios, y recarga el seed.

Para regenerar el seed cuando cambie el de PostgreSQL: `python3 db/mongo/seed/generar_seed.py`.

## Conexión desde la app

```
mongodb://app_medico:<pwd>@<host>:27017/medired?authSource=medired&tls=true&tlsCAFile=<ca.pem>&directConnection=true
```

`directConnection=true` evita que el driver intente resolver el nombre interno del miembro del replica set (`mongo:27017`) desde fuera de la VM. Las transacciones funcionan igual porque el nodo es PRIMARY. El `ca.pem` se entrega a Streamlit Cloud por `secrets` y se escribe a un archivo temporal al iniciar.

## Notas de operación

- El certificado del servidor necesita `extendedKeyUsage = serverAuth, clientAuth`: un miembro de replica set también se conecta como cliente (a sí mismo y a otros miembros). Con solo `serverAuth` el log se llena de `unsuitable certificate purpose` y las operaciones que esperan `w: majority` se quedan colgadas.
- `mongorestore` no permite `--oplogReplay` junto con `--nsInclude`/`--nsExclude`; por eso la restauración por defecto es del volcado completo, y `--solo-medired` existe para recuperar colecciones sin reaplicar el oplog.
- `secrets/` (CA, llave del servidor y keyFile) está en `.gitignore` y nunca se sube.
