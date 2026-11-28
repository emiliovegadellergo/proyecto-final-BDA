#!/usr/bin/env bash
# Genera una CA propia y el certificado del servidor PostgreSQL.
# Uso: ./generar_certificados.sh <nombre-o-ip-de-la-vm> [carpeta_salida]
# El cliente se conecta con sslmode=verify-full y sslrootcert=ca.crt
# (o sslmode=require si solo se quiere cifrado).
set -euo pipefail
HOST="${1:?Indique el nombre DNS o la IP pública de la VM}"
OUT="${2:-$(dirname "$0")/certs}"
mkdir -p "$OUT"; cd "$OUT"

if [[ "$HOST" =~ ^[0-9.]+$ ]]; then SAN="IP:$HOST,DNS:localhost,IP:127.0.0.1"; else SAN="DNS:$HOST,DNS:localhost,IP:127.0.0.1"; fi

openssl req -new -x509 -days 365 -nodes -newkey rsa:2048 \
  -subj "/CN=MediRed CA" -keyout ca.key -out ca.crt
openssl req -new -nodes -newkey rsa:2048 \
  -subj "/CN=$HOST" -keyout server.key -out server.csr
printf "subjectAltName=%s\nextendedKeyUsage=serverAuth\n" "$SAN" > ext.cnf
openssl x509 -req -in server.csr -days 365 -CA ca.crt -CAkey ca.key -CAcreateserial \
  -extfile ext.cnf -out server.crt
rm -f server.csr ext.cnf ca.srl
# PostgreSQL exige que la llave no sea legible por otros. En la imagen
# oficial el usuario postgres es uid 999.
chmod 600 server.key ca.key
chown 999:999 server.key server.crt ca.crt 2>/dev/null || true
echo "Certificados en $OUT: ca.crt (repártalo a los clientes), server.crt, server.key"
echo "NO suba ca.key ni server.key al repositorio."
