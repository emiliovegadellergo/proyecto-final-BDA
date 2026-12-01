# =====================================================================
# Atajos para grabar el video de MediRed (terminal T1, en la VM).
#
#   cd ~/proyecto-final-BDA/infra && source demo.sh
#
# Define pgsu / mgsu (superusuario por socket local, nunca por red) y un
# comando corto por paso del guion, para no pegar comandos largos en vivo.
# Escribe "ayuda" para ver la lista.
# =====================================================================

if [ ! -f docker-compose.yml ] || [ ! -f .env ]; then
  echo "Ejecuta esto dentro de infra/ (donde están docker-compose.yml y .env)."
  return 1 2>/dev/null || exit 1
fi
set -a; . ./.env; set +a
# Quita alias viejos con el mismo nombre (si no, bash rompe la definición).
unalias pgsu mgsu 2>/dev/null

pgsu() { docker compose exec -u postgres postgres psql -X -d medired "$@"; }
mgsu() {
  docker compose exec mongo mongosh --quiet --tls \
    --tlsCAFile /etc/mongo/secrets/ca.pem \
    -u "${MONGO_ROOT_USER:-root}" -p "$MONGO_ROOT_PASSWORD" \
    --authenticationDatabase admin medired "$@"
}
_titulo() { printf '\n\033[1m== %s ==\033[0m\n' "$*"; }

# ---------- Preparación: datos a anotar antes de grabar ----------------
datos_demo() {
  _titulo "Huecos libres HOY de dr.lopez (médico 12)"
  pgsu -c "select id_consultorio, inicio, fin from fn_huecos_libres(12, current_date) limit 5;"
  _titulo "Huecos libres MAÑANA de dr.lopez (para el choque de recepcionistas)"
  pgsu -c "select id_consultorio, inicio, fin from fn_huecos_libres(12, current_date + 1) limit 3;"
  _titulo "Colegas en la red de dr.lopez (usuario = dr.<primer apellido>)"
  mgsu --eval 'const ids = db.medicos_red.findOne({_id: 12}).conexiones.map(c => c.medico_id);
    db.medicos_red.find({_id: {$in: ids}}, {nombre: 1, especialidades: 1}).limit(5).toArray()'
  _titulo "Paciente al que dr.lopez NO tiene acceso"
  mgsu --eval 'db.expedientes.find({"acceso.medico_id": {$ne: 12}}, {paciente_id: 1, nombre_paciente: 1}).limit(3).toArray()'
  _titulo "Citas atendidas sin cobrar (para el rollback)"
  pgsu -c "select c.id_cita, c.inicio from cita c left join cobro b using (id_cita)
           where c.estado = 'atendida' and b.id_cobro is null order by c.inicio desc limit 3;"
}

# ---------- Parte 1 ----------------------------------------------------
ver_paciente() {
  _titulo "PostgreSQL: último paciente"
  pgsu -c "select id_paciente, nombre, apellidos, curp from paciente order by id_paciente desc limit 1;"
  _titulo "MongoDB: su expediente"
  mgsu --eval 'db.expedientes.find({}, {paciente_id: 1, nombre_paciente: 1, acceso: 1, version: 1}).sort({creado_en: -1}).limit(1).toArray()'
}
ver_consulta() {
  _titulo "MongoDB: última consulta"
  mgsu --eval 'db.consultas.find().sort({creada_en: -1}).limit(1).toArray()'
  _titulo "PostgreSQL: estado de la cita"
  pgsu -c "select id_cita, id_paciente, id_medico, inicio, estado, version from cita order by actualizada_en desc limit 1;"
}
ver_cobro() {
  _titulo "PostgreSQL: último cobro"
  pgsu -c "select * from cobro order by id_cobro desc limit 1;"
}
ver_acceso() {  # ver_acceso <id_paciente>
  _titulo "MongoDB: médicos con acceso al expediente $1"
  mgsu --eval "db.expedientes.findOne({paciente_id: ${1:?falta id_paciente}}, {nombre_paciente: 1, acceso: 1})"
}

# ---------- Parte 2 ----------------------------------------------------
ver_denegado() {
  _titulo "MongoDB: último acceso DENEGADO en la bitácora"
  mgsu --eval 'db.auditoria.find({detalle: /DENEGADO/}).sort({ts: -1}).limit(1).toArray()'
}
concurrencia_mongo() {
  docker compose cp ../db/mongo/demos/06_concurrencia.js mongo:/tmp/06_concurrencia.js >/dev/null
  mgsu /tmp/06_concurrencia.js
}
ver_rollback() {  # ver_rollback <id_cita>
  _titulo "PostgreSQL: cobros de la cita $1"
  pgsu -c "select count(*) as cobros from cobro where id_cita = ${1:?falta id_cita};"
}
contar_cobros() { pgsu -c "select count(*) as cobros from cobro;"; }
borrar_cobros() { pgsu -c "delete from cobro;"; }
ultimo_respaldo() {  # ultimo_respaldo pg|mongo
  docker compose exec -T backup sh -c "ls -t /backups/diario/medired_${1:-pg}_* 2>/dev/null | head -1" | xargs -r basename
}
restaurar_pg() {
  local f; f=$(ultimo_respaldo pg)
  [ -n "$f" ] || { echo "No hay respaldos de PostgreSQL."; return 1; }
  echo "Restaurando $f"; ./restaurar.sh postgres "$f" --si
}
restaurar_mongo() {
  local f; f=$(ultimo_respaldo mongo)
  [ -n "$f" ] || { echo "No hay respaldos de MongoDB."; return 1; }
  echo "Restaurando $f"; ./restaurar.sh mongo "$f" --si
}

ayuda() {
  cat <<'TXT'
Preparación:  datos_demo
Parte 1:      ver_paciente · ver_consulta · ver_cobro · ver_acceso <id_paciente>
Parte 2:      ver_denegado · concurrencia_mongo · ver_rollback <id_cita>
Respaldo:     contar_cobros · borrar_cobros · ./restaurar.sh listar · restaurar_pg · restaurar_mongo
Libres:       pgsu -c "..."   ·   mgsu --eval '...'
TXT
}
echo "Atajos de MediRed listos. Escribe: ayuda"
