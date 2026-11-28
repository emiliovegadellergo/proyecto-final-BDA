// =====================================================================
// MediRed · MongoDB 7 · 02_seguridad.js
// Roles personalizados por colección (mínimo privilegio) y usuarios de
// aplicación. Las contraseñas NO están en el repositorio: se leen de
// variables de entorno.
//
//   MONGO_APP_ADMIN_PASSWORD      -> usuario app_admin
//   MONGO_APP_RECEPCION_PASSWORD  -> usuario app_recepcion
//   MONGO_APP_MEDICO_PASSWORD     -> usuario app_medico
//   MONGO_APP_RESPALDO_PASSWORD   -> usuario app_respaldo
//
// Los usuarios viven en la base "medired" (authSource=medired) y usan
// SCRAM-SHA-256. Es idempotente: si el rol/usuario existe, lo actualiza.
// =====================================================================

const medired = db.getSiblingDB("medired");

// ---------- contraseñas desde el entorno ----------------------------------
function secreto(nombre) {
  const v = process.env[nombre];
  if (!v || v.length < 12) {
    throw new Error(`Falta la variable de entorno ${nombre} (mínimo 12 caracteres)`);
  }
  return v;
}

// privilegio sobre una colección de medired
const en = (coleccion, acciones) => ({ resource: { db: "medired", collection: coleccion }, actions: acciones });

// Acciones agrupadas
const LEER = ["find"];
const CREAR = ["insert"];
const MODIFICAR = ["update"];
const BORRAR = ["remove"];

// ---------- roles ---------------------------------------------------------
// Matriz de privilegios (✓ = permitido). Nadie tiene update/remove en
// auditoria (RN-10) y nadie borra notas clínicas (RN-11).
//
//                         expedientes   consultas     medicos_red      referencias    auditoria  reporte_diag.
//  rol_recepcion          insert,update -             find             find,update*   insert     -
//  rol_medico             find,ins,upd  find,ins,upd  find,update      find,ins,upd   insert     find
//  rol_admin              -             -             CRUD             find           find,ins   find
//
//  * recepción solo escribe referencias.cita_id al agendar la cita de una
//    referencia aceptada; la app nunca le da otros campos.
//  recepción tiene update en expedientes sin find: puede actualizar la copia
//  del nombre del paciente pero no puede LEER el contenido clínico.
const ROLES = {
  rol_recepcion: [
    en("expedientes", CREAR.concat(MODIFICAR)),
    en("medicos_red", LEER),
    en("referencias", LEER.concat(MODIFICAR)),
    en("auditoria", CREAR)
  ],
  rol_medico: [
    en("expedientes", LEER.concat(CREAR, MODIFICAR)),
    en("consultas", LEER.concat(CREAR, MODIFICAR)),
    en("medicos_red", LEER.concat(MODIFICAR)),
    en("referencias", LEER.concat(CREAR, MODIFICAR)),
    en("auditoria", CREAR),
    en("reporte_diagnosticos", LEER)
  ],
  rol_admin: [
    en("medicos_red", LEER.concat(CREAR, MODIFICAR, BORRAR)),
    en("referencias", LEER),
    en("auditoria", LEER.concat(CREAR)),
    en("reporte_diagnosticos", LEER),
    // monitoreo: listar colecciones e índices y ver estadísticas
    { resource: { db: "medired", collection: "" }, actions: ["listCollections", "listIndexes", "collStats", "dbStats"] }
  ]
};

print("MediRed · creando roles");
for (const [rol, privilegios] of Object.entries(ROLES)) {
  if (medired.getRole(rol)) {
    medired.updateRole(rol, { privileges: privilegios, roles: [] });
    print(`  ~ ${rol}: actualizado`);
  } else {
    medired.createRole({ role: rol, privileges: privilegios, roles: [] });
    print(`  + ${rol}: creado`);
  }
}

// ---------- usuarios de aplicación ---------------------------------------
const USUARIOS = [
  { user: "app_recepcion", pwd: secreto("MONGO_APP_RECEPCION_PASSWORD"),
    roles: [{ role: "rol_recepcion", db: "medired" }] },
  { user: "app_medico", pwd: secreto("MONGO_APP_MEDICO_PASSWORD"),
    roles: [{ role: "rol_medico", db: "medired" }] },
  { user: "app_admin", pwd: secreto("MONGO_APP_ADMIN_PASSWORD"),
    roles: [{ role: "rol_admin", db: "medired" }] },
  // respaldo: roles integrados backup/restore (mongodump --oplog lee local.oplog.rs)
  { user: "app_respaldo", pwd: secreto("MONGO_APP_RESPALDO_PASSWORD"),
    roles: [{ role: "backup", db: "admin" }, { role: "restore", db: "admin" }] }
];

print("MediRed · creando usuarios");
for (const u of USUARIOS) {
  const datos = { pwd: u.pwd, roles: u.roles, mechanisms: ["SCRAM-SHA-256"] };
  if (medired.getUser(u.user)) {
    medired.updateUser(u.user, datos);
    print(`  ~ ${u.user}: actualizado`);
  } else {
    medired.createUser(Object.assign({ user: u.user }, datos));
    print(`  + ${u.user}: creado`);
  }
}

print("MediRed · seguridad lista. Usuarios: " +
      medired.getUsers().users.map(u => `${u.user} [${u.roles.map(r => r.role).join(", ")}]`).join("; "));
