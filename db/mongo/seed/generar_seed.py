#!/usr/bin/env python3
"""
MediRed · genera db/mongo/init/03_seed.js a partir de los datos de PostgreSQL.

Fuente de ids (contrato con el hilo relacional):
  1. db/seed/seed_pg.json         -> exportado del seed real de PostgreSQL (preferido)
  2. db/mongo/seed/seed_pg_provisional.json -> mismo formato, solo mientras no exista el 1

Formato esperado del JSON:
  hospitales      [{id_hospital, nombre}]
  consultorios    [{id_consultorio, id_hospital, numero}]
  especialidades  [{id_especialidad, nombre}]
  medicos         [{id_medico, nombre, apellidos, especialidades:[id], horarios:[{id_consultorio, dia_semana}]}]
  pacientes       [{id_paciente, nombre, apellidos, fecha_nacimiento, sexo}]
  citas_atendidas [{id_cita, id_paciente, id_medico, id_especialidad, inicio}]

El contenido clínico (notas, diagnósticos, signos, red, referencias) se
genera de forma determinista (semilla fija), así que correrlo dos veces
produce exactamente el mismo 03_seed.js.

Salida: db/mongo/init/03_seed.js (cargador) + 03_seed.json.gz (documentos).

Uso:  python3 db/mongo/seed/generar_seed.py [ruta_json]
"""
import gzip
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
AQUI = Path(__file__).resolve().parent
SALIDA = AQUI.parent / "init" / "03_seed.js"
DATOS_GZ = AQUI.parent / "init" / "03_seed.json.gz"
DIAS = ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"]  # dia_semana 1..7 (ISO)

rng = random.Random(20261128)


# ---------------------------------------------------------------- utilidades
_oid_n = 0


def oid(prefijo: int) -> dict:
    """ObjectId determinista: 4 bytes de tiempo fijo + prefijo de colección + contador."""
    global _oid_n
    _oid_n += 1
    return {"$oid": f"6748f000{prefijo:04x}{_oid_n:012x}"}


def fecha(dt) -> dict:
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return {"$date": dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}


def a_dt(v) -> datetime:
    dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ------------------------------------------------- catálogo clínico por especialidad
