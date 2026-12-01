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

# ---------- Estado, ensayo y reinicio ------------------------------------
_pgval() { docker compose exec -T -u postgres postgres psql -X -At -d medired -c "$1" 2>/dev/null; }
_mgval() {
  docker compose exec -T mongo mongosh --quiet --tls --tlsCAFile /etc/mongo/secrets/ca.pem \
    -u "${MONGO_ROOT_USER:-root}" -p "$MONGO_ROOT_PASSWORD" --authenticationDatabase admin \
    medired --eval "$1" 2>/dev/null | tail -1
}
_ok()    { printf '  \033[32mOK\033[0m     %s\n' "$*"; }
_falla() { printf '  \033[31mFALLA\033[0m  %s\n' "$*"; _FALLAS=$((_FALLAS + 1)); }
_aviso() { printf '  \033[33mAVISO\033[0m  %s\n' "$*"; }

# Solo lee: no cambia nada.
estado_demo() {
  _titulo "Repositorio"
  git -C .. fetch -q origin main 2>/dev/null
  local rama; rama=$(git -C .. rev-parse --abbrev-ref HEAD 2>/dev/null)
  [ "$rama" = main ] && _ok "rama main" || _aviso "rama $rama (debería ser main: git checkout main && git pull)"
  [ -n "$rama" ] && [ "$(git -C .. rev-parse HEAD)" = "$(git -C .. rev-parse origin/main)" ] \
    && _ok "al día con origin/main" || _aviso "no está al día con origin/main (git pull)"

  _titulo "Contenedores"
  docker compose ps --format 'table {{.Service}}\t{{.Status}}'

  _titulo "PostgreSQL"
  local sembrado; sembrado=$(_pgval "select min(creado_en) from paciente")
  echo "  Bases creadas (seed):  $sembrado"
  _pgval "select 'médicos: '||(select count(*) from medico)||'  pacientes: '||(select count(*) from paciente)||
                 '  citas: '||(select count(*) from cita)||'  cobros: '||(select count(*) from cobro)||
                 '  usuarios: '||(select count(*) from usuario)" | sed 's/^/  /'
  [ "$(_pgval "select count(*) from medico")" = 25 ] && _ok "seed grande (25 médicos)" \
    || _aviso "no es el seed grande: usa reiniciar_bases"
  echo "  Cambios hechos DESPUÉS del seed (ensayos o pruebas anteriores):"
  _pgval "select '    pacientes nuevos: '||count(*) from paciente where creado_en > timestamptz '$sembrado' + interval '10 min'"
  _pgval "select '    citas nuevas o modificadas: '||count(*) from cita where actualizada_en > timestamptz '$sembrado' + interval '10 min'"
  _pgval "select '    cobros nuevos: '||count(*) from cobro where fecha > timestamptz '$sembrado' + interval '10 min'"
  _pgval "select '    respaldos/restauraciones en bitácora: '||count(*) from respaldo_log"

  _titulo "MongoDB"
  _mgval 'const d = db; print("  expedientes: " + d.expedientes.countDocuments() + "  consultas: " + d.consultas.countDocuments() +
          "  red: " + d.medicos_red.countDocuments() + "  referencias: " + d.referencias.countDocuments() +
          "  bitácora: " + d.auditoria.countDocuments())'
  local corte; corte=$(_pgval "select to_char((min(creado_en) + interval '10 min') at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') from paciente")
  _mgval "const t = new Date('$corte');
          print('  Después del seed -> consultas: ' + db.consultas.countDocuments({creada_en: {\$gt: t}}) +
                '  referencias: ' + db.referencias.countDocuments({creada_en: {\$gt: t}}) +
                '  bitácora: ' + db.auditoria.countDocuments({ts: {\$gt: t}}))"

  _titulo "Respaldo remoto"
  if [ -z "${RCLONE_REMOTE:-}" ]; then _aviso "RCLONE_REMOTE vacío en .env: no habrá copia en Drive"
  elif docker compose exec -T backup rclone lsd "$RCLONE_REMOTE" >/dev/null 2>&1; then _ok "rclone llega a $RCLONE_REMOTE"
  else _falla "rclone no llega a $RCLONE_REMOTE"; fi

  _titulo "Huecos libres hoy de dr.lopez"
  local h; h=$(_pgval "select count(*) from fn_huecos_libres(12, current_date)")
  [ "${h:-0}" -gt 0 ] && _ok "$h huecos hoy" || _aviso "sin huecos hoy (de noche es normal; usa otro médico o graba de día)"
}

