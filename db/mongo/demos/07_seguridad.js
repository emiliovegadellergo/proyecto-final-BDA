// =====================================================================
// MediRed · MongoDB 7 · demos/07_seguridad.js          (RNF-04)
// Se conecta con cada usuario de aplicación e intenta las mismas
// operaciones: unas pasan y otras reciben "not authorized".
//
// Variables de entorno:
//   MONGO_HOST        host:puerto (default localhost:27017)
//   MONGO_TLS_CA      ruta al ca.pem si el servidor exige TLS (opcional)
//   MONGO_APP_*_PASSWORD  las mismas de 02_seguridad.js
// Uso: mongosh --nodb db/mongo/demos/07_seguridad.js
// =====================================================================

const HOST = process.env.MONGO_HOST || "localhost:27017";
const TLS = process.env.MONGO_TLS_CA ? `&tls=true&tlsCAFile=${encodeURIComponent(process.env.MONGO_TLS_CA)}` : "";

function conectar(usuario, variable) {
  const pwd = encodeURIComponent(process.env[variable] || "");
  return new Mongo(`mongodb://${usuario}:${pwd}@${HOST}/medired?authSource=medired&directConnection=true${TLS}`)
    .getDB("medired");
}

function intentar(descripcion, fn) {
  try {
    const r = fn();
    print(`  ✔ PERMITIDO  ${descripcion}${r !== undefined ? "  -> " + r : ""}`);
  } catch (err) {
    const denegado = err.code === 13 || /not authorized|Unauthorized/i.test(err.message);
    print(`  ${denegado ? "✘ DENEGADO " : "! ERROR    "} ${descripcion}  -> ${denegado ? "not authorized (code 13)" : err.message}`);
  }
}

const PRUEBAS = [
  ["app_recepcion", "MONGO_APP_RECEPCION_PASSWORD"],
  ["app_medico", "MONGO_APP_MEDICO_PASSWORD"],
  ["app_admin", "MONGO_APP_ADMIN_PASSWORD"]
];

for (const [usuario, variable] of PRUEBAS) {
  print(`\n=== ${usuario} ===`);
  const d = conectar(usuario, variable);
  intentar("leer un expediente clínico", () => d.expedientes.findOne({}, { nombre_paciente: 1 }).nombre_paciente);
  intentar("leer notas de consultas", () => d.consultas.countDocuments({}) + " consultas");
  intentar("ver la red de médicos", () => d.medicos_red.countDocuments({}) + " médicos");
  intentar("ver reporte por diagnóstico (vista)", () => d.reporte_diagnosticos.find().limit(1).toArray()[0].cie10);
  intentar("leer la bitácora de auditoría", () => d.auditoria.countDocuments({}) + " eventos");
  intentar("BORRAR eventos de auditoría", () => d.auditoria.deleteOne({}).deletedCount + " borrados");
  intentar("MODIFICAR la bitácora", () => d.auditoria.updateOne({}, { $set: { usuario: "x" } }).modifiedCount);
  intentar("BORRAR una consulta (RN-11)", () => d.consultas.deleteOne({ _id: null }).deletedCount + " borradas");
  intentar("eliminar la colección expedientes", () => d.expedientes.drop());
}
print("\nNota: recepción puede insertar expedientes vacíos y actualizar el nombre del paciente,");
print("pero no puede LEERLOS: tiene insert/update sin find (mínimo privilegio).");
