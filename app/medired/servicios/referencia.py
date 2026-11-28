"""Referencias entre médicos (RF-10, CU-09, RN-08)."""
from __future__ import annotations

from bson import ObjectId

from ..errores import PermisoDenegado, ReglaNegocio
from ..modelos import Referencia
from ..repositorios import (ExpedienteRepoMongo, PacienteRepoPG, RedRepoMongo,
                            ReferenciaRepoMongo)
from ..repositorios.mongo import oid
from .base import Servicio


class ReferenciaService(Servicio):
    roles_permitidos = ("medico", "recepcion")

    # ------------------------------------------------------------- médico
    def referir(self, paciente_id: int, a_medico_id: int, motivo: str, urgencia: str = "media",
                especialidad_destino: str | None = None) -> ObjectId:
        self._exigir_rol("medico")
        ref = Referencia(paciente_id, self.sesion.id_medico, a_medico_id, motivo.strip(), urgencia).validar()
        db = self.f.mongo(self.sesion)
        red = {m["_id"] for m in RedRepoMongo(db).red(self.sesion.id_medico, niveles=2)}
        if a_medico_id not in red:
            raise ReglaNegocio("Solo puedes referir a médicos de tu red (RN-08).")

        def escribir(s, d):
            exp = ExpedienteRepoMongo(d, s).obtener_con_acceso(paciente_id, self.sesion.id_medico)
            if exp is None:
                raise PermisoDenegado("No puedes referir a un paciente cuyo expediente no tienes (RN-07).")
            doc = {
                "paciente_id": paciente_id,
                "expediente_id": exp["_id"],
                "de_medico_id": ref.de_medico_id,
                "a_medico_id": a_medico_id,
                "motivo": ref.motivo,
                "urgencia": ref.urgencia,
            }
            if especialidad_destino:
                doc["especialidad_destino"] = especialidad_destino
            rid = ReferenciaRepoMongo(d, s).crear(doc)
            self._auditar(d, s, "referir", "referencias", rid, paciente_id,
                          {"a_medico_id": a_medico_id, "urgencia": ref.urgencia})
            return rid

        return self.f.mongo_tx(self.sesion, escribir)

    def responder(self, referencia_id: str, aceptar: bool, motivo_rechazo: str | None = None) -> None:
        """Aceptar concede acceso al expediente en la misma transacción (RN-08)."""
        self._exigir_rol("medico")
        if not aceptar and not (motivo_rechazo or "").strip():
            raise ReglaNegocio("Indica el motivo del rechazo.")
        rid = oid(referencia_id)

        def escribir(s, d):
            ref = ReferenciaRepoMongo(d, s).responder(
                rid, self.sesion.id_medico, "aceptada" if aceptar else "rechazada",
                (motivo_rechazo or "").strip() or None)
            if aceptar:
                ExpedienteRepoMongo(d, s).otorgar_acceso(ref["paciente_id"], self.sesion.id_medico,
                                                         "referencia", rid)
            self._auditar(d, s, "aceptar" if aceptar else "rechazar", "referencias", rid,
                          ref["paciente_id"], {"motivo_rechazo": motivo_rechazo} if not aceptar else None)

        self.f.mongo_tx(self.sesion, escribir)

    def recibidas(self, estado: str | None = None) -> list[dict]:
        self._exigir_rol("medico")
        db = self.f.mongo(self.sesion)
        return self._con_nombres(ReferenciaRepoMongo(db).recibidas(self.sesion.id_medico, estado))

    def enviadas(self) -> list[dict]:
        self._exigir_rol("medico")
        db = self.f.mongo(self.sesion)
        return self._con_nombres(ReferenciaRepoMongo(db).enviadas(self.sesion.id_medico))

    # ----------------------------------------------------------- recepción
    def aceptadas_por_agendar(self) -> list[dict]:
        """Referencias aceptadas que aún no tienen cita en PostgreSQL."""
        self._exigir_rol("recepcion")
        db = self.f.mongo(self.sesion)
        refs = [r for r in ReferenciaRepoMongo(db).por_estado("aceptada") if not r.get("cita_id")]
        return self._con_nombres(refs)

    def ligar_cita(self, referencia_id, cita_id: int) -> None:
        self._exigir_rol("recepcion")
        ReferenciaRepoMongo(self.f.mongo(self.sesion)).ligar_cita(oid(referencia_id), cita_id)

    # ------------------------------------------------------------ apoyo
    def _con_nombres(self, refs: list[dict]) -> list[dict]:
        """Agrega nombres legibles (médicos desde medicos_red, pacientes desde la base permitida)."""
        if not refs:
            return refs
        db = self.f.mongo(self.sesion)
        medicos = {m["_id"]: m["nombre"] for m in RedRepoMongo(db).todos()}
        pacientes: dict[int, str] = {}
        ids = {r["paciente_id"] for r in refs}
        if self.sesion.es_medico:
            for e in db.expedientes.find({"paciente_id": {"$in": list(ids)},
                                          "acceso.medico_id": self.sesion.id_medico},
                                         {"paciente_id": 1, "nombre_paciente": 1}):
                pacientes[e["paciente_id"]] = e["nombre_paciente"]
        else:
            with self.f.pg(self.sesion, solo_lectura=True) as conn:
                repo = PacienteRepoPG(conn)
                for pid in ids:
                    p = repo.obtener(pid)
                    if p:
                        pacientes[pid] = f"{p['nombre']} {p['apellidos']}"
        for r in refs:
            r["de_medico"] = medicos.get(r["de_medico_id"], r["de_medico_id"])
            r["a_medico"] = medicos.get(r["a_medico_id"], r["a_medico_id"])
            r["paciente"] = pacientes.get(r["paciente_id"], f"Paciente {r['paciente_id']}")
        return refs

