// =====================================================================
// MediRed · MongoDB 7 · demos/08_explain.js            (RNF-06)
// Evidencia de eficiencia: cada consulta de 04_consultas.js se ejecuta
// con .explain("executionStats") SIN índice (hint {$natural:1} = COLLSCAN)
// y CON su índice (IXSCAN). Para que la diferencia se note, primero se
// copia `consultas` a una colección temporal y se multiplica hasta VOLUMEN
// documentos con pacientes sintéticos. Al final se borra.
//
// Uso:  VOLUMEN=100000 mongosh "<uri admin>" db/mongo/demos/08_explain.js
// =====================================================================

const medired = db.getSiblingDB("medired");
const VOLUMEN = parseInt(process.env.VOLUMEN || "100000");
const B = "bench_consultas";

// ---------- 1. preparar volumen ------------------------------------------
medired.getCollection(B).drop();
const base = medired.consultas.find({}, { _id: 0 }).toArray();
const copias = Math.ceil(VOLUMEN / base.length);
print(`Generando ${copias * base.length} consultas sintéticas a partir de ${base.length} reales...`);
for (let k = 0; k < copias; k++) {
  medired.getCollection(B).insertMany(base.map(c => Object.assign({}, c, {
    paciente_id: c.paciente_id + k * 1000,        // pacientes distintos por copia
    cita_id: c.cita_id + k * 1000,
    fecha: new Date(c.fecha.getTime() - k * 86400000)
  })), { ordered: false });
}
const bench = medired.getCollection(B);
// mismos índices que la colección real (ver init/01_colecciones.js)
bench.createIndex({ paciente_id: 1, fecha: -1 }, { name: "ix_historial" });
bench.createIndex({ "diagnosticos.cie10": 1, paciente_id: 1 }, { name: "ix_diagnostico" });
bench.createIndex({ medico_id: 1, fecha: -1 }, { name: "ix_medico_fecha" });

// ---------- 2. medir ------------------------------------------------------
function etapas(plan) {                       // "FETCH > IXSCAN" o "COLLSCAN"
  const out = []; let p = plan;
  while (p) { out.push(p.stage + (p.indexName ? `(${p.indexName})` : "")); p = p.inputStage; }
  return out.join(" > ");
}
function medir(nombre, cursorFn) {
  const filas = [];
  for (const [modo, hint] of [["sin índice", { $natural: 1 }], ["con índice", null]]) {
    let cur = cursorFn();
    if (hint) cur = cur.hint(hint);
    const ex = cur.explain("executionStats");
    const st = ex.executionStats;
    filas.push({ consulta: nombre, modo, plan: etapas(ex.queryPlanner.winningPlan.queryPlan || ex.queryPlanner.winningPlan),
                 devueltos: st.nReturned, llaves_examinadas: st.totalKeysExamined,
                 docs_examinados: st.totalDocsExamined, ms: st.executionTimeMillis });
  }
  return filas;
}
const pacienteMuestra = base[0].paciente_id + 7000;
const resultados = []
  .concat(medir("Historial de un paciente", () => bench.find({ paciente_id: pacienteMuestra }).sort({ fecha: -1 })))
  .concat(medir("Pacientes con dx I10", () => bench.find({ "diagnosticos.cie10": "I10" }, { paciente_id: 1, _id: 0 })))
  .concat(medir("Últimas 20 consultas de un médico", () => bench.find({ medico_id: 3 }).sort({ fecha: -1 }).limit(20)));
console.table(resultados);

// Índices de las colecciones reales, también con explain
print("\nColecciones reales (plan ganador):");
const reales = [
  ["expedientes: mis pacientes (RN-07)", medired.expedientes.find({ "acceso.medico_id": 1 }).sort({ "acceso.medico_id": 1, nombre_paciente: 1 })],
  ["medicos_red: especialistas", medired.medicos_red.find({ especialidades: "Cardiología", "ubicaciones.hospital_id": 1 })],
  ["referencias: bandeja de entrada", medired.referencias.find({ a_medico_id: 1, estado: "pendiente" }).sort({ creada_en: -1 })],
  ["auditoria: bitácora de un paciente", medired.auditoria.find({ paciente_id: 1 }).sort({ ts: -1 }).limit(20)]
];
console.table(reales.map(([n, cur]) => {
  const ex = cur.explain("executionStats");
  return { consulta: n, plan: etapas(ex.queryPlanner.winningPlan.queryPlan || ex.queryPlanner.winningPlan),
           devueltos: ex.executionStats.nReturned, docs_examinados: ex.executionStats.totalDocsExamined };
}));

if (process.env.CONSERVAR !== "1") { bench.drop(); print(`(colección ${B} eliminada)`); }
