// =====================================================================
// MediRed · MongoDB 7 · demos/05_transacciones.js      (RNF-01, CU-06)
// Transacción multi-documento: al atender una consulta se escriben 3
// documentos en 3 colecciones, todo o nada.
//   1) insert en consultas      2) update del expediente (version + acceso)
//   3) insert en auditoria
// Escena A: todo bien -> commit.  Escena B: falla el paso 3 -> abort y no
// queda NADA a medias (ni consulta, ni cambio en el expediente).
//
// Requiere replica set (las transacciones no existen en un mongod suelto).
// Uso: mongosh "<uri del usuario root>" db/mongo/demos/05_transacciones.js
// (root porque la demo cuenta eventos de auditoría, que app_medico no puede leer)
// =====================================================================

const medired = db.getSiblingDB("medired");
const MEDICO_ID = parseInt(process.env.MEDICO_ID || "1");
const exp0 = medired.expedientes.findOne({ "acceso.medico_id": MEDICO_ID });
const CITA_DEMO = 900000 + Math.floor(Math.random() * 99999);   // id que no choca con el seed

function estado(t) {
  const e = medired.expedientes.findOne({ _id: exp0._id });
  print(`${t}: expediente v${e.version} | consultas del paciente=${medired.consultas.countDocuments({ paciente_id: exp0.paciente_id })}` +
        ` | eventos de auditoría=${medired.auditoria.countDocuments({ paciente_id: exp0.paciente_id })}`);
}

function atenderConsulta(accionAuditoria) {
  const session = db.getMongo().startSession();
  const s = session.getDatabase("medired");
  session.startTransaction({ readConcern: { level: "snapshot" }, writeConcern: { w: "majority" } });
  try {
    const e = s.expedientes.findOne({ _id: exp0._id });
    const ahora = new Date();
    const consulta = {
      expediente_id: e._id, paciente_id: e.paciente_id, medico_id: MEDICO_ID, cita_id: CITA_DEMO,
      especialidad: "Medicina General", fecha: ahora,
      signos_vitales: { ta_sistolica: 120, ta_diastolica: 80, fc: 72, temp_c: 36.6 },
      nota: { subjetivo: "Demo de transacción", objetivo: "Sin alteraciones", analisis: "Sano", plan: "Alta" },
      diagnosticos: [{ cie10: "Z00.0", descripcion: "Examen médico general" }],
      receta: [], estudios: [], campos_especialidad: {},
      estado: "pendiente_sincronizar", version: NumberInt(1), reemplaza_a: null, creada_en: ahora
    };
    const r = s.consultas.insertOne(consulta);
    print("  1) consulta insertada " + r.insertedId);

    // control optimista también dentro de la transacción
    const u = s.expedientes.updateOne({ _id: e._id, version: e.version },
                                      { $inc: { version: NumberInt(1) }, $set: { actualizado_en: ahora } });
    if (u.matchedCount !== 1) throw new Error("Conflicto de versión en el expediente");
    print("  2) expediente actualizado a v" + (e.version + 1));

    s.auditoria.insertOne({ ts: ahora, usuario: "medico" + MEDICO_ID, rol: "medico", accion: accionAuditoria,
                            coleccion: "consultas", documento_id: r.insertedId, paciente_id: e.paciente_id,
                            detalle: { cita_id: CITA_DEMO, demo: true } });
    print("  3) auditoría escrita");
    session.commitTransaction();
    print("  COMMIT");
  } catch (err) {
    session.abortTransaction();
    print("  ERROR: " + (err.errInfo ? "Document failed validation (auditoria.accion inválida)" : err.message));
    print("  ABORT -> se revierte todo");
  } finally {
    session.endSession();
  }
}

print("\n=== Escena B: falla el 3er paso (auditoría inválida) ===");
estado("antes ");
atenderConsulta("accion_que_no_existe");   // viola el $jsonSchema de auditoria
estado("después");

print("\n=== Escena A: todo correcto ===");
estado("antes ");
atenderConsulta("crear");
estado("después");

// limpieza de la demo (como administrador; app_medico no puede borrar auditoría)
if (process.env.LIMPIAR === "1") {
  medired.consultas.deleteMany({ cita_id: CITA_DEMO });
  medired.auditoria.deleteMany({ "detalle.cita_id": CITA_DEMO });
}
