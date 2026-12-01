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

remoto_pg() {
  psql "host=$H dbname=medired user=app_admin sslmode=verify-full sslrootcert=$CA" \
    -c "select current_user, inet_server_addr() as servidor, ssl, version from pg_stat_ssl where pid = pg_backend_pid();"
}
remoto_mongo() {
  mongosh "mongodb://$H:27017/medired?authSource=medired&tls=true&tlsCAFile=$CA&directConnection=true" \
    -u app_admin --quiet --eval 'db.runCommand({connectionStatus: 1}).authInfo.authenticatedUsers'
}
remoto_sin_ssl() {
  psql "host=$H dbname=medired user=app_admin sslmode=disable" -c "select 1;"
}
remoto_superusuario() {
  psql "host=$H dbname=medired user=postgres sslmode=require" -c "select 1;"
}
ayuda_mac() {
  echo "remoto_pg · remoto_mongo · remoto_sin_ssl · remoto_superusuario   (servidor: $H)"
}
echo "Atajos remotos listos contra $H. Escribe: ayuda_mac"
