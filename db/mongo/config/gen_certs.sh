#!/usr/bin/env bash
# =====================================================================
# MediRed · genera la CA, el certificado TLS del servidor MongoDB y el
# keyFile del replica set. NADA de esto se sube al repositorio (.gitignore).
#
# Uso:  MONGO_PUBLIC_HOST=mi-vm.ejemplo.com MONGO_PUBLIC_IP=203.0.113.10 \
#         db/mongo/config/gen_certs.sh [directorio_salida]
#
# Salida (default db/mongo/config/secrets/):
#   ca.pem          -> se reparte a los clientes (app, mongosh) como tlsCAFile
#   ca.key          -> se guarda fuera del servidor; firma nuevos certificados
#   mongo.pem       -> llave + certificado del servidor (certificateKeyFile)
#   keyfile         -> autenticación interna entre miembros del replica set
# =====================================================================
set -euo pipefail
OUT="${1:-$(dirname "$0")/secrets}"
HOST="${MONGO_PUBLIC_HOST:-localhost}"
IP="${MONGO_PUBLIC_IP:-127.0.0.1}"
DIAS="${CERT_DIAS:-825}"
mkdir -p "$OUT" && cd "$OUT"

# 1. Autoridad certificadora propia del proyecto
[ -f ca.key ] || openssl req -x509 -newkey rsa:4096 -nodes -sha256 -days 3650 \
  -subj "/O=MediRed/CN=MediRed CA" -keyout ca.key -out ca.pem 2>/dev/null

# 2. Certificado del servidor con SAN: nombre público, IP, nombre del servicio docker y localhost
cat > server.ext <<EXT
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth,clientAuth   # clientAuth: el nodo también se conecta a sí mismo y a otros miembros
subjectAltName=DNS:${HOST},DNS:mongo,DNS:localhost,IP:${IP},IP:127.0.0.1
EXT
openssl req -newkey rsa:2048 -nodes -sha256 -subj "/O=MediRed/CN=${HOST}" \
  -keyout server.key -out server.csr 2>/dev/null
openssl x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial \
  -days "$DIAS" -sha256 -extfile server.ext -out server.crt 2>/dev/null
cat server.key server.crt > mongo.pem
rm -f server.csr server.ext server.key server.crt ca.srl

# 3. keyFile del replica set (obligatorio cuando hay auth + replSet)
[ -f keyfile ] || openssl rand -base64 756 > keyfile

chmod 600 ca.key mongo.pem keyfile
chmod 644 ca.pem
# la imagen mongo:7 corre como uid 999; el keyFile debe pertenecerle
if [ "$(id -u)" = "0" ]; then chown 999:999 mongo.pem keyfile 2>/dev/null || true; fi
echo "Listo en $OUT: ca.pem, mongo.pem (SAN ${HOST}, ${IP}), keyfile"
openssl x509 -in mongo.pem -noout -subject -ext subjectAltName 2>/dev/null | sed 's/^/  /'
