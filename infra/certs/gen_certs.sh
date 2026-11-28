#!/usr/bin/env bash
# Genera una CA propia, el certificado de servidor (PostgreSQL y MongoDB) y el
# keyFile del replica set. Uso:
#   ./gen_certs.sh                      # solo localhost
#   ./gen_certs.sh 203.0.113.10 db.midominio.mx   # IP y/o DNS de la VM
# Los archivos quedan en infra/certs/ y NO se suben al repositorio (.gitignore).
set -euo pipefail
cd "$(dirname "$0")"

SAN="DNS:localhost,IP:127.0.0.1,DNS:postgres,DNS:mongo"
for extra in "$@"; do
  if [[ "$extra" =~ ^[0-9.]+$ ]]; then SAN="$SAN,IP:$extra"; else SAN="$SAN,DNS:$extra"; fi
done

if [[ ! -f ca.key ]]; then
  openssl req -x509 -newkey rsa:4096 -nodes -days 825 -subj "/CN=MediRed CA" \
    -keyout ca.key -out ca.crt
fi

openssl req -newkey rsa:2048 -nodes -subj "/CN=medired-db" -keyout server.key -out server.csr
printf "subjectAltName=%s\nextendedKeyUsage=serverAuth,clientAuth\n" "$SAN" > server.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 825 \
  -extfile server.ext -out server.crt
cat server.crt server.key > server.pem          # MongoDB pide cert + llave en un archivo
rm -f server.csr server.ext

[[ -f mongo-keyfile ]] || openssl rand -base64 756 > mongo-keyfile
chmod 600 ca.key server.key server.pem mongo-keyfile
echo "Certificados listos con SAN: $SAN"
echo "Copia el contenido de ca.crt a PG_SSLROOTCERT y MONGO_TLS_CA en los secrets de Streamlit."