CLINICA = {
    "Medicina General": {
        "dx": [("J06.9", "Infección aguda de vías respiratorias superiores"), ("I10", "Hipertensión esencial"),
               ("E11.9", "Diabetes mellitus tipo 2 sin complicaciones"), ("K29.7", "Gastritis no especificada"),
               ("R51", "Cefalea")],
        "rx": [("Paracetamol", "500 mg", "cada 8 h", "5 días"), ("Losartán", "50 mg", "cada 24 h", "30 días"),
               ("Metformina", "850 mg", "cada 12 h", "30 días"), ("Omeprazol", "20 mg", "cada 24 h", "14 días")],
        "extra": lambda: {"tabaquismo": rng.choice([True, False]), "imc": round(rng.uniform(19, 34), 1)},
    },
    "Cardiología": {
        "dx": [("I10", "Hipertensión esencial"), ("I48.9", "Fibrilación auricular no especificada"),
               ("I25.1", "Enfermedad aterosclerótica del corazón"), ("I50.9", "Insuficiencia cardiaca no especificada")],
        "rx": [("Enalapril", "10 mg", "cada 12 h", "30 días"), ("Atorvastatina", "20 mg", "cada 24 h", "90 días"),
               ("Ácido acetilsalicílico", "100 mg", "cada 24 h", "indefinido")],
        "extra": lambda: {"fraccion_eyeccion_pct": rng.randint(30, 68),
                          "ecg": rng.choice(["Ritmo sinusal", "Fibrilación auricular", "Bloqueo de rama derecha"]),
                          "clase_nyha": rng.choice(["I", "II", "III"])},
    },
    "Pediatría": {
        "dx": [("J06.9", "Infección aguda de vías respiratorias superiores"), ("A09", "Diarrea y gastroenteritis infecciosa"),
               ("H66.9", "Otitis media no especificada"), ("Z00.1", "Control de salud de rutina del niño")],
        "rx": [("Amoxicilina", "250 mg/5 ml", "cada 8 h", "7 días"), ("Paracetamol infantil", "160 mg/5 ml", "cada 6 h", "3 días"),
               ("Vida Suero Oral", "1 sobre", "a libre demanda", "2 días")],
        "extra": lambda: {"percentil_peso": rng.randint(5, 95), "percentil_talla": rng.randint(5, 95),
                          "esquema_vacunacion_completo": rng.choice([True, True, False])},
    },
    "Neurología": {
        "dx": [("G43.9", "Migraña no especificada"), ("G40.9", "Epilepsia no especificada"),
               ("G20", "Enfermedad de Parkinson"), ("G44.2", "Cefalea tensional")],
        "rx": [("Topiramato", "25 mg", "cada 12 h", "60 días"), ("Levetiracetam", "500 mg", "cada 12 h", "90 días"),
               ("Sumatriptán", "50 mg", "al inicio del dolor", "PRN")],
        "extra": lambda: {"glasgow": rng.randint(13, 15), "escala_dolor_eva": rng.randint(0, 9),
                          "reflejos": rng.choice(["normales", "hiperreflexia", "hiporreflexia"])},
    },
    "Ginecología y Obstetricia": {
        "dx": [("Z34.9", "Supervisión de embarazo normal"), ("N76.0", "Vaginitis aguda"),
               ("N94.6", "Dismenorrea"), ("E28.2", "Síndrome de ovario poliquístico")],
        "rx": [("Ácido fólico", "5 mg", "cada 24 h", "90 días"), ("Metronidazol", "500 mg", "cada 12 h", "7 días"),
               ("Ibuprofeno", "400 mg", "cada 8 h", "3 días")],
        "extra": lambda: {"semanas_gestacion": rng.choice([None, rng.randint(6, 38)]), "gestas": rng.randint(0, 4),
                          "fum": (datetime(2026, 1, 1) + timedelta(days=rng.randint(0, 300))).date().isoformat()},
    },
    "Dermatología": {
        "dx": [("L70.0", "Acné vulgar"), ("L20.9", "Dermatitis atópica"), ("L40.0", "Psoriasis vulgar"),
               ("B35.1", "Tiña de las uñas")],
        "rx": [("Adapaleno gel", "0.1 %", "cada noche", "60 días"), ("Hidrocortisona crema", "1 %", "cada 12 h", "10 días"),
               ("Terbinafina", "250 mg", "cada 24 h", "90 días")],
        "extra": lambda: {"fototipo_fitzpatrick": rng.choice(["II", "III", "IV", "V"]),
                          "superficie_afectada_pct": rng.randint(1, 30)},
    },
    "Traumatología y Ortopedia": {
        "dx": [("S93.4", "Esguince de tobillo"), ("M54.5", "Lumbalgia"), ("M17.9", "Gonartrosis no especificada"),
               ("S52.5", "Fractura de la epífisis inferior del radio")],
        "rx": [("Naproxeno", "500 mg", "cada 12 h", "7 días"), ("Diclofenaco gel", "1 %", "cada 8 h", "10 días"),
               ("Tramadol", "50 mg", "cada 8 h", "3 días")],
        "extra": lambda: {"region": rng.choice(["tobillo", "rodilla", "columna lumbar", "muñeca"]),
                          "rango_movimiento_pct": rng.randint(40, 100), "requiere_rx": rng.choice([True, False])},
    },
    "Endocrinología": {
        "dx": [("E11.9", "Diabetes mellitus tipo 2 sin complicaciones"), ("E03.9", "Hipotiroidismo no especificado"),
               ("E66.9", "Obesidad no especificada"), ("E78.5", "Hiperlipidemia no especificada")],
        "rx": [("Metformina", "850 mg", "cada 12 h", "90 días"), ("Levotiroxina", "50 mcg", "cada 24 h", "90 días"),
               ("Insulina glargina", "10 UI", "cada 24 h", "30 días")],
        "extra": lambda: {"hba1c_pct": round(rng.uniform(5.4, 10.5), 1), "tsh_mui_l": round(rng.uniform(0.4, 9.0), 2),
                          "glucosa_ayuno_mg_dl": rng.randint(80, 240)},
    },
    "Gastroenterología": {
        "dx": [("K21.9", "Enfermedad por reflujo gastroesofágico"), ("K58.9", "Síndrome de intestino irritable"),
               ("K76.0", "Hígado graso no alcohólico"), ("K25.9", "Úlcera gástrica no especificada")],
        "rx": [("Omeprazol", "40 mg", "cada 24 h", "30 días"), ("Trimebutina", "200 mg", "cada 8 h", "14 días"),
               ("Sucralfato", "1 g", "cada 6 h", "14 días")],
        "extra": lambda: {"bristol": rng.randint(1, 7), "endoscopia_previa": rng.choice([True, False]),
                          "h_pylori": rng.choice(["positivo", "negativo", "no realizado"])},
    },
    "Neumología": {
        "dx": [("J45.9", "Asma no especificada"), ("J44.9", "Enfermedad pulmonar obstructiva crónica"),
               ("G47.3", "Apnea del sueño"), ("J30.4", "Rinitis alérgica")],
        "rx": [("Salbutamol inhalado", "100 mcg", "2 disparos cada 6 h", "PRN"),
               ("Budesonida/formoterol", "160/4.5 mcg", "cada 12 h", "90 días"), ("Montelukast", "10 mg", "cada 24 h", "30 días")],
        "extra": lambda: {"fev1_pct": rng.randint(45, 100), "spo2_reposo": rng.randint(88, 99),
                          "indice_tabaquico": rng.choice([0, 0, 5, 12, 25])},
    },
    "Oftalmología": {
        "dx": [("H52.1", "Miopía"), ("H40.1", "Glaucoma primario de ángulo abierto"), ("H25.9", "Catarata senil"),
               ("E11.3", "Diabetes mellitus tipo 2 con complicaciones oftálmicas")],
        "rx": [("Timolol gotas", "0.5 %", "cada 12 h", "90 días"), ("Lágrimas artificiales", "1 gota", "cada 6 h", "30 días"),
               ("Tobramicina gotas", "0.3 %", "cada 6 h", "7 días")],
        "extra": lambda: {"agudeza_od": rng.choice(["20/20", "20/30", "20/40", "20/80"]),
                          "agudeza_oi": rng.choice(["20/20", "20/25", "20/50", "20/100"]),
                          "pio_mmhg": rng.randint(10, 28)},
    },
    "Psiquiatría": {
        "dx": [("F32.9", "Episodio depresivo no especificado"), ("F41.1", "Trastorno de ansiedad generalizada"),
               ("F51.0", "Insomnio no orgánico"), ("F90.0", "Trastorno por déficit de atención")],
        "rx": [("Sertralina", "50 mg", "cada 24 h", "90 días"), ("Escitalopram", "10 mg", "cada 24 h", "90 días"),
               ("Clonazepam", "0.5 mg", "cada 24 h", "14 días")],
        "extra": lambda: {"phq9": rng.randint(3, 24), "gad7": rng.randint(2, 20),
                          "riesgo_suicida": rng.choice(["bajo", "bajo", "bajo", "moderado"])},
    },
}
GENERICO = CLINICA["Medicina General"]

