"""Pacientes (RF-02). PostgreSQL es la fuente oficial; Mongo guarda la copia del nombre."""
from __future__ import annotations

import logging

from ..errores import MediRedError
from ..modelos import Paciente
from ..repositorios import CitaRepoPG, ExpedienteRepoMongo, PacienteRepoPG
from .base import Servicio, a_bson_fecha

log = logging.getLogger(__name__)


class PacienteService(Servicio):
    roles_permitidos = ("recepcion", "medico")

    def buscar(self, texto: str = "") -> list[dict]:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return PacienteRepoPG(conn).buscar(texto)

    def obtener(self, id_paciente: int) -> dict | None:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return PacienteRepoPG(conn).obtener(id_paciente)

    def citas(self, id_paciente: int) -> list[dict]:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return CitaRepoPG(conn).del_paciente(id_paciente)

    def registrar(self, p: Paciente) -> tuple[int, str | None]:
        """Alta en PostgreSQL y creación del expediente vacío en MongoDB.

        Si Mongo no responde, el paciente queda registrado igualmente: el
        expediente se crea la primera vez que un médico lo abre
        (ExpedienteRepoMongo.asegurar). Devuelve (id, aviso).
        """
        self._exigir_rol("recepcion")
        p.validar()
        with self.f.pg(self.sesion) as conn:
            id_paciente = PacienteRepoPG(conn).crear(p)
        aviso = None
        try:
            def crear(s, db):
                ExpedienteRepoMongo(db, s).crear_vacio(
                    id_paciente, p.nombre_completo,
                    {"fecha_nacimiento": a_bson_fecha(p.fecha_nacimiento), "sexo": p.sexo},
                )
                self._auditar(db, s, "crear", "expedientes", paciente_id=id_paciente,
                              detalle="expediente vacío al registrar paciente")
            self.f.mongo_tx(self.sesion, crear)
        except MediRedError as e:
            log.warning("Expediente diferido para paciente %s: %s", id_paciente, e.detalle)
            aviso = ("El paciente quedó registrado; el expediente en MongoDB se creará "
                     "cuando un médico lo abra.")
        return id_paciente, aviso

    def actualizar(self, p: Paciente) -> None:
        self._exigir_rol("recepcion")
        p.validar()
        with self.f.pg(self.sesion) as conn:
            PacienteRepoPG(conn).actualizar(p)
