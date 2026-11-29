# Contenedor de respaldo: pg_dump 16 (de la imagen oficial de postgres),
# mongodump/mongorestore (de la imagen oficial de mongo) y rclone (binario
# estático) para copiar los respaldos fuera del servidor.
FROM mongo:7 AS mongo
FROM rclone/rclone:1.68.2 AS rclone
FROM postgres:16

COPY --from=mongo /usr/bin/mongodump /usr/bin/mongorestore /usr/local/bin/
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY backup.sh worker.sh /usr/local/bin/
# rclone necesita los certificados raíz para hablar con Google Drive por HTTPS;
# la imagen de postgres no los trae.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN chmod +x /usr/local/bin/*.sh && mkdir -p /backups && chown postgres:postgres /backups

USER postgres
WORKDIR /backups
HEALTHCHECK --interval=60s --timeout=10s CMD test -f /tmp/worker_vivo && \
  [ $(( $(date +%s) - $(stat -c %Y /tmp/worker_vivo) )) -lt 120 ]
ENTRYPOINT ["/usr/local/bin/worker.sh"]
