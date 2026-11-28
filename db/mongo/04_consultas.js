// =====================================================================
// MediRed · MongoDB 7 · 04_consultas.js
// Consultas de negocio (necesidades de información del documento de diseño).
// Cada una indica el índice que la resuelve; 08_explain.js lo comprueba.
//
// Uso:  mongosh "<uri>" db/mongo/04_consultas.js
// Parámetros opcionales por entorno: MEDICO_ID, PACIENTE_ID, NIVELES,
// ESPECIALIDAD, HOSPITAL_ID, CIE10.
// La app (repositorios Python) usa los mismos pipelines.
// =====================================================================

const medired = db.getSiblingDB("medired");
const env = (k, d) => (process.env[k] !== undefined ? process.env[k] : d);
const MEDICO_ID = parseInt(env("MEDICO_ID", "1"));
const NIVELES = parseInt(env("NIVELES", "2"));              // 1 = contactos directos
const ESPECIALIDAD = env("ESPECIALIDAD", "Cardiología");
const HOSPITAL_ID = parseInt(env("HOSPITAL_ID", "1"));
const CIE10 = env("CIE10", "I10");
// paciente de ejemplo: el primero al que MEDICO_ID tiene acceso
const PACIENTE_ID = parseInt(env("PACIENTE_ID",
  String((medired.expedientes.findOne({ "acceso.medico_id": MEDICO_ID }, { paciente_id: 1 }) || { paciente_id: 1 }).paciente_id)));

function titulo(t) { print("\n=== " + t + " ==="); }
function tabla(docs) { if (docs.length) console.table(docs); else print("(sin resultados)"); }

// ---------------------------------------------------------------------
// Q1. Red de un médico hasta N niveles, con especialidad opcional (RF-09, CU-10)
//     $graphLookup recorre conexiones.medico_id -> _id (índice _id).
// ---------------------------------------------------------------------
function redMedico(medicoId, niveles, especialidad) {
  const pipeline = [
    { $match: { _id: medicoId } },
    { $graphLookup: {
        from: "medicos_red",
        startWith: "$conexiones.medico_id",
        connectFromField: "conexiones.medico_id",
        connectToField: "_id",
        maxDepth: niveles - 1,          // 0 = solo contactos directos
        depthField: "nivel",
        restrictSearchWithMatch: { activo: true },
        as: "red" } },
    { $unwind: "$red" },
    { $match: { "red._id": { $ne: medicoId } } },
    { $replaceWith: { $mergeObjects: ["$red", { nivel: { $toInt: { $add: ["$red.nivel", 1] } } }] } },
    { $project: { _id: 1, nombre: 1, especialidades: 1, nivel: 1,
                  hospitales: { $setUnion: ["$ubicaciones.hospital", []] } } },
    { $sort: { nivel: 1, nombre: 1 } }
  ];
  if (especialidad) pipeline.splice(4, 0, { $match: { "red.especialidades": especialidad } });
  return medired.medicos_red.aggregate(pipeline).toArray();
}

// ---------------------------------------------------------------------
// Q2. Especialistas de cierta especialidad en cierto hospital (RF-11)
//     Índices ix_especialidad / ix_hospital (arreglos: índices separados).
// ---------------------------------------------------------------------
function especialistas(especialidad, hospitalId) {
  return medired.medicos_red.find(
    { activo: true, especialidades: especialidad, "ubicaciones.hospital_id": hospitalId },
    { nombre: 1, especialidades: 1,
      ubicaciones: { $elemMatch: { hospital_id: hospitalId } } }
  ).sort({ nombre: 1 }).toArray()
   .map(m => ({ _id: m._id, nombre: m.nombre, consultorio: m.ubicaciones[0].consultorio,
                dias: m.ubicaciones[0].dias.join(", ") }));
}

// ---------------------------------------------------------------------
// Q3. Mis pacientes: expedientes a los que el médico tiene acceso (RN-07)
//     Índice ix_acceso_medico {acceso.medico_id, nombre_paciente} -> sin sort en memoria.
//     MongoDB no tiene seguridad por fila: la app SIEMPRE agrega este filtro.
// ---------------------------------------------------------------------
function misPacientes(medicoId) {
  return medired.expedientes.find(
    { "acceso.medico_id": medicoId },
    { _id: 0, paciente_id: 1, nombre_paciente: 1,
      acceso: { $elemMatch: { medico_id: medicoId } } }
  ).sort({ "acceso.medico_id": 1, nombre_paciente: 1 }).toArray()
   .map(e => ({ paciente_id: e.paciente_id, nombre: e.nombre_paciente,
                motivo: e.acceso[0].motivo, desde: e.acceso[0].desde.toISOString().slice(0, 10) }));
}