SUBJETIVO = ["Refiere dolor de {d} días de evolución.", "Acude a control; refiere buena adherencia al tratamiento.",
             "Refiere malestar general y fatiga desde hace {d} días.", "Acude por seguimiento de padecimiento crónico."]
OBJETIVO = ["Consciente, orientado, bien hidratado.", "Exploración sin alteraciones relevantes.",
            "Hallazgos compatibles con el motivo de consulta.", "Signos vitales dentro de parámetros para su edad."]
PLAN = ["Tratamiento farmacológico, medidas generales y cita de control en 4 semanas.",
        "Se solicitan estudios y revaloración con resultados.",
        "Continuar tratamiento actual; acudir a urgencias si hay datos de alarma.",
        "Se ajusta dosis y se explica plan al paciente."]
ESTUDIOS = [("laboratorio", "Biometría hemática"), ("laboratorio", "Química sanguínea"),
            ("imagen", "Radiografía de tórax"), ("gabinete", "Electrocardiograma"), ("laboratorio", "Perfil tiroideo")]
ALERGIAS = ["Penicilina", "Sulfas", "AINEs", "Látex", "Mariscos", "Polen"]
QUIRURGICOS = ["Apendicectomía", "Colecistectomía", "Cesárea", "Amigdalectomía", "Hernioplastia inguinal"]
FAMILIARES = [("Padre", "Diabetes mellitus tipo 2"), ("Madre", "Hipertensión arterial"),
              ("Abuelo materno", "Infarto agudo de miocardio"), ("Hermana", "Asma"), ("Madre", "Cáncer de mama")]
