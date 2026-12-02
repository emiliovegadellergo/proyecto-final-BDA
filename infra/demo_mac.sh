# =====================================================================
# Atajos para grabar el video de MediRed (terminal T2, en tu Mac).
# Demuestran la conexión remota desde una tercera máquina.
#
#   cd <carpeta donde está ca.crt> && source <repo>/infra/demo_mac.sh
#
# Las contraseñas NO van en este archivo: psql y mongosh las piden al
# conectarse (no se ven en pantalla). Escribe "ayuda_mac".
# Sirve en zsh (terminal por omisión de macOS) y en bash.
# =====================================================================

H="${H:-34-55-170-26.sslip.io}"
CA="${CA:-$PWD/ca.crt}"
[ -f "$CA" ] || echo "Aviso: no encuentro $CA. Copia ca.crt de la VM a esta carpeta o exporta CA=<ruta>."

# Opcional: claves_demo.sh junto a ca.crt (fuera del repo) con
#   export PGPASSWORD='...'        # PG_APP_ADMIN_PASSWORD del .env de la VM
#   export MONGO_ADMIN_PW='...'    # MONGO_APP_ADMIN_PASSWORD del .env de la VM
# Si existe, los atajos ya no piden contraseña (útil para grabar sin teclearlas).
[ -f "$(dirname "$CA")/claves_demo.sh" ] && . "$(dirname "$CA")/claves_demo.sh"

remoto_pg() {
  psql "host=$H dbname=medired user=app_admin sslmode=verify-full sslrootcert=$CA" \
    -c "select current_user, inet_server_addr() as servidor, ssl, version from pg_stat_ssl where pid = pg_backend_pid();"
}
remoto_mongo() {
  local uri="mongodb://$H:27017/medired?authSource=medired&tls=true&tlsCAFile=$CA&directConnection=true"
  local js='db.runCommand({connectionStatus: 1}).authInfo.authenticatedUsers'
  if [ -n "${MONGO_ADMIN_PW:-}" ]; then
    mongosh "$uri" -u app_admin -p "$MONGO_ADMIN_PW" --quiet --eval "$js"
  else
    mongosh "$uri" -u app_admin --quiet --eval "$js"
  fi
}
remoto_sin_ssl() {
  psql "host=$H dbname=medired user=app_admin sslmode=disable" -c "select 1;"
}
remoto_superusuario() {
  psql "host=$H dbname=medired user=postgres sslmode=require" -c "select 1;"
}
ensayo_mac() {
  echo "== Debe conectar (te pide la contraseña de app_admin) =="
  remoto_pg    && echo "OK remoto_pg"    || echo "FALLA remoto_pg"
  remoto_mongo && echo "OK remoto_mongo" || echo "FALLA remoto_mongo"
  echo "== Debe ser RECHAZADO =="
  remoto_sin_ssl      >/dev/null 2>&1 && echo "FALLA: aceptó sin SSL"       || echo "OK remoto_sin_ssl rechazado"
  remoto_superusuario >/dev/null 2>&1 && echo "FALLA: aceptó a postgres" || echo "OK remoto_superusuario rechazado"
}
ayuda_mac() {
  echo "remoto_pg · remoto_mongo · remoto_sin_ssl · remoto_superusuario · ensayo_mac   (servidor: $H)"
}
echo "Atajos remotos listos contra $H. Escribe: ayuda_mac"
