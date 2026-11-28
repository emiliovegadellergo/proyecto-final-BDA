"""Atender consulta y expediente clínico (CU-06, CU-08, RN-06, RN-07, RN-10, RN-11).

Atender una consulta escribe en las dos bases y no existe una transacción
distribuida entre PostgreSQL y MongoDB. La estrategia (consistencia
eventual) es:

1. MongoDB, en UNA transacción: valida la versión del expediente (control
   optimista), inserta la consulta con estado ``pendiente_sincronizar`` y
   escribe la bitácora. Si algo falla, no queda nada a medias.
2. PostgreSQL, en otra transacción: marca la cita como ``atendida``.
3. Si el paso 2 tuvo éxito, la consulta pasa a ``sincronizada``. Si falló,
   queda pendiente y ``sincronizar_pendientes()`` la reintenta (se llama
   cada vez que el médico abre su agenda, y con un botón).

El orden importa: primero lo clínico (lo valioso), después el estado de la
cita, que es idempotente y fácil de reintentar.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timezone

from bson import ObjectId

from ..errores import MediRedError, PermisoDenegado, ReglaNegocio, SimulacionFalla
from ..modelos import ESTADOS_ACTIVOS, NotaConsulta
from ..repositorios import (CitaRepoPG, ConsultaRepoMongo, ExpedienteRepoMongo, PacienteRepoPG)
from ..repositorios.mongo import oid
from .base import Servicio, a_bson_fecha

log = logging.getLogger(__name__)


@dataclass
class ResultadoConsulta:
    consulta_id: ObjectId
    sincronizada: bool
    aviso: str | None = None


class ConsultaService(Servicio):
    roles_permitidos = ("medico",)

    # ---------------------------------------------------------------- lectura
    def abrir_cita(self, id_cita: int) -> dict:
        """Carga cita, expediente e historial; concede acceso por cita (RN-07)."""
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            cita = CitaRepoPG(conn).obtener(id_cita)
            if not cita or cita["id_medico"] != self.sesion.id_medico:
                raise PermisoDenegado("Esta cita no es tuya (RN-06).")
            paciente = PacienteRepoPG(conn).obtener(cita["id_paciente"])

        pid = cita["id_paciente"]

        def preparar(s, db):
            exp = ExpedienteRepoMongo(db, s)
            exp.asegurar(pid, f"{paciente['nombre']} {paciente['apellidos']}",
                         {"fecha_nacimiento": a_bson_fecha(paciente["fecha_nacimiento"]),
                          "sexo": paciente["sexo"]})
            if exp.otorgar_acceso(pid, self.sesion.id_medico, "tratante"):
                self._auditar(db, s, "modificar", "expedientes", paciente_id=pid,
                              detalle=f"acceso concedido por cita {id_cita}")
            self._auditar(db, s, "leer", "expedientes", paciente_id=pid,
                          detalle=f"apertura desde cita {id_cita}")

        self.f.mongo_tx(self.sesion, preparar)
        db = self.f.mongo(self.sesion)
        return {
            "cita": cita,
            "paciente": paciente,
            "expediente": ExpedienteRepoMongo(db).obtener_con_acceso(pid, self.sesion.id_medico),
            "historial": ConsultaRepoMongo(db).historial(pid),
            "consulta_actual": ConsultaRepoMongo(db).de_cita(id_cita),
        }

    def expediente(self, paciente_id: int) -> dict:
        """CU-08: solo si el médico lo atendió o se lo refirieron (RN-07)."""
        db = self.f.mongo(self.sesion)
        exp = ExpedienteRepoMongo(db).obtener_con_acceso(paciente_id, self.sesion.id_medico)
        if exp is None:
            self.f.mongo_tx(self.sesion, lambda s, d: self._auditar(
                d, s, "leer", "expedientes", paciente_id=paciente_id,
                detalle="DENEGADO: sin acceso (RN-07)"))
            raise PermisoDenegado(
                "No tienes acceso a este expediente: no has atendido al paciente ni te fue referido (RN-07)."
            )
        self.f.mongo_tx(self.sesion, lambda s, d: self._auditar(
            d, s, "leer", "expedientes", exp["_id"], paciente_id, "consulta de expediente"))
        return {"expediente": exp, "historial": ConsultaRepoMongo(db).historial(paciente_id)}

    def mis_pacientes(self) -> list[dict]:
        return ExpedienteRepoMongo(self.f.mongo(self.sesion)).pacientes_con_acceso(self.sesion.id_medico)

    def historial_completo(self, paciente_id: int) -> list[dict]:
        db = self.f.mongo(self.sesion)
        if not ExpedienteRepoMongo(db).tiene_acceso(paciente_id, self.sesion.id_medico):
            raise PermisoDenegado("Sin acceso al expediente (RN-07).")
        return ConsultaRepoMongo(db).historial(paciente_id, incluir_reemplazadas=True)

    # --------------------------------------------------------------- escritura
    def registrar(self, id_cita: int, nota: NotaConsulta, version_expediente: int,
                  simular_falla_mongo: bool = False,
                  simular_falla_pg: bool = False) -> ResultadoConsulta:
        nota.validar()
        demo = self.f.settings.modo_demo
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            cita = CitaRepoPG(conn).obtener(id_cita)
        if not cita or cita["id_medico"] != self.sesion.id_medico:
            raise PermisoDenegado("Solo el médico asignado registra la nota de la cita (RN-06).")
        if cita["estado"] not in ESTADOS_ACTIVOS:
            raise ReglaNegocio(f"La cita está '{cita['estado']}'; no se puede atender.")

        pid = cita["id_paciente"]
        doc = {
            "paciente_id": pid,
            "medico_id": self.sesion.id_medico,
            "cita_id": id_cita,
            "especialidad": cita["especialidad"],
            "fecha": cita["inicio"].astimezone(timezone.utc),
            **nota.a_documento(),
        }

        # Paso 1: MongoDB (expediente + consulta + bitácora, atómico).
        def escribir(s, db):
            exp_repo = ExpedienteRepoMongo(db, s)
            exp = exp_repo.obtener_con_acceso(pid, self.sesion.id_medico)
            if exp is None:
                raise PermisoDenegado("Sin acceso al expediente (RN-07).")
            if ConsultaRepoMongo(db, s).de_cita(id_cita):
                raise ReglaNegocio("Esta cita ya tiene una nota registrada.")
            exp_repo.tocar(exp["_id"], version_expediente)
            cid = ConsultaRepoMongo(db, s).insertar({**doc, "expediente_id": exp["_id"]})
            self._auditar(db, s, "crear", "consultas", cid, pid, f"nota de la cita {id_cita}")
            if simular_falla_mongo and demo:
                raise SimulacionFalla(
                    "Se provocó un error después de insertar la consulta y la bitácora. "
                    "MongoDB revirtió la transacción: no quedó ni la nota ni el registro de auditoría."
                )
            return cid

        consulta_id = self.f.mongo_tx(self.sesion, escribir)

        # Paso 2: PostgreSQL (estado de la cita).
        try:
            with self.f.pg(self.sesion) as conn:
                CitaRepoPG(conn).marcar_atendida(id_cita, self.sesion.id_medico)
                if simular_falla_pg and demo:
                    raise SimulacionFalla("Falla simulada en PostgreSQL antes del COMMIT.")
        except MediRedError as e:
            log.warning("Consulta %s pendiente de sincronizar: %s", consulta_id, e.mensaje)
            return ResultadoConsulta(
                consulta_id, False,
                "La nota quedó guardada en MongoDB, pero PostgreSQL no confirmó la cita como "
                f"atendida ({e.mensaje}). Quedó como 'pendiente_sincronizar' y se reintentará.",
            )

        # Paso 3: marcar sincronizada.
        ConsultaRepoMongo(self.f.mongo(self.sesion)).marcar_sincronizada(consulta_id)
        return ResultadoConsulta(consulta_id, True)

    def corregir(self, consulta_id: str | ObjectId, version: int, nota: NotaConsulta) -> ObjectId:
        """RN-11: la nota no se edita ni se borra; se agrega una nueva versión."""
        nota.validar()
        cid = oid(consulta_id)

        def escribir(s, db):
            repo = ConsultaRepoMongo(db, s)
            original = repo.obtener(cid)
            if original is None or original["medico_id"] != self.sesion.id_medico:
                raise PermisoDenegado("Solo el autor de la nota puede corregirla (RN-06).")
            repo.marcar_reemplazada(cid, version)
            nueva = {k: original[k] for k in ("expediente_id", "paciente_id", "medico_id", "cita_id",
                                              "especialidad", "fecha")}
            nueva.update(nota.a_documento())
            nueva["reemplaza_a"] = cid
            nueva["estado"] = ("pendiente_sincronizar" if original["estado"] == "pendiente_sincronizar"
                               else "sincronizada")
            nuevo_id = repo.insertar(nueva)
            self._auditar(db, s, "modificar", "consultas", nuevo_id, original["paciente_id"],
                          f"corrige la consulta {cid}")
            return nuevo_id

        return self.f.mongo_tx(self.sesion, escribir)

    def actualizar_antecedentes(self, paciente_id: int, expediente_id, version: int,
                                antecedentes: dict, tipo_sangre: str | None = None) -> int:
        def escribir(s, db):
            repo = ExpedienteRepoMongo(db, s)
            if not repo.tiene_acceso(paciente_id, self.sesion.id_medico):
                raise PermisoDenegado("Sin acceso al expediente (RN-07).")
            nueva = repo.actualizar_antecedentes(
                oid(expediente_id), version, antecedentes,
                {"tipo_sangre": tipo_sangre} if tipo_sangre else None)
            self._auditar(db, s, "modificar", "expedientes", expediente_id, paciente_id,
                          "antecedentes actualizados")
            return nueva

        return self.f.mongo_tx(self.sesion, escribir)

    # --------------------------------------------------------- sincronización
    def pendientes(self) -> list[dict]:
        return ConsultaRepoMongo(self.f.mongo(self.sesion)).pendientes(self.sesion.id_medico)

    def sincronizar_pendientes(self) -> tuple[int, int]:
        """Reintenta marcar en PostgreSQL las citas de consultas pendientes.

        Devuelve (sincronizadas, siguen_pendientes). Es idempotente: si la
        cita ya estaba atendida, solo se marca la consulta.
        """
        repo = ConsultaRepoMongo(self.f.mongo(self.sesion))
        ok = fallan = 0
        for c in repo.pendientes(self.sesion.id_medico):
            try:
                with self.f.pg(self.sesion) as conn:
                    listo = CitaRepoPG(conn).marcar_atendida(c["cita_id"], self.sesion.id_medico)
                if listo:
                    repo.marcar_sincronizada(c["_id"])
                    ok += 1
                else:
                    fallan += 1
            except MediRedError as e:
                log.info("Sigue pendiente %s: %s", c["_id"], e.mensaje)
                fallan += 1
        return ok, fallan