# Corre todos los comandos de terminal del video y dice cuáles fallan.
# Cambia datos (cobros, respaldos): al terminar usa reiniciar_bases.
ensayo_terminal() {
  _FALLAS=0
  _titulo "1. Consultas de la Parte 1 y 2"
  local f
  for f in datos_demo ver_paciente ver_consulta ver_cobro ver_denegado "ver_acceso 1" "ver_rollback 1"; do
    if $f >/dev/null 2>&1; then _ok "$f"; else _falla "$f"; fi
  done
  _titulo "2. Concurrencia en MongoDB"
  local salida; salida=$(concurrencia_mongo 2>&1)
  if echo "$salida" | grep -q "cambió desde que lo abriste"; then _ok "concurrencia_mongo (el segundo médico choca)"
  else _falla "concurrencia_mongo"; echo "$salida" | tail -5; fi

  _titulo "3. Respaldo de ambas bases (como el botón Respaldar ahora)"
  docker compose exec -T backup backup.sh postgres manual >/dev/null 2>&1 && _ok "respaldo PostgreSQL" || _falla "respaldo PostgreSQL"
  docker compose exec -T backup backup.sh mongo manual    >/dev/null 2>&1 && _ok "respaldo MongoDB"    || _falla "respaldo MongoDB"
  _pgval "select motor||' '||estado||' '||coalesce(detalle,'') from respaldo_log order by id_respaldo desc limit 2" | sed 's/^/         /'

  _titulo "4. Borrar y restaurar PostgreSQL"
  local antes despues
  antes=$(_pgval "select count(*) from cobro")
  borrar_cobros >/dev/null 2>&1
  [ "$(_pgval "select count(*) from cobro")" = 0 ] && _ok "borrar_cobros ($antes -> 0)" || _falla "borrar_cobros"
  restaurar_pg >/dev/null 2>&1
  despues=$(_pgval "select count(*) from cobro")
  [ "$despues" = "$antes" ] && _ok "restaurar_pg (cobros de vuelta: $despues)" || _falla "restaurar_pg (antes $antes, después $despues)"

  _titulo "5. Restaurar MongoDB"
  antes=$(_mgval 'db.consultas.countDocuments()')
  restaurar_mongo >/dev/null 2>&1
  despues=$(_mgval 'db.consultas.countDocuments()')
  [ "$despues" = "$antes" ] && _ok "restaurar_mongo (consultas: $despues)" || _falla "restaurar_mongo (antes $antes, después $despues)"

  _titulo "Resultado"
  [ "$_FALLAS" -eq 0 ] && _ok "todos los comandos de la VM funcionan" || _falla "$_FALLAS pasos fallaron (arriba)"
  echo "  Cuando termines de ensayar, deja todo limpio con: reiniciar_bases"
}

# Borra las bases y las vuelve a crear con el seed (como recién instaladas).
reiniciar_bases() {
  echo "Esto BORRA todos los datos (y los respaldos locales; los de Drive se quedan)"
  printf "y vuelve a cargar el seed. Escribe si para continuar: "; read -r ok
  [ "$ok" = si ] || { echo "Cancelado."; return 1; }
  docker compose down -v && docker compose up -d --build || return 1
  printf "Esperando a que las bases estén listas"
  local i
  for i in $(seq 1 60); do
    if docker compose ps postgres | grep -q healthy && docker compose ps mongo | grep -q healthy; then
      echo " listo."; estado_demo
      echo; echo "Ahora en Streamlit Cloud: Manage app -> Reboot app (para soltar conexiones viejas)."
      return 0
    fi
    printf "."; sleep 5
  done
  echo; echo "Las bases tardan más de 5 min. Revisa: docker compose ps y docker compose logs mongo"
}

ayuda() {
  cat <<'TXT'
Preparación:  estado_demo · datos_demo · ensayo_terminal · reiniciar_bases
Parte 1:      ver_paciente · ver_consulta · ver_cobro · ver_acceso <id_paciente>
Parte 2:      ver_denegado · concurrencia_mongo · ver_rollback <id_cita>
Respaldo:     contar_cobros · borrar_cobros · ./restaurar.sh listar · restaurar_pg · restaurar_mongo
Libres:       pgsu -c "..."   ·   mgsu --eval '...'
TXT
}
echo "Atajos de MediRed listos. Escribe: ayuda"