SANGRE = ["O+", "O+", "O+", "A+", "A+", "B+", "AB+", "O-", "A-"]


# ------------------------------------------------- datos provisionales (si no hay JSON)
def provisional() -> dict:
    """Catálogo con los rangos acordados: hospital 1..3, especialidad 1..8,
    medico 1..15, paciente 1..100, cita 1..500."""
    r = random.Random(7)
    esp = ["Medicina General", "Cardiología", "Pediatría", "Neurología", "Ginecología y Obstetricia",
           "Dermatología", "Traumatología y Ortopedia", "Endocrinología"]
    hosp = ["Hospital Centro", "Hospital del Valle", "Clínica Norte"]
    consultorios = []
    for h in range(1, 4):
        for k in range(1, 6):
            consultorios.append({"id_consultorio": len(consultorios) + 1, "id_hospital": h, "numero": f"{h}{k:02d}"})
    nombres = [("Ana", "López Ruiz"), ("Carlos", "Méndez Soto"), ("Lucía", "Hernández Paz"), ("Jorge", "Ramírez Vela"),
               ("María", "Torres Ochoa"), ("Raúl", "Gutiérrez Lima"), ("Sofía", "Navarro Gil"), ("Andrés", "Castro Rey"),
               ("Elena", "Vargas Cruz"), ("Pablo", "Morales Díaz"), ("Daniela", "Rojas León"), ("Miguel", "Flores Peña"),
               ("Valeria", "Reyes Mora"), ("Tomás", "Ortiz Luna"), ("Paula", "Silva Campos")]
    medicos = []
    for i, (n, a) in enumerate(nombres, start=1):
        e = [((i - 1) % 8) + 1] + ([1] if i in (10, 13) else [])
        cs = r.sample(consultorios, 2 if i % 3 else 1)
        medicos.append({"id_medico": i, "nombre": n, "apellidos": a, "especialidades": e,
                        "horarios": [{"id_consultorio": c["id_consultorio"], "dia_semana": d}
                                     for c in cs for d in r.sample(range(1, 6), 2)]})
    pn = ["Juan", "Rosa", "Pedro", "Laura", "Diego", "Carmen", "Luis", "Isabel", "Hugo", "Teresa", "Iván", "Gabriela"]
    pa = ["García", "Martínez", "Pérez", "Sánchez", "Romero", "Jiménez", "Ruiz", "Aguilar", "Medina", "Castillo"]
    pacientes = []
    for i in range(1, 101):
        sexo = r.choice(["F", "M"])
        nac = datetime(1940, 1, 1) + timedelta(days=r.randint(0, 365 * 84))
        pacientes.append({"id_paciente": i, "nombre": r.choice(pn), "apellidos": f"{r.choice(pa)} {r.choice(pa)}",
                          "fecha_nacimiento": nac.date().isoformat(), "sexo": sexo})
    citas = []
    base = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    for i in range(1, 501):
        if r.random() < 0.6:  # ~60 % atendidas
            m = r.choice(medicos)
            ini = base + timedelta(days=r.randint(0, 170), hours=r.randint(0, 8))
            citas.append({"id_cita": i, "id_paciente": r.randint(1, 100), "id_medico": m["id_medico"],
                          "id_especialidad": m["especialidades"][0], "inicio": ini.isoformat()})
    return {"_provisional": True,
            "hospitales": [{"id_hospital": i + 1, "nombre": h} for i, h in enumerate(hosp)],
            "consultorios": consultorios,
            "especialidades": [{"id_especialidad": i + 1, "nombre": e} for i, e in enumerate(esp)],
            "medicos": medicos, "pacientes": pacientes, "citas_atendidas": citas}


