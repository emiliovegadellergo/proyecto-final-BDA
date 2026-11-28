#!/usr/bin/env bash
# Healthcheck del contenedor mongo. La primera vez inicia el replica set rs0
# (necesario para transacciones multi-documento y para mongodump --oplog);
# después solo comprueba que el nodo sea primario.
set -euo pipefail
mongosh --quiet --tls --tlsCAFile /etc/mongo/secrets/ca.pem --host localhost \
  -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin \
  --eval '
    let estado;
    try { estado = rs.status(); }
    catch (e) {
      if (e.codeName !== "NotYetInitialized") throw e;
      rs.initiate({ _id: "rs0", members: [{ _id: 0, host: "mongo:27017" }] });
      quit(1);  // aún no es primario; el siguiente healthcheck lo confirma
    }
    quit(db.hello().isWritablePrimary ? 0 : 1);
  '