// ---------------------------------------------------------------------
// Q4. Expediente completo con las consultas vigentes (RF-08, CU-08)
//     El filtro por acceso va en el $match: si el médico no tiene permiso
//     no regresa nada. $lookup usa ix_historial {paciente_id, fecha}.
// ---------------------------------------------------------------------
function expedienteCompleto(pacienteId, medicoId, ultimas) {
  return medired.expedientes.aggregate([
    { $match: { paciente_id: pacienteId, "acceso.medico_id": medicoId } },
    { $lookup: {
        from: "consultas",
        let: { pid: "$paciente_id" },
        pipeline: [
          { $match: { $expr: { $eq: ["$paciente_id", "$$pid"] }, estado: { $ne: "reemplazada" } } },
          { $sort: { fecha: -1 } },
          { $limit: ultimas || 10 },
          { $project: { fecha: 1, especialidad: 1, medico_id: 1, diagnosticos: 1, nota: 1,
                        receta: 1, campos_especialidad: 1, version: 1 } }
        ],
        as: "consultas" } },
    { $lookup: { from: "medicos_red", localField: "consultas.medico_id", foreignField: "_id",
                 pipeline: [{ $project: { nombre: 1 } }], as: "medicos" } }
  ]).toArray()[0] || null;
}

// ---------------------------------------------------------------------
// Q5. Historial del paciente (línea de tiempo) - ix_historial
// ---------------------------------------------------------------------
function historial(pacienteId) {
  return medired.consultas.find(
    { paciente_id: pacienteId, estado: { $ne: "reemplazada" } },
    { _id: 0, fecha: 1, especialidad: 1, medico_id: 1, "diagnosticos.cie10": 1 }
  ).sort({ fecha: -1 }).toArray()
   .map(c => ({ fecha: c.fecha.toISOString().slice(0, 10), especialidad: c.especialidad,
                medico_id: c.medico_id, dx: c.diagnosticos.map(d => d.cie10).join(", ") }));
}

// ---------------------------------------------------------------------
// Q6. Pacientes con cierto diagnóstico (RF-12) - ix_diagnostico
//     Para el médico (datos clínicos); el admin usa la vista reporte_diagnosticos.
// ---------------------------------------------------------------------
function pacientesPorDiagnostico(cie10) {
  return medired.consultas.aggregate([
    { $match: { "diagnosticos.cie10": cie10, estado: { $ne: "reemplazada" } } },
    { $group: { _id: "$paciente_id", consultas: { $sum: 1 }, ultima: { $max: "$fecha" } } },
    { $lookup: { from: "expedientes", localField: "_id", foreignField: "paciente_id",
                 pipeline: [{ $project: { _id: 0, nombre_paciente: 1 } }], as: "e" } },
    { $project: { _id: 0, paciente_id: "$_id", nombre: { $first: "$e.nombre_paciente" }, consultas: 1,
                  ultima: { $dateToString: { date: "$ultima", format: "%Y-%m-%d" } } } },
    { $sort: { ultima: -1 } }
  ]).toArray();
}

// ---------------------------------------------------------------------
// Q7. Bandeja de referencias recibidas pendientes (CU-09) - ix_bandeja_entrada
// ---------------------------------------------------------------------
function bandejaReferencias(medicoId) {
  return medired.referencias.aggregate([
    { $match: { a_medico_id: medicoId, estado: "pendiente" } },
    { $sort: { creada_en: -1 } },
    { $lookup: { from: "medicos_red", localField: "de_medico_id", foreignField: "_id",
                 pipeline: [{ $project: { _id: 0, nombre: 1 } }], as: "de" } },
    { $lookup: { from: "expedientes", localField: "paciente_id", foreignField: "paciente_id",
                 pipeline: [{ $project: { _id: 0, nombre_paciente: 1 } }], as: "p" } },
    { $project: { _id: 1, paciente: { $first: "$p.nombre_paciente" }, de: { $first: "$de.nombre" },
                  urgencia: 1, motivo: 1, creada_en: 1 } }
  ]).toArray();
}

// ---------------------------------------------------------------------
// Q8. Consultas por especialidad y mes (reporte) - usa la colección completa
// ---------------------------------------------------------------------
function consultasPorEspecialidadMes() {
  return medired.consultas.aggregate([
    { $match: { estado: { $ne: "reemplazada" } } },
    { $group: { _id: { especialidad: "$especialidad",
                       mes: { $dateToString: { date: "$fecha", format: "%Y-%m" } } },
                consultas: { $sum: 1 }, pacientes: { $addToSet: "$paciente_id" } } },
    { $project: { _id: 0, especialidad: "$_id.especialidad", mes: "$_id.mes", consultas: 1,
                  pacientes: { $size: "$pacientes" } } },
    { $sort: { mes: 1, especialidad: 1 } }
  ]).toArray();
}

// ---------------------------------------------------------------------
// Q9. Quién me tiene en su red (conexiones entrantes) - ix_conexiones
// ---------------------------------------------------------------------
function quienMeConecta(medicoId) {
  return medired.medicos_red.find({ "conexiones.medico_id": medicoId },
    { nombre: 1, conexiones: { $elemMatch: { medico_id: medicoId } } }).toArray()
    .map(m => ({ _id: m._id, nombre: m.nombre, tipo: m.conexiones[0].tipo }));
}

