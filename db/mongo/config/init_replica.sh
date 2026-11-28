#!/usr/bin/env bash
# =====================================================================
# MediRed · inicia el replica set rs0 (una sola vez) y espera a PRIMARY.
# Correr después del primer arranque de mongod con mongod.conf.
#
#   MONGO_ROOT_USER / MONGO_ROOT_PASSWORD  usuario root (admin)
#   MONGO_RS_HOST    host:puerto con que los clientes llegan al nodo
#                    (default mongo:27017; la app usa directConnection=true)
#   MONGO_TLS_CA     ruta a ca.pem (default /etc/mongo/secrets/ca.pem)
# =====================================================================
set -euo pipefail
CA="${MONGO_TLS_CA:-/etc/mongo/secrets/ca.pem}"
RS_HOST="${MONGO_RS_HOST:-mongo:27017}"
URI="mongodb://${MONGO_ROOT_USER}:${MONGO_ROOT_PASSWORD}@localhost:27017/admin?directConnection=true&tls=true&tlsCAFile=${CA}"

mongosh "$URI" --quiet --eval "
  try { rs.status(); print('replica set ya iniciado'); }
  catch (e) {
    if (e.codeName !== 'NotYetInitialized') throw e;
    rs.initiate({ _id: 'rs0', members: [{ _id: 0, host: '${RS_HOST}' }] });
    print('rs.initiate enviado');
  }
  let i = 0;
  while (!db.hello().isWritablePrimary && i++ < 60) sleep(1000);
  print('estado: ' + (db.hello().isWritablePrimary ? 'PRIMARY' : 'sin PRIMARY'));
"
