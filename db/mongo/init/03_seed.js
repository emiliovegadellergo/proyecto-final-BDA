// =====================================================================
// MediRed · MongoDB 7 · 03_seed.js   (ARCHIVO GENERADO, no editar a mano)
// Generado por db/mongo/seed/generar_seed.py desde: db/seed/seed_pg.json
// Ids compartidos con PostgreSQL: paciente_id, medico_id, cita_id, hospital_id.
// Conteos: medicos_red=25, expedientes=3000, consultas=19904, referencias=160, auditoria=589
//
// Los documentos viven en 03_seed.json.gz (Extended JSON comprimido, junto a
// este archivo) porque son ~20 000 consultas. El entrypoint de Docker ignora
// el .gz y solo ejecuta este .js.
//
// Vacía y vuelve a cargar las 5 colecciones de "medired". Corre igual en
// /docker-entrypoint-initdb.d o con mongosh contra el replica set:
//   mongosh "<uri>" db/mongo/init/03_seed.js
// =====================================================================

const fs = require("fs");
const zlib = require("zlib");
const carpeta = (typeof __dirname !== "undefined") ? __dirname : "/docker-entrypoint-initdb.d";
const medired = db.getSiblingDB("medired");
const texto = zlib.gunzipSync(fs.readFileSync(carpeta + "/03_seed.json.gz")).toString("utf8");
const DATOS = EJSON.parse(texto, { relaxed: false });  // enteros -> int32, $date -> Date, $oid -> ObjectId

for (const coleccion of ["auditoria", "referencias", "consultas", "expedientes", "medicos_red"]) {
  medired.getCollection(coleccion).deleteMany({});
}
for (const coleccion of ["medicos_red", "expedientes", "consultas", "referencias", "auditoria"]) {
  const docs = DATOS[coleccion];
  for (let i = 0; i < docs.length; i += 5000) {
    medired.getCollection(coleccion).insertMany(docs.slice(i, i + 5000), { ordered: true });
  }
  print(`  + ${coleccion}: ${medired.getCollection(coleccion).countDocuments()} documentos`);
}
print("MediRed · seed cargado");