// ---------------------------------------------------------------------
// Q10. Grados de separación entre dos médicos (camino más corto en la red)
// ---------------------------------------------------------------------
function gradosSeparacion(origen, destino) {
  const r = medired.medicos_red.aggregate([
    { $match: { _id: origen } },
    { $graphLookup: { from: "medicos_red", startWith: "$conexiones.medico_id",
                      connectFromField: "conexiones.medico_id", connectToField: "_id",
                      maxDepth: 5, depthField: "nivel", as: "red" } },
    { $project: { destino: { $filter: { input: "$red", cond: { $eq: ["$$this._id", destino] } } } } }
  ]).toArray();
  const d = r.length && r[0].destino[0];
  return d ? Number(d.nivel) + 1 : null;
}

// ---------------------------------------------------------------------
// Q11. Bitácora de un paciente (RF-13, solo admin) - ix_paciente_ts
// ---------------------------------------------------------------------
function bitacoraPaciente(pacienteId, limite) {
  return medired.auditoria.find({ paciente_id: pacienteId },
    { _id: 0, ts: 1, usuario: 1, rol: 1, accion: 1, coleccion: 1 })
    .sort({ ts: -1 }).limit(limite || 20).toArray()
    .map(a => Object.assign(a, { ts: a.ts.toISOString().replace("T", " ").slice(0, 16) }));
}

// =====================================================================
// Ejecución de ejemplo
// =====================================================================
titulo(`Q1 Red del médico ${MEDICO_ID} hasta ${NIVELES} niveles`);
tabla(redMedico(MEDICO_ID, NIVELES).map(m => ({ _id: m._id, nombre: m.nombre, nivel: m.nivel,
  especialidades: m.especialidades.join(", ") })));
titulo(`Q1b Red del médico ${MEDICO_ID} (${NIVELES} niveles) con especialidad ${ESPECIALIDAD}`);
tabla(redMedico(MEDICO_ID, NIVELES, ESPECIALIDAD).map(m => ({ _id: m._id, nombre: m.nombre, nivel: m.nivel,
  hospitales: m.hospitales.join(", ") })));
titulo(`Q2 Especialistas de ${ESPECIALIDAD} en el hospital ${HOSPITAL_ID}`);
tabla(especialistas(ESPECIALIDAD, HOSPITAL_ID));
titulo(`Q3 Pacientes a los que el médico ${MEDICO_ID} tiene acceso`);
tabla(misPacientes(MEDICO_ID).slice(0, 15));
titulo(`Q4 Expediente del paciente ${PACIENTE_ID} visto por el médico ${MEDICO_ID}`);
const exp = expedienteCompleto(PACIENTE_ID, MEDICO_ID, 3);
print(exp ? `${exp.nombre_paciente}: ${exp.consultas.length} consultas recientes, alergias: ` +
            (exp.antecedentes.alergias.map(a => a.sustancia).join(", ") || "ninguna") : "Sin permiso o sin expediente");
titulo(`Q4b El mismo expediente visto por un médico sin acceso`);
const sinAcceso = medired.medicos_red.findOne({ _id: { $nin: (medired.expedientes.findOne({ paciente_id: PACIENTE_ID }) || { acceso: [] }).acceso.map(a => a.medico_id) } });
print(sinAcceso ? `Médico ${sinAcceso._id}: ` + (expedienteCompleto(PACIENTE_ID, sinAcceso._id) ? "VE el expediente" : "no obtiene nada (RN-07)") : "(todos tienen acceso)");
titulo(`Q5 Historial del paciente ${PACIENTE_ID}`);
tabla(historial(PACIENTE_ID));
titulo(`Q6 Pacientes con diagnóstico ${CIE10}`);
tabla(pacientesPorDiagnostico(CIE10).slice(0, 15));
titulo(`Q7 Referencias pendientes para el médico ${MEDICO_ID}`);
tabla(bandejaReferencias(MEDICO_ID).map(r => ({ paciente: r.paciente, de: r.de, urgencia: r.urgencia })));
titulo("Q8 Consultas por especialidad y mes (primeras 12 filas)");
tabla(consultasPorEspecialidadMes().slice(0, 12));
titulo(`Q9 Médicos que tienen al ${MEDICO_ID} en su red`);
tabla(quienMeConecta(MEDICO_ID));
titulo(`Q10 Grados de separación entre el médico ${MEDICO_ID} y el 8`);
print(gradosSeparacion(MEDICO_ID, 8));
titulo(`Q11 Bitácora del paciente ${PACIENTE_ID}`);
tabla(bitacoraPaciente(PACIENTE_ID, 10));
titulo("Vista reporte_diagnosticos (la que ve el administrador)");
tabla(medired.reporte_diagnosticos.find().limit(10).toArray());