# ------------------------------------------------- construcción de documentos
def construir(pg: dict) -> dict:
    esp = {e["id_especialidad"]: e["nombre"] for e in pg["especialidades"]}
    hosp = {h["id_hospital"]: h["nombre"] for h in pg["hospitales"]}
    cons = {c["id_consultorio"]: c for c in pg["consultorios"]}
    T0 = datetime(2026, 5, 1, tzinfo=timezone.utc)

    # ---- medicos_red ---------------------------------------------------
    red = {}
    for m in pg["medicos"]:
        ubic = {}
        for h in m.get("horarios", []):
            c = cons[h["id_consultorio"]]
            u = ubic.setdefault(c["id_consultorio"], {"hospital_id": c["id_hospital"], "hospital": hosp[c["id_hospital"]],
                                                      "consultorio": str(c["numero"]), "dias": []})
            d = DIAS[int(h["dia_semana"]) - 1]
            if d not in u["dias"]:
                u["dias"].append(d)
        for u in ubic.values():
            u["dias"].sort(key=DIAS.index)
        red[m["id_medico"]] = {"_id": m["id_medico"], "nombre": f"{m['nombre']} {m['apellidos']}",
                               "especialidades": list(dict.fromkeys(esp[e] for e in m["especialidades"])),
                               "ubicaciones": list(ubic.values()), "conexiones": [], "activo": True,
                               "actualizado_en": fecha(T0)}
    ids = sorted(red)
    usuario = {m["id_medico"]: m.get("username") or f"medico{m['id_medico']}" for m in pg["medicos"]}

    def conectar(a, b, tipo, dias_atras):
        if a == b or any(c["medico_id"] == b for c in red[a]["conexiones"]):
            return
        red[a]["conexiones"].append({"medico_id": b, "tipo": tipo, "desde": fecha(T0 - timedelta(days=dias_atras))})

    def colegas(a, b):                                                     # colega es simétrico
        d = rng.randint(30, 700)
        conectar(a, b, "colega", d)
        conectar(b, a, "colega", d)

    # Red realista con varios niveles para $graphLookup:
    #   colegas   = misma especialidad, o un colega del mismo hospital
    #   refiere_a = médico general/pediatra -> especialistas, y entre
    #               especialidades afines (cardiología -> endocrinología...)
    por_esp = {}
    for i in ids:
        for e in red[i]["especialidades"]:
            por_esp.setdefault(e, []).append(i)
    hospitales = {i: {u["hospital_id"] for u in red[i]["ubicaciones"]} for i in ids}
    for e, ms in por_esp.items():
        for x in ms:
            for y in ms:
                if x < y:
                    colegas(x, y)
    for a in ids:
        vecinos = [b for b in ids if b != a and hospitales[a] & hospitales[b]
                   and not set(red[a]["especialidades"]) & set(red[b]["especialidades"])]
        for b in rng.sample(vecinos, min(1, len(vecinos))):
            colegas(a, b)
    AFINES = {
        "Medicina General": ["Cardiología", "Endocrinología", "Gastroenterología", "Traumatología y Ortopedia",
                             "Ginecología y Obstetricia", "Dermatología", "Psiquiatría"],
        "Pediatría": ["Neumología", "Dermatología", "Oftalmología"],
        "Cardiología": ["Endocrinología", "Neumología"],
        "Endocrinología": ["Oftalmología", "Cardiología"],
        "Neurología": ["Psiquiatría", "Oftalmología"],
        "Dermatología": ["Endocrinología"],
        "Ginecología y Obstetricia": ["Endocrinología", "Pediatría"],
        "Traumatología y Ortopedia": ["Neurología"],
        "Gastroenterología": ["Endocrinología"],
        "Neumología": ["Cardiología"],
        "Oftalmología": ["Neurología"],
        "Psiquiatría": ["Neurología"],
    }
    for a in ids:
        for e in red[a]["especialidades"][:1]:
            destinos = AFINES.get(e, [])
            if e == "Medicina General":                                    # cada general refiere a 4 especialidades
                destinos = rng.sample(destinos, 4)
            for d in destinos:
                if por_esp.get(d):
                    conectar(a, rng.choice(por_esp[d]), "refiere_a", rng.randint(30, 700))
    if 12 in red and 7 in red:                                             # ejemplo del documento de diseño
        conectar(12, 7, "refiere_a", 300)

    # ---- expedientes ----------------------------------------------------
    citas = sorted(pg["citas_atendidas"], key=lambda c: (a_dt(c["inicio"]), c["id_cita"]))
    tratantes = {}
    for c in citas:
        tratantes.setdefault(c["id_paciente"], {}).setdefault(c["id_medico"], a_dt(c["inicio"]))
    expedientes = {}
    for p in pg["pacientes"]:
        pid = p["id_paciente"]
        nac = a_dt(p["fecha_nacimiento"])
        edad = (T0 - nac).days // 365
        alergias = [{"sustancia": s, "reaccion": rng.choice(["Urticaria", "Rash", "Edema", "Broncoespasmo"]),
                     "severidad": rng.choice(["leve", "moderada", "grave"])}
                    for s in rng.sample(ALERGIAS, rng.choice([0, 0, 1, 1, 2]))]
        cronicas = []
        if edad > 40 and rng.random() < 0.5:
            cronicas.append({"cie10": "I10", "descripcion": "Hipertensión esencial", "desde": fecha(T0 - timedelta(days=rng.randint(400, 4000)))})
        if edad > 35 and rng.random() < 0.3:
            cronicas.append({"cie10": "E11.9", "descripcion": "Diabetes mellitus tipo 2 sin complicaciones", "desde": fecha(T0 - timedelta(days=rng.randint(400, 4000)))})
        quir = [{"procedimiento": q, "fecha": fecha(T0 - timedelta(days=rng.randint(200, 9000)))}
                for q in rng.sample(QUIRURGICOS, rng.choice([0, 0, 0, 1]))]
        fam = [{"parentesco": a, "padecimiento": b} for a, b in rng.sample(FAMILIARES, rng.choice([0, 1, 2]))]
        acceso = [{"medico_id": m, "motivo": "tratante", "referencia_id": None, "desde": fecha(d)}
                  for m, d in sorted(tratantes.get(pid, {}).items(), key=lambda x: x[1])]
        expedientes[pid] = {"_id": oid(1), "paciente_id": pid, "nombre_paciente": f"{p['nombre']} {p['apellidos']}",
                            "datos_generales": {"fecha_nacimiento": fecha(nac), "sexo": p["sexo"] if p["sexo"] in ("F", "M", "X") else "X",
                                                "tipo_sangre": rng.choice(SANGRE)},
                            "antecedentes": {"alergias": alergias, "cronicas": cronicas, "quirurgicos": quir, "familiares": fam},
                            "acceso": acceso, "creado_en": fecha(T0 - timedelta(days=30)), "actualizado_en": fecha(T0),
                            "version": 1}

    # ---- consultas -------------------------------------------------------
    consultas = []
    for c in citas:
        nombre_esp = esp.get(c["id_especialidad"], "Medicina General")
        cl = CLINICA.get(nombre_esp, GENERICO)
        ini = a_dt(c["inicio"])
        dx = rng.sample(cl["dx"], rng.choice([1, 1, 2]))
        exp = expedientes[c["id_paciente"]]
        edad = (ini - a_dt(exp["datos_generales"]["fecha_nacimiento"]["$date"])).days // 365
        nino = edad < 14
        doc = {
            "_id": oid(2), "expediente_id": exp["_id"], "paciente_id": c["id_paciente"], "medico_id": c["id_medico"],
            "cita_id": c["id_cita"], "especialidad": nombre_esp, "fecha": fecha(ini),
            "signos_vitales": {
                "ta_sistolica": rng.randint(95, 150), "ta_diastolica": rng.randint(60, 95), "fc": rng.randint(60, 110),
                "fr": rng.randint(12, 24), "temp_c": round(rng.uniform(36.0, 38.4), 1), "spo2": rng.randint(92, 99),
                "peso_kg": round(rng.uniform(10, 40) if nino else rng.uniform(48, 105), 1),
                "talla_cm": rng.randint(80, 150) if nino else rng.randint(150, 190)},
            "nota": {"subjetivo": rng.choice(SUBJETIVO).format(d=rng.randint(1, 15)), "objetivo": rng.choice(OBJETIVO),
                     "analisis": "Cuadro compatible con " + ", ".join(d[1].lower() for d in dx) + ".",
                     "plan": rng.choice(PLAN)},
            "diagnosticos": [{"cie10": a, "descripcion": b} for a, b in dx],
            "receta": [{"medicamento": m, "dosis": d, "frecuencia": f, "duracion": du}
                       for m, d, f, du in rng.sample(cl["rx"], rng.choice([1, 1, 2]))],
            "estudios": [{"tipo": t, "nombre": n} for t, n in rng.sample(ESTUDIOS, rng.choice([0, 0, 1, 2]))],
            "campos_especialidad": {k: v for k, v in cl["extra"]().items() if v is not None},
            "estado": "sincronizada", "version": 1, "reemplaza_a": None,
            "creada_en": fecha(ini + timedelta(minutes=30))}
        consultas.append(doc)

    # RN-11: algunas notas corregidas -> la original queda "reemplazada"
    for orig in rng.sample(consultas, min(20, len(consultas))):
        nueva = json.loads(json.dumps(orig))
        nueva["_id"] = oid(2)
        nueva["nota"]["plan"] += " (Corrección: se ajusta la dosis indicada.)"
        nueva["reemplaza_a"] = orig["_id"]
        nueva["creada_en"] = fecha(a_dt(orig["creada_en"]["$date"]) + timedelta(hours=2))
        orig["estado"] = "reemplazada"
        orig["version"] = 2
        consultas.append(nueva)

    # ---- referencias -----------------------------------------------------
    referencias = []
    vistos = set()
    for c in rng.sample(citas, min(160, len(citas))):
        de = c["id_medico"]
        candidatos = [x["medico_id"] for x in red[de]["conexiones"]]
        if not candidatos:
            continue
        a = rng.choice(candidatos)
        if (c["id_paciente"], a) in vistos:
            continue
        vistos.add((c["id_paciente"], a))
        exp = expedientes[c["id_paciente"]]
        creada = a_dt(c["inicio"]) + timedelta(hours=1)
        estado = rng.choice(["pendiente", "aceptada", "aceptada", "rechazada"])
        ref = {"_id": oid(3), "paciente_id": c["id_paciente"], "expediente_id": exp["_id"], "de_medico_id": de,
               "a_medico_id": a, "especialidad_destino": red[a]["especialidades"][0],
               "motivo": f"Valoración por {red[a]['especialidades'][0].lower()}: evolución no favorable.",
               "urgencia": rng.choice(["baja", "media", "media", "alta"]), "estado": estado,
               "creada_en": fecha(creada), "respondida_en": None, "cita_id": None, "version": 1}
        if estado != "pendiente":
            ref["respondida_en"] = fecha(creada + timedelta(hours=rng.randint(2, 72)))
            ref["version"] = 2
        if estado == "rechazada":
            ref["motivo_rechazo"] = rng.choice(["Fuera de mi área de atención", "Agenda saturada; sugiero otro colega"])
        if estado == "aceptada" and not any(x["medico_id"] == a for x in exp["acceso"]):
            exp["acceso"].append({"medico_id": a, "motivo": "referencia", "referencia_id": ref["_id"],
                                  "desde": ref["respondida_en"]})
        referencias.append(ref)

    # ---- auditoria (eventos de ejemplo coherentes con lo anterior) -------
    auditoria = []
    for c in sorted(consultas, key=lambda x: x["creada_en"]["$date"])[-300:]:   # las más recientes
        auditoria.append({"_id": oid(4), "ts": c["creada_en"], "usuario": usuario[c["medico_id"]], "rol": "medico",
                          "accion": "crear", "coleccion": "consultas", "documento_id": c["_id"],
                          "paciente_id": c["paciente_id"], "detalle": {"cita_id": c["cita_id"], "origen": "seed"}})
    for r in referencias:
        auditoria.append({"_id": oid(4), "ts": r["creada_en"], "usuario": usuario[r["de_medico_id"]], "rol": "medico",
                          "accion": "referir", "coleccion": "referencias", "documento_id": r["_id"],
                          "paciente_id": r["paciente_id"], "detalle": {"a_medico_id": r["a_medico_id"], "origen": "seed"}})
        if r["estado"] != "pendiente":
            auditoria.append({"_id": oid(4), "ts": r["respondida_en"], "usuario": usuario[r["a_medico_id"]],
                              "rol": "medico", "accion": "aceptar" if r["estado"] == "aceptada" else "rechazar",
                              "coleccion": "referencias", "documento_id": r["_id"], "paciente_id": r["paciente_id"],
                              "detalle": {"origen": "seed"}})

    return {"medicos_red": [red[i] for i in ids], "expedientes": [expedientes[p["id_paciente"]] for p in pg["pacientes"]],
            "consultas": consultas, "referencias": referencias, "auditoria": auditoria}


