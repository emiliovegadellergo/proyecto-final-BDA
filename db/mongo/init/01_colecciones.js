// =====================================================================
// MediRed · MongoDB 7 · 01_colecciones.js
// Crea las 5 colecciones de la base "medired" con validación $jsonSchema,
// sus índices y la vista de reporte para el administrador.
//
// Uso:  mongosh "mongodb://<admin>@host:27017/admin?tls=true" db/mongo/init/01_colecciones.js
// También corre sin cambios en /docker-entrypoint-initdb.d (imagen mongo:7).
// Es idempotente: si la colección existe, actualiza su validador (collMod).
// =====================================================================

const medired = db.getSiblingDB("medired");

// ---------- utilidades ----------------------------------------------------
function crearOActualizar(nombre, validator) {
  const existe = medired.getCollectionNames().includes(nombre);
  const opciones = {
    validator,
    validationLevel: "strict",   // valida inserts y updates
    validationAction: "error"    // rechaza el documento inválido
  };
  if (existe) {
    medired.runCommand(Object.assign({ collMod: nombre }, opciones));
    print(`  ~ ${nombre}: validador actualizado`);
  } else {
    medired.createCollection(nombre, opciones);
    print(`  + ${nombre}: creada`);
  }
}

// Fragmentos reutilizables de esquema
const ENTERO_POS = { bsonType: ["int", "long"], minimum: 1 };
const TEXTO = (max) => ({ bsonType: "string", minLength: 1, maxLength: max });
const FECHA = { bsonType: "date" };
const CIE10 = {
  bsonType: "object",
  required: ["cie10", "descripcion"],
  additionalProperties: false,
  properties: {
    cie10: { bsonType: "string", pattern: "^[A-Z][0-9]{2}(\\.[0-9A-Z]{1,4})?$",
             description: "Código CIE-10, p. ej. I10 o E11.9" },
    descripcion: TEXTO(200)
  }
};
const DIAS = { enum: ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"] };

print("MediRed · creando colecciones en 'medired'");

// =====================================================================
// 1. expedientes: un documento por paciente (datos clínicos estables)
// =====================================================================
crearOActualizar("expedientes", {
  $jsonSchema: {
    bsonType: "object",
    title: "Expediente clínico de un paciente",
    required: ["paciente_id", "nombre_paciente", "datos_generales", "antecedentes",
               "acceso", "creado_en", "actualizado_en", "version"],
    additionalProperties: false,
    properties: {
      _id: { bsonType: "objectId" },
      paciente_id: Object.assign({ description: "id_paciente de PostgreSQL (llave compartida)" }, ENTERO_POS),
      nombre_paciente: Object.assign({ description: "Copia del nombre; la fuente oficial es PostgreSQL" }, TEXTO(160)),
      datos_generales: {
        bsonType: "object",
        required: ["fecha_nacimiento", "sexo"],
        additionalProperties: false,
        properties: {
          fecha_nacimiento: FECHA,
          sexo: { enum: ["F", "M", "X"] },
          tipo_sangre: { enum: ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", null] }
        }
      },
      antecedentes: {
        bsonType: "object",
        required: ["alergias", "cronicas", "quirurgicos", "familiares"],
        additionalProperties: false,
        properties: {
          alergias: { bsonType: "array", items: {
            bsonType: "object", required: ["sustancia"], additionalProperties: false,
            properties: { sustancia: TEXTO(120), reaccion: { bsonType: "string" },
                          severidad: { enum: ["leve", "moderada", "grave"] } } } },
          cronicas: { bsonType: "array", items: {
            bsonType: "object", required: ["cie10", "descripcion"], additionalProperties: false,
            properties: { cie10: CIE10.properties.cie10, descripcion: TEXTO(200), desde: FECHA } } },
          quirurgicos: { bsonType: "array", items: {
            bsonType: "object", required: ["procedimiento"], additionalProperties: false,
            properties: { procedimiento: TEXTO(200), fecha: FECHA } } },
          familiares: { bsonType: "array", items: {
            bsonType: "object", required: ["parentesco", "padecimiento"], additionalProperties: false,
            properties: { parentesco: TEXTO(60), padecimiento: TEXTO(200) } } }
        }
      },
      acceso: {
        bsonType: "array",
        description: "Médicos con permiso de leer el expediente (RN-07, RN-08)",
        items: {
          bsonType: "object",
          required: ["medico_id", "motivo", "desde"],
          additionalProperties: false,
          properties: {
            medico_id: ENTERO_POS,
            motivo: { enum: ["tratante", "referencia"] },
            referencia_id: { bsonType: ["objectId", "null"] },
            desde: FECHA
          }
        }
      },
      creado_en: FECHA,
      actualizado_en: FECHA,
      version: { bsonType: ["int", "long"], minimum: 1,
                 description: "Control optimista: se incrementa en cada update" }
    }
  }
});

// =====================================================================
// 2. consultas: una consulta atendida (nota clínica). Va fuera del
//    expediente para que este no crezca sin límite (tope 16 MB).
// =====================================================================
crearOActualizar("consultas", {
  $jsonSchema: {
    bsonType: "object",
    title: "Consulta atendida",
    required: ["expediente_id", "paciente_id", "medico_id", "cita_id", "especialidad",
               "fecha", "nota", "diagnosticos", "estado", "version", "reemplaza_a", "creada_en"],
    additionalProperties: false,
    properties: {
      _id: { bsonType: "objectId" },
      expediente_id: { bsonType: "objectId" },
      paciente_id: ENTERO_POS,
      medico_id: ENTERO_POS,
      cita_id: Object.assign({ description: "id_cita de PostgreSQL" }, ENTERO_POS),
      especialidad: TEXTO(80),
      fecha: FECHA,
      signos_vitales: {
        bsonType: "object",
        additionalProperties: false,
        properties: {
          ta_sistolica: { bsonType: ["int", "double"], minimum: 40, maximum: 300 },
          ta_diastolica: { bsonType: ["int", "double"], minimum: 20, maximum: 200 },
          fc: { bsonType: ["int", "double"], minimum: 20, maximum: 250 },
          fr: { bsonType: ["int", "double"], minimum: 5, maximum: 80 },
          temp_c: { bsonType: ["int", "double"], minimum: 30, maximum: 45 },
          spo2: { bsonType: ["int", "double"], minimum: 50, maximum: 100 },
          peso_kg: { bsonType: ["int", "double"], minimum: 0.3, maximum: 400 },
          talla_cm: { bsonType: ["int", "double"], minimum: 20, maximum: 250 }
        }
      },
      nota: {
        bsonType: "object",
        description: "Nota en formato SOAP",
        required: ["subjetivo", "objetivo", "analisis", "plan"],
        additionalProperties: false,
        properties: {
          subjetivo: TEXTO(5000), objetivo: TEXTO(5000),
          analisis: TEXTO(5000), plan: TEXTO(5000)
        }
      },
      diagnosticos: { bsonType: "array", minItems: 1, items: CIE10 },
      receta: { bsonType: "array", items: {
        bsonType: "object", required: ["medicamento", "dosis", "frecuencia"], additionalProperties: false,
        properties: { medicamento: TEXTO(120), dosis: TEXTO(60), frecuencia: TEXTO(60),
                      duracion: { bsonType: "string" } } } },
      estudios: { bsonType: "array", items: {
        bsonType: "object", required: ["tipo", "nombre"], additionalProperties: false,
        properties: { tipo: { enum: ["laboratorio", "imagen", "gabinete"] }, nombre: TEXTO(120),
                      resultado: { bsonType: "string" } } } },
      campos_especialidad: {
        bsonType: "object",
        description: "Libre: cambia según la especialidad (cardiología, pediatría, ...)"
      },
      estado: { enum: ["pendiente_sincronizar", "sincronizada", "reemplazada"],
                description: "pendiente_sincronizar si PostgreSQL aún no marca la cita como atendida" },
      version: { bsonType: ["int", "long"], minimum: 1 },
      reemplaza_a: { bsonType: ["objectId", "null"],
                     description: "RN-11: la corrección apunta a la versión anterior" },
      creada_en: FECHA
    }
  }
});

// =====================================================================
// 3. medicos_red: un médico como nodo de la red (_id = id_medico)
// =====================================================================
crearOActualizar("medicos_red", {
  $jsonSchema: {
    bsonType: "object",
    title: "Médico en la red",
    required: ["_id", "nombre", "especialidades", "ubicaciones", "conexiones", "activo", "actualizado_en"],
    additionalProperties: false,
    properties: {
      _id: Object.assign({ description: "id_medico de PostgreSQL" }, ENTERO_POS),
      nombre: TEXTO(160),
      especialidades: { bsonType: "array", minItems: 1, uniqueItems: true, items: TEXTO(80) },
      ubicaciones: { bsonType: "array", items: {
        bsonType: "object", required: ["hospital_id", "hospital", "consultorio", "dias"], additionalProperties: false,
        properties: { hospital_id: ENTERO_POS, hospital: TEXTO(120), consultorio: TEXTO(20),
                      dias: { bsonType: "array", minItems: 1, uniqueItems: true, items: DIAS } } } },
      conexiones: { bsonType: "array", items: {
        bsonType: "object", required: ["medico_id", "tipo", "desde"], additionalProperties: false,
        properties: { medico_id: ENTERO_POS, tipo: { enum: ["colega", "refiere_a"] }, desde: FECHA } } },
      activo: { bsonType: "bool" },
      actualizado_en: FECHA
    }
  },
  // regla que $jsonSchema no puede expresar: nadie se conecta consigo mismo
  $expr: { $not: { $in: ["$_id", { $ifNull: ["$conexiones.medico_id", []] }] } }
});

// =====================================================================
// 4. referencias: un paciente referido de un médico a otro
// =====================================================================
crearOActualizar("referencias", {
  $jsonSchema: {
    bsonType: "object",
    title: "Referencia entre médicos",
    required: ["paciente_id", "expediente_id", "de_medico_id", "a_medico_id", "motivo",
               "urgencia", "estado", "creada_en", "version"],
    additionalProperties: false,
    properties: {
      _id: { bsonType: "objectId" },
      paciente_id: ENTERO_POS,
      expediente_id: { bsonType: "objectId" },
      de_medico_id: ENTERO_POS,
      a_medico_id: ENTERO_POS,
      especialidad_destino: { bsonType: "string" },
      motivo: TEXTO(1000),
      urgencia: { enum: ["baja", "media", "alta"] },
      estado: { enum: ["pendiente", "aceptada", "rechazada"] },
      motivo_rechazo: { bsonType: "string" },
      creada_en: FECHA,
      respondida_en: { bsonType: ["date", "null"] },
      cita_id: { bsonType: ["int", "long", "null"], description: "Cita agendada en PostgreSQL tras aceptar" },
      version: { bsonType: ["int", "long"], minimum: 1 }
    }
  },
  $and: [
    { $expr: { $ne: ["$de_medico_id", "$a_medico_id"] } },               // no auto-referencia
    { $or: [ { estado: { $ne: "rechazada" } }, { motivo_rechazo: { $exists: true } } ] } // rechazo con motivo
  ]
});

// =====================================================================
// 5. auditoria: bitácora inmutable (nadie tiene update/remove, ver 02)
// =====================================================================
crearOActualizar("auditoria", {
  $jsonSchema: {
    bsonType: "object",
    title: "Evento de auditoría",
    required: ["ts", "usuario", "rol", "accion", "coleccion"],
    additionalProperties: false,
    properties: {
      _id: { bsonType: "objectId" },
      ts: FECHA,
      usuario: TEXTO(60),
      rol: { enum: ["admin", "recepcion", "medico", "respaldo", "sistema"] },
      accion: { enum: ["leer", "crear", "modificar", "referir", "aceptar", "rechazar",
                       "conectar", "desconectar", "login", "respaldo"] },
      coleccion: { enum: ["expedientes", "consultas", "medicos_red", "referencias", "auditoria", "sistema"] },
      documento_id: { bsonType: ["objectId", "int", "long", "string", "null"] },
      paciente_id: { bsonType: ["int", "long", "null"] },
      detalle: { bsonType: "object" }
    }
  }
});

// =====================================================================
// Índices (cada uno responde a una consulta concreta de 04_consultas.js)
// =====================================================================
print("MediRed · creando índices");

// expedientes
medired.expedientes.createIndex({ paciente_id: 1 }, { unique: true, name: "ux_paciente" });           // 1 expediente por paciente
medired.expedientes.createIndex({ "acceso.medico_id": 1, nombre_paciente: 1 }, { name: "ix_acceso_medico" }); // "mis pacientes" (RN-07)

// consultas
medired.consultas.createIndex({ paciente_id: 1, fecha: -1 }, { name: "ix_historial" });              // historial del paciente
medired.consultas.createIndex({ "diagnosticos.cie10": 1, paciente_id: 1 }, { name: "ix_diagnostico" }); // pacientes por diagnóstico
medired.consultas.createIndex({ medico_id: 1, fecha: -1 }, { name: "ix_medico_fecha" });             // consultas de un médico
medired.consultas.createIndex(                                                                         // una nota vigente por cita
  { cita_id: 1 },
  { unique: true, name: "ux_cita_vigente",
    partialFilterExpression: { estado: { $in: ["pendiente_sincronizar", "sincronizada"] } } });
medired.consultas.createIndex(                                                                         // reintentos de sincronización
  { estado: 1, creada_en: 1 },
  { name: "ix_pendientes", partialFilterExpression: { estado: "pendiente_sincronizar" } });

// medicos_red  (especialidades y ubicaciones son arreglos: MongoDB no permite un
// índice compuesto sobre dos arreglos "paralelos", por eso van en índices separados)
medired.medicos_red.createIndex({ especialidades: 1 }, { name: "ix_especialidad" });
medired.medicos_red.createIndex({ "ubicaciones.hospital_id": 1 }, { name: "ix_hospital" });
medired.medicos_red.createIndex({ "conexiones.medico_id": 1 }, { name: "ix_conexiones" });              // quién me tiene en su red

// referencias
medired.referencias.createIndex({ a_medico_id: 1, estado: 1, creada_en: -1 }, { name: "ix_bandeja_entrada" });
medired.referencias.createIndex({ de_medico_id: 1, creada_en: -1 }, { name: "ix_enviadas" });
medired.referencias.createIndex(                                                                       // evita referencias duplicadas
  { paciente_id: 1, a_medico_id: 1 },                                                                  // pendientes (concurrencia)
  { unique: true, name: "ux_pendiente", partialFilterExpression: { estado: "pendiente" } });

// auditoria
medired.auditoria.createIndex({ paciente_id: 1, ts: -1 }, { name: "ix_paciente_ts" });
medired.auditoria.createIndex({ usuario: 1, ts: -1 }, { name: "ix_usuario_ts" });
medired.auditoria.createIndex({ ts: -1 }, { name: "ix_ts" });

// =====================================================================
// Vista de reporte (RF-12): el administrador ve conteos por diagnóstico
// sin leer notas ni datos del paciente.
// =====================================================================
if (medired.getCollectionNames().includes("reporte_diagnosticos")) medired.reporte_diagnosticos.drop();
medired.createView("reporte_diagnosticos", "consultas", [
  { $match: { estado: { $ne: "reemplazada" } } },
  { $unwind: "$diagnosticos" },
  { $group: { _id: { cie10: "$diagnosticos.cie10", especialidad: "$especialidad" },
              descripcion: { $first: "$diagnosticos.descripcion" },
              pacientes: { $addToSet: "$paciente_id" },
              consultas: { $sum: 1 } } },
  { $project: { _id: 0, cie10: "$_id.cie10", especialidad: "$_id.especialidad", descripcion: 1,
                pacientes: { $size: "$pacientes" }, consultas: 1 } },
  { $sort: { pacientes: -1, cie10: 1 } }
]);
print("  + reporte_diagnosticos: vista creada");

print("MediRed · colecciones listas: " + medired.getCollectionNames().filter(n => !n.startsWith("system.")).sort().join(", "));
