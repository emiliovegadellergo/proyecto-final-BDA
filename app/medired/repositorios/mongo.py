"""Repositorios de MongoDB (base medired).

Cada repositorio recibe la Database del rol y, opcionalmente, la sesión de
una transacción multi-documento (ConexionFactory.mongo_tx). El control de
concurrencia optimista se implementa filtrando por ``version`` en cada
update: si otro usuario escribió antes, el filtro no encuentra el documento
y se lanza ConflictoVersion.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument
from pymongo.client_session import ClientSession
from pymongo.database import Database

from ..errores import ConflictoVersion, ReglaNegocio

Doc = dict[str, Any]


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def oid(valor: str | ObjectId) -> ObjectId:
    return valor if isinstance(valor, ObjectId) else ObjectId(str(valor))


class _RepoMongo:
    coleccion: str = ""

    def __init__(self, db: Database, session: ClientSession | None = None):
        self.db = db
        self.s = session
        self.col = db[self.coleccion]


class ExpedienteRepoMongo(_RepoMongo):
    coleccion = "expedientes"

    def crear_vacio(self, paciente_id: int, nombre: str, datos_generales: Doc) -> None:
        """La recepción solo tiene insert: crea el expediente sin contenido clínico."""
        self.col.insert_one(
            {
                "paciente_id": paciente_id,
                "nombre_paciente": nombre,
                "datos_generales": datos_generales,
                "antecedentes": {"alergias": [], "cronicas": [], "quirurgicos": [], "familiares": []},
                "acceso": [],
                "version": 1,
                "creado_en": ahora(),
                "actualizado_en": ahora(),
            },
            session=self.s,
        )

    def asegurar(self, paciente_id: int, nombre: str, datos_generales: Doc) -> None:
        """Crea el expediente si no existe y refresca la copia del nombre (PG es la fuente)."""
        self.col.update_one(
            {"paciente_id": paciente_id},
            {
                "$set": {"nombre_paciente": nombre, "datos_generales.fecha_nacimiento":
                         datos_generales.get("fecha_nacimiento"),
                         "datos_generales.sexo": datos_generales.get("sexo")},
                "$setOnInsert": {
                    "antecedentes": {"alergias": [], "cronicas": [], "quirurgicos": [], "familiares": []},
                    "acceso": [],
                    "version": 1,
                    "creado_en": ahora(),
                    "actualizado_en": ahora(),
                },
            },
            upsert=True,
            session=self.s,
        )

    def obtener_con_acceso(self, paciente_id: int, medico_id: int) -> Doc | None:
        """RN-07: Mongo no tiene RLS, así que el filtro de acceso va en la consulta."""
        return self.col.find_one(
            {"paciente_id": paciente_id, "acceso.medico_id": medico_id}, session=self.s
        )

    def tiene_acceso(self, paciente_id: int, medico_id: int) -> bool:
        return self.col.count_documents(
            {"paciente_id": paciente_id, "acceso.medico_id": medico_id}, limit=1, session=self.s
        ) > 0

    def pacientes_con_acceso(self, medico_id: int) -> list[Doc]:
        return list(
            self.col.find(
                {"acceso.medico_id": medico_id},
                {"paciente_id": 1, "nombre_paciente": 1, "acceso.$": 1},
                session=self.s,
            ).sort("nombre_paciente", 1)
        )

    def otorgar_acceso(self, paciente_id: int, medico_id: int, motivo: str,
                       referencia_id: ObjectId | None = None) -> bool:
        """Agrega al médico a la lista de acceso si no estaba (idempotente).

        motivo: 'tratante' (lo atiende en una cita) o 'referencia' (RN-08).
        """
        r = self.col.update_one(
            {"paciente_id": paciente_id, "acceso.medico_id": {"$ne": medico_id}},
            {
                "$push": {"acceso": {"medico_id": medico_id, "motivo": motivo,
                                     "referencia_id": referencia_id, "desde": ahora()}},
                "$inc": {"version": 1},
                "$set": {"actualizado_en": ahora()},
            },
            session=self.s,
        )
        return r.modified_count == 1

    def tocar(self, expediente_id: ObjectId, version: int) -> int:
        """Incrementa la versión del expediente con control optimista."""
        doc = self.col.find_one_and_update(
            {"_id": expediente_id, "version": version},
            {"$inc": {"version": 1}, "$set": {"actualizado_en": ahora()}},
            return_document=ReturnDocument.AFTER,
            projection={"version": 1},
            session=self.s,
        )
        if doc is None:
            raise ConflictoVersion(
                "Otro médico modificó este expediente mientras lo tenías abierto. "
                "Recarga para ver la versión actual."
            )
        return doc["version"]

    def actualizar_antecedentes(self, expediente_id: ObjectId, version: int,
                                antecedentes: Doc, datos_generales: Doc | None = None) -> int:
        cambios: Doc = {"antecedentes": antecedentes, "actualizado_en": ahora()}
        if datos_generales:
            for k, v in datos_generales.items():
                cambios[f"datos_generales.{k}"] = v
        doc = self.col.find_one_and_update(
            {"_id": expediente_id, "version": version},
            {"$set": cambios, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER,
            projection={"version": 1},
            session=self.s,
        )
        if doc is None:
            raise ConflictoVersion(
                "Otro médico guardó cambios en este expediente antes que tú "
                f"(tenías la versión {version}). Recarga y vuelve a aplicar tus cambios."
            )
        return doc["version"]


class ConsultaRepoMongo(_RepoMongo):
    coleccion = "consultas"

    def insertar(self, doc: Doc) -> ObjectId:
        doc.setdefault("estado", "pendiente_sincronizar")
        doc.setdefault("version", 1)
        doc.setdefault("reemplaza_a", None)
        doc.setdefault("creada_en", ahora())
        return self.col.insert_one(doc, session=self.s).inserted_id

    def historial(self, paciente_id: int, incluir_reemplazadas: bool = False) -> list[Doc]:
        """Usa el índice {paciente_id: 1, fecha: -1}."""
        filtro: Doc = {"paciente_id": paciente_id}
        if not incluir_reemplazadas:
            filtro["estado"] = {"$ne": "reemplazada"}
        return list(self.col.find(filtro, session=self.s).sort("fecha", DESCENDING))

    def obtener(self, consulta_id: ObjectId) -> Doc | None:
        return self.col.find_one({"_id": oid(consulta_id)}, session=self.s)

    def de_cita(self, cita_id: int) -> Doc | None:
        return self.col.find_one(
            {"cita_id": cita_id, "estado": {"$ne": "reemplazada"}}, session=self.s
        )

    def pendientes(self, medico_id: int) -> list[Doc]:
        return list(
            self.col.find(
                {"medico_id": medico_id, "estado": "pendiente_sincronizar"},
                {"cita_id": 1, "paciente_id": 1, "fecha": 1, "creada_en": 1},
                session=self.s,
            )
        )

    def marcar_sincronizada(self, consulta_id: ObjectId) -> None:
        self.col.update_one(
            {"_id": consulta_id, "estado": "pendiente_sincronizar"},
            {"$set": {"estado": "sincronizada"}},
            session=self.s,
        )

    def marcar_reemplazada(self, consulta_id: ObjectId, version: int) -> None:
        """RN-11: la nota original no se borra; queda como 'reemplazada'."""
        r = self.col.update_one(
            {"_id": consulta_id, "version": version, "estado": {"$ne": "reemplazada"}},
            {"$set": {"estado": "reemplazada"}, "$inc": {"version": 1}},
            session=self.s,
        )
        if r.matched_count == 0:
            raise ConflictoVersion(
                "Esta nota ya fue corregida por alguien más (versión desactualizada). "
                "Recarga para ver la corrección vigente."
            )


class RedRepoMongo(_RepoMongo):
    coleccion = "medicos_red"

    def perfil(self, medico_id: int) -> Doc | None:
        return self.col.find_one({"_id": medico_id}, session=self.s)

    def todos(self) -> list[Doc]:
        return list(self.col.find({}, {"nombre": 1, "especialidades": 1}, session=self.s).sort("nombre", 1))

    def red(self, medico_id: int, niveles: int = 2, especialidad: str | None = None,
            hospital_id: int | None = None) -> list[Doc]:
        """Contactos hasta N niveles con $graphLookup (nivel 0 = contacto directo)."""
        pipeline: list[Doc] = [
            {"$match": {"_id": medico_id}},
            {"$graphLookup": {
                "from": "medicos_red",
                "startWith": "$conexiones.medico_id",
                "connectFromField": "conexiones.medico_id",
                "connectToField": "_id",
                "maxDepth": max(0, niveles - 1),
                "depthField": "nivel",
                "as": "red",
            }},
            {"$unwind": "$red"},
            {"$replaceRoot": {"newRoot": "$red"}},
            {"$match": {"_id": {"$ne": medico_id}}},
        ]
        if especialidad:
            pipeline.append({"$match": {"especialidades": especialidad}})
        if hospital_id is not None:
            pipeline.append({"$match": {"ubicaciones.hospital_id": hospital_id}})
        pipeline += [
            {"$project": {"nombre": 1, "especialidades": 1, "ubicaciones": 1,
                          "nivel": {"$add": ["$nivel", 1]}}},
            {"$sort": {"nivel": 1, "nombre": 1}},
        ]
        return list(self.col.aggregate(pipeline, session=self.s))

    def grafo(self, medico_id: int, niveles: int = 2) -> Doc | None:
        """El médico y su red hasta N niveles, con las conexiones de cada uno.

        Mismo $graphLookup que red(), pero conserva el arreglo conexiones de
        cada nodo para poder dibujar las aristas entre ellos.
        """
        campos = {"nombre": 1, "especialidades": 1, "ubicaciones.hospital": 1, "ubicaciones.hospital_id": 1,
                  "conexiones.medico_id": 1, "conexiones.tipo": 1}
        pipeline: list[Doc] = [
            {"$match": {"_id": medico_id}},
            {"$graphLookup": {
                "from": "medicos_red",
                "startWith": "$conexiones.medico_id",
                "connectFromField": "conexiones.medico_id",
                "connectToField": "_id",
                "maxDepth": max(0, niveles - 1),
                "depthField": "nivel",
                "as": "red",
            }},
            {"$project": {**campos,
                          "red": {"$map": {"input": "$red", "as": "m", "in": {
                              "_id": "$$m._id", "nombre": "$$m.nombre",
                              "especialidades": "$$m.especialidades",
                              "ubicaciones": {"$map": {"input": {"$ifNull": ["$$m.ubicaciones", []]},
                                                       "as": "u", "in": {"hospital": "$$u.hospital",
                                                                         "hospital_id": "$$u.hospital_id"}}},
                              "conexiones": {"$map": {"input": {"$ifNull": ["$$m.conexiones", []]},
                                                      "as": "c", "in": {"medico_id": "$$c.medico_id",
                                                                        "tipo": "$$c.tipo"}}},
                              "nivel": {"$add": ["$$m.nivel", 1]},
                          }}}}},
        ]
        docs = list(self.col.aggregate(pipeline, session=self.s))
        return docs[0] if docs else None

    def especialistas(self, especialidad: str, hospital_id: int | None = None) -> list[Doc]:
        """Usa el índice {especialidades: 1, ubicaciones.hospital_id: 1}."""
        filtro: Doc = {"especialidades": especialidad}
        if hospital_id is not None:
            filtro["ubicaciones.hospital_id"] = hospital_id
        return list(
            self.col.find(filtro, {"nombre": 1, "especialidades": 1, "ubicaciones": 1}, session=self.s)
            .sort("nombre", 1)
        )

    def especialidades(self) -> list[str]:
        return sorted(self.col.distinct("especialidades", session=self.s))

    def conectar(self, de_id: int, a_id: int, tipo: str) -> bool:
        if de_id == a_id:
            raise ReglaNegocio("Un médico no puede conectarse consigo mismo.")
        r = self.col.update_one(
            {"_id": de_id, "conexiones.medico_id": {"$ne": a_id}},
            {"$push": {"conexiones": {"medico_id": a_id, "tipo": tipo, "desde": ahora()}},
             "$set": {"actualizado_en": ahora()}},
            session=self.s,
        )
        return r.modified_count == 1

    def upsert_perfil(self, medico_id: int, nombre: str, especialidades: list[str],
                      ubicaciones: list[Doc], activo: bool = True) -> None:
        """La copia en Mongo se actualiza desde PostgreSQL (fuente oficial)."""
        self.col.update_one(
            {"_id": medico_id},
            {"$set": {"nombre": nombre, "especialidades": especialidades, "ubicaciones": ubicaciones,
                      "activo": activo, "actualizado_en": ahora()},
             "$setOnInsert": {"conexiones": []}},
            upsert=True,
            session=self.s,
        )


class ReferenciaRepoMongo(_RepoMongo):
    coleccion = "referencias"

    def crear(self, doc: Doc) -> ObjectId:
        doc.update({"estado": "pendiente", "creada_en": ahora(), "respondida_en": None, "version": 1})
        return self.col.insert_one(doc, session=self.s).inserted_id

    def obtener(self, referencia_id) -> Doc | None:
        return self.col.find_one({"_id": oid(referencia_id)}, session=self.s)

    def recibidas(self, medico_id: int, estado: str | None = None) -> list[Doc]:
        filtro: Doc = {"a_medico_id": medico_id}
        if estado:
            filtro["estado"] = estado
        return list(self.col.find(filtro, session=self.s).sort("creada_en", DESCENDING))

    def enviadas(self, medico_id: int) -> list[Doc]:
        return list(self.col.find({"de_medico_id": medico_id}, session=self.s)
                    .sort("creada_en", DESCENDING))

    def por_estado(self, estado: str, limite: int = 200) -> list[Doc]:
        return list(self.col.find({"estado": estado}, session=self.s)
                    .sort("creada_en", DESCENDING).limit(limite))

    def responder(self, referencia_id: ObjectId, a_medico_id: int, estado: str,
                  motivo_rechazo: str | None = None) -> Doc:
        """Solo cambia si sigue 'pendiente': dos clics simultáneos no la responden dos veces."""
        cambios: Doc = {"estado": estado, "respondida_en": ahora()}
        if motivo_rechazo:
            cambios["motivo_rechazo"] = motivo_rechazo
        doc = self.col.find_one_and_update(
            {"_id": referencia_id, "a_medico_id": a_medico_id, "estado": "pendiente"},
            {"$set": cambios, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER,
            session=self.s,
        )
        if doc is None:
            raise ConflictoVersion("La referencia ya fue respondida o no está dirigida a ti.")
        return doc


    def ligar_cita(self, referencia_id: ObjectId, cita_id: int) -> None:
        """Recepción anota la cita de PostgreSQL agendada para la referencia aceptada."""
        self.col.update_one({"_id": referencia_id, "estado": "aceptada"},
                            {"$set": {"cita_id": cita_id}, "$inc": {"version": 1}}, session=self.s)


class AuditoriaRepoMongo(_RepoMongo):
    """RN-10: solo insert desde la app; nadie tiene update ni remove."""

    coleccion = "auditoria"

    def registrar(self, usuario: str, rol: str, accion: str, coleccion: str,
                  documento_id: Any = None, paciente_id: int | None = None,
                  detalle: str | Doc | None = None) -> None:
        if isinstance(detalle, str):
            detalle = {"descripcion": detalle}
        evento: Doc = {
            "ts": ahora(),
            "usuario": usuario,
            "rol": rol,
            "accion": accion,
            "coleccion": coleccion,
            "documento_id": documento_id if isinstance(documento_id, (ObjectId, int, type(None)))
            else str(documento_id),
            "paciente_id": paciente_id,
        }
        if detalle:  # el $jsonSchema exige objeto; sin detalle se omite el campo
            evento["detalle"] = {k: v for k, v in detalle.items() if v is not None}
        self.col.insert_one(evento, session=self.s)

    def buscar(self, paciente_id: int | None = None, usuario: str | None = None,
               accion: str | None = None, limite: int = 200) -> list[Doc]:
        filtro: Doc = {}
        if paciente_id is not None:
            filtro["paciente_id"] = paciente_id
        if usuario:
            filtro["usuario"] = usuario
        if accion:
            filtro["accion"] = accion
        return list(self.col.find(filtro, session=self.s).sort("ts", DESCENDING).limit(limite))


class ReporteRepoMongo(_RepoMongo):
    coleccion = "reporte_diagnosticos"

    def pacientes_por_diagnostico(self, texto: str | None = None) -> list[Doc]:
        """Vista agregada sin datos personales (el admin no lee consultas)."""
        filtro: Doc = {}
        if texto:
            filtro = {"$or": [{"cie10": {"$regex": f"^{_regex_seguro(texto)}", "$options": "i"}},
                              {"descripcion": {"$regex": _regex_seguro(texto), "$options": "i"}}]}
        return list(self.col.find(filtro, {"_id": 0}, session=self.s).sort("pacientes", DESCENDING))


def _regex_seguro(texto: str) -> str:
    import re

    return re.escape(texto.strip())[:60]
