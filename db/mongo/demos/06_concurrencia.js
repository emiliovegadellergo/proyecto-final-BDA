// =====================================================================
// MediRed · MongoDB 7 · demos/06_concurrencia.js       (RNF-02)
// Cuatro mecanismos de concurrencia, cada uno con dos "usuarios" que
// chocan. Simula dos pestañas de Streamlit con dos sesiones del driver.
//
//  1. Control optimista con `version` (dos médicos editan el expediente)
//  2. Corrección de nota (RN-11) concurrente: solo una nueva versión gana
//  3. Conflicto de escritura entre dos transacciones (WriteConflict)
//  4. Aceptar una referencia dos veces / referencia duplicada
//
// Uso: mongosh "<uri>" db/mongo/demos/06_concurrencia.js
// =====================================================================

const medired = db.getSiblingDB("medired");
const ok = (t) => print("  ✔ " + t);
const choque = (t) => print("  ✘ " + t);

// ---------------------------------------------------------------------
print("\n=== 1. Control optimista: dos médicos editan el mismo expediente ===");
const e = medired.expedientes.findOne({}, { _id: 1, version: 1, paciente_id: 1 });
const vA = e.version, vB = e.version;            // ambos cargaron la misma versión
print(`  Médico A y médico B abren el expediente del paciente ${e.paciente_id} (versión ${vA})`);

function guardarAlergia(quien, versionLeida, sustancia) {
  const r = medired.expedientes.updateOne(
    { _id: e._id, version: versionLeida },                     // solo si nadie lo cambió
    { $push: { "antecedentes.alergias": { sustancia, severidad: "leve" } },
      $inc: { version: NumberInt(1) }, $set: { actualizado_en: new Date() } },
    { writeConcern: { w: "majority" } });
  if (r.modifiedCount === 1) ok(`${quien} guardó (versión ${versionLeida} -> ${versionLeida + 1})`);
  else choque(`${quien}: el expediente cambió desde que lo abriste (esperaba v${versionLeida}). Recarga y vuelve a intentar.`);
  return r.modifiedCount === 1;
}
guardarAlergia("Médico A", vA, "Ibuprofeno");
guardarAlergia("Médico B", vB, "Naproxeno");
const e2 = medired.expedientes.findOne({ _id: e._id });
print(`  Médico B recarga (v${e2.version}) y reintenta:`);
guardarAlergia("Médico B", e2.version, "Naproxeno");
// deshacer demo
medired.expedientes.updateOne({ _id: e._id }, { $pull: { "antecedentes.alergias": { sustancia: { $in: ["Ibuprofeno", "Naproxeno"] } } } });

// ---------------------------------------------------------------------
print("\n=== 2. Dos correcciones simultáneas de la misma nota (RN-11) ===");
const c = medired.consultas.findOne({ estado: "sincronizada" });
function corregir(quien, original, textoPlan) {
  const session = db.getMongo().startSession();
  const s = session.getDatabase("medired");
  session.startTransaction({ readConcern: { level: "snapshot" }, writeConcern: { w: "majority" } });
  try {
    // marcar la versión vigente como reemplazada SOLO si sigue vigente y en la versión leída
    const r = s.consultas.updateOne({ _id: original._id, version: original.version, estado: "sincronizada" },
                                    { $set: { estado: "reemplazada" }, $inc: { version: NumberInt(1) } });
    if (r.matchedCount !== 1) throw new Error("la nota ya fue corregida por alguien más");
    const nueva = Object.assign({}, original, { _id: new ObjectId(), reemplaza_a: original._id,
      version: NumberInt(1), creada_en: new Date(), nota: Object.assign({}, original.nota, { plan: textoPlan }) });
    s.consultas.insertOne(nueva);
    session.commitTransaction();
    ok(`${quien} creó la corrección ${nueva._id}`);
    return nueva;
  } catch (err) {
    session.abortTransaction();
    choque(`${quien}: ${err.message}`);
  } finally { session.endSession(); }
}
const leidaA = medired.consultas.findOne({ _id: c._id });
const leidaB = medired.consultas.findOne({ _id: c._id });
const nuevaA = corregir("Médico A", leidaA, c.nota.plan + " (corrección A)");
corregir("Médico B", leidaB, c.nota.plan + " (corrección B)");
print("  Versiones de la nota para la cita " + c.cita_id + ": " +
      medired.consultas.find({ cita_id: c.cita_id }, { estado: 1 }).toArray().map(x => x.estado).join(", "));
// deshacer demo
if (nuevaA) { medired.consultas.deleteOne({ _id: nuevaA._id });
              medired.consultas.updateOne({ _id: c._id }, { $set: { estado: "sincronizada", version: c.version } }); }

// ---------------------------------------------------------------------
print("\n=== 3. Dos transacciones escriben el mismo documento (WriteConflict) ===");
const s1 = db.getMongo().startSession(), s2 = db.getMongo().startSession();
const t1 = s1.getDatabase("medired").expedientes, t2 = s2.getDatabase("medired").expedientes;
s1.startTransaction(); s2.startTransaction();
t1.updateOne({ _id: e._id }, { $set: { actualizado_en: new Date() } });
ok("Transacción 1 modificó el expediente (sin confirmar)");
try {
  t2.updateOne({ _id: e._id }, { $set: { actualizado_en: new Date() } });
  ok("Transacción 2 también (no esperado)");
} catch (err) {
  choque(`Transacción 2: ${err.codeName} [${(err.errorLabels || []).join(", ")}] -> la app reintenta la transacción completa`);
  s2.abortTransaction();
}
s1.commitTransaction(); ok("Transacción 1 confirmada");
s1.endSession(); s2.endSession();

// ---------------------------------------------------------------------
print("\n=== 4. Dos clics en \"Aceptar\" la misma referencia y referencia duplicada ===");
const ref = medired.referencias.findOne({ estado: "pendiente" });
function aceptar(quien) {
  const r = medired.referencias.updateOne({ _id: ref._id, estado: "pendiente" },
    { $set: { estado: "aceptada", respondida_en: new Date() }, $inc: { version: NumberInt(1) } });
  if (r.modifiedCount) ok(`${quien} aceptó la referencia`); else choque(`${quien}: la referencia ya fue respondida`);
}
aceptar("Pestaña 1"); aceptar("Pestaña 2");
medired.referencias.updateOne({ _id: ref._id }, { $set: { estado: "pendiente", respondida_en: null, version: ref.version } });
try {
  const dup = Object.assign({}, ref, { _id: new ObjectId(), creada_en: new Date() });
  medired.referencias.insertOne(dup);
  ok("referencia duplicada insertada (no esperado)");
} catch (err) {
  choque(`Segunda referencia pendiente del mismo paciente al mismo médico: E${err.code} ${err.codeName || "DuplicateKey"} (índice ux_pendiente)`);
}