PLANTILLA = """// =====================================================================
// MediRed · MongoDB 7 · 03_seed.js   (ARCHIVO GENERADO, no editar a mano)
// Generado por db/mongo/seed/generar_seed.py desde: {fuente}
// Ids compartidos con PostgreSQL: paciente_id, medico_id, cita_id, hospital_id.
// Conteos: {conteos}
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
const DATOS = EJSON.parse(texto, {{ relaxed: false }});  // enteros -> int32, $date -> Date, $oid -> ObjectId

for (const coleccion of ["auditoria", "referencias", "consultas", "expedientes", "medicos_red"]) {{
  medired.getCollection(coleccion).deleteMany({{}});
}}
for (const coleccion of ["medicos_red", "expedientes", "consultas", "referencias", "auditoria"]) {{
  const docs = DATOS[coleccion];
  for (let i = 0; i < docs.length; i += 5000) {{
    medired.getCollection(coleccion).insertMany(docs.slice(i, i + 5000), {{ ordered: true }});
  }}
  print(`  + ${{coleccion}}: ${{medired.getCollection(coleccion).countDocuments()}} documentos`);
}}
print("MediRed · seed cargado{aviso}");
"""


def main():
    ruta = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "db" / "seed" / "seed_pg.json"
    if ruta.exists():
        pg = json.loads(ruta.read_text(encoding="utf-8"))
        fuente = str(ruta.relative_to(RAIZ)) if ruta.is_relative_to(RAIZ) else str(ruta)
    else:
        prov = AQUI / "seed_pg_provisional.json"
        if not prov.exists():
            prov.write_text(json.dumps(provisional(), ensure_ascii=False, indent=1), encoding="utf-8")
        pg = json.loads(prov.read_text(encoding="utf-8"))
        fuente = str(prov.relative_to(RAIZ)) + " (PROVISIONAL)"
    datos = construir(pg)
    conteos = ", ".join(f"{k}={len(v)}" for k, v in datos.items())
    aviso = " (datos PROVISIONALES: regenerar cuando exista db/seed/seed_pg.json)" if "PROVISIONAL" in fuente else ""
    SALIDA.write_text(PLANTILLA.format(fuente=fuente, conteos=conteos, aviso=aviso), encoding="utf-8")
    # gzip sin nombre ni fecha en el encabezado: misma entrada -> mismo archivo
    crudo = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(DATOS_GZ, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=9) as gz:
        gz.write(crudo)
    print(f"{SALIDA.relative_to(RAIZ)} + {DATOS_GZ.name} ({DATOS_GZ.stat().st_size // 1024} KB) <- {fuente}: {conteos}")


if __name__ == "__main__":
    main()
