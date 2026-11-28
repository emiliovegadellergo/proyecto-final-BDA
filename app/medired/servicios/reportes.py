"""Reportes y bitácora (RF-12, RF-13, CU-11). Solo administrador.

Los reportes de PostgreSQL corren en una transacción SERIALIZABLE READ
ONLY: ven una foto consistente aunque recepción esté cobrando en ese
momento, sin bloquear a nadie.
"""
from __future__ import annotations

from datetime import date

from ..repositorios import AuditoriaRepoMongo, ReporteRepoMongo, ReporteRepoPG
from .base import Servicio


class ReporteService(Servicio):
    roles_permitidos = ("admin",)

    def ingresos(self, desde: date, hasta: date) -> list[dict]:
        with self.f.pg(self.sesion, aislamiento="serializable", solo_lectura=True) as conn:
            return ReporteRepoPG(conn).ingresos(desde, hasta)

    def citas_por_especialidad(self, desde: date, hasta: date) -> list[dict]:
        with self.f.pg(self.sesion, aislamiento="serializable", solo_lectura=True) as conn:
            return ReporteRepoPG(conn).citas_por_especialidad(desde, hasta)

    def pacientes_por_diagnostico(self, texto: str | None = None) -> list[dict]:
        return ReporteRepoMongo(self.f.mongo(self.sesion)).pacientes_por_diagnostico(texto)

    def bitacora(self, paciente_id: int | None = None, usuario: str | None = None,
                 accion: str | None = None, limite: int = 200) -> list[dict]:
        return AuditoriaRepoMongo(self.f.mongo(self.sesion)).buscar(paciente_id, usuario, accion, limite)
