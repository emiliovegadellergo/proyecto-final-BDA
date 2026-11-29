# MediRed · infraestructura

`docker-compose.yml` levanta tres contenedores con la misma configuración en la Mac (OrbStack) y
en la VM de la nube:

| Servicio | Imagen | Qué hace |
| --- | --- | --- |
| `postgres` | postgres:16 | Corre `db/postgres/init/*.sql` la primera vez; usa `db/postgres/config/postgresql.conf` y `pg_hba.conf` (solo SSL, solo usuarios `app_*` por red). |
| `mongo` | mongo:7 | Corre `db/mongo/init/*.js` la primera vez; usa `db/mongo/config/mongod.conf` (requireTLS, auth, keyFile, `rs0`). El healthcheck hace `rs.initiate` una sola vez. |
| `backup` | `backup/Dockerfile` | `pg_dump` + `mongodump` + `rclone`. Respaldo diario a las `BACKUP_HORA` y atención cada 30 s de las solicitudes del botón «Respaldar ahora». |

Todos con `restart: always`, límite de memoria y rotación de logs.

## Levantar en local (OrbStack)

```bash
cd infra
cp .env.example .env              # cambia TODAS las contraseñas (mínimo 12 caracteres, solo letras y números: `openssl rand -hex 16`)
./certs/gen_certs.sh              # CA propia + certificado + keyFile (no se suben al repo)
docker compose up -d --build
docker compose ps                 # postgres y mongo deben quedar "healthy"
```

Volver a empezar desde cero (borra los datos): `docker compose down -v`.

## Publicar para la evaluación

1. **VM**: cualquier VM Linux con 2 GB de RAM (Ubuntu 24.04) con Docker. Clona el repo, copia
   `infra/.env` y ejecuta `./certs/gen_certs.sh <IP-pública> <dns-si-tienes>` y
   `docker compose up -d --build`.
2. **Firewall** de la VM (o del proveedor): abre solo 22 (SSH, de preferencia solo tu IP),
   5432 y 27017. Streamlit Community Cloud no publica una IP fija de salida, así que los puertos
   de las bases quedan abiertos a Internet; los protege que solo aceptan SSL/TLS, solo usuarios
   `app_*` con SCRAM-SHA-256, el superusuario no entra por red y cada usuario tiene límite de
   conexiones.
3. **App**: en share.streamlit.io crea la app desde este repo con archivo principal
   `app/streamlit_app.py` y Python 3.12. En *Advanced settings → Secrets* pega
   `.streamlit/secrets.toml.example` con los valores reales y el contenido de `infra/certs/ca.crt`
   en `PG_SSLROOTCERT` y `MONGO_TLS_CA`. Usa `PG_SSLMODE = "verify-full"` si el certificado
   lleva la IP o el DNS con el que se conecta la app.
4. **Antes de la evaluación**: abre la app una vez para despertarla (Community Cloud duerme las
   apps sin visitas), revisa la página *Inicio* (ambas bases en verde, SSL y TLS en «sí») y haz
   un respaldo manual.

Si la VM se pierde: nueva VM, mismo `.env` y certificados, `docker compose up -d` y restaurar el
último respaldo (abajo).

## Respaldos

- Programado: todos los días a las `BACKUP_HORA` (03:00 por omisión) respalda ambas bases.
- Manual: botón «Respaldar ahora» en la página *Respaldos* del administrador.
- Copia remota: define `RCLONE_REMOTE` (por ejemplo `gdrive:medired-respaldos`) y crea
  `backup/rclone/rclone.conf` siguiendo `backup/rclone/rclone.conf.example`.
- Retención: 7 diarios y 4 semanales (los del domingo), en local y en el remoto.
- Historial: tabla `respaldo_log`, visible en la app.

Restaurar (pide confirmación; agrega `--si` para no preguntar):

```bash
./restaurar.sh listar
./restaurar.sh postgres medired_pg_20261201_030000.dump
./restaurar.sh mongo    medired_mongo_20261201_030000.archive.gz
```

El archivo se pasa por una tubería al contenedor de la base y se restaura con el superusuario por
socket local, así que el superusuario nunca entra por red ni vive en el contenedor de respaldo.
