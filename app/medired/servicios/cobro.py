"""Cobro de citas atendidas (RF-07, CU-07, RN-05).

Todo ocurre dentro de sp_registrar_cobro en PostgreSQL: bloquea la cita con
SELECT ... FOR UPDATE, valida que esté atendida y sin cobro, e inserta. Si
dos recepcionistas cobran la misma cita al mismo tiempo, la segunda espera
el candado y luego recibe "RN-05: la cita ya tiene cobro".
"""
from __future__ import annotations

from datetime import date

from ..errores import DatosInvalidos
from ..modelos import METODOS_PAGO
from ..repositorios import CitaRepoPG, CobroRepoPG
from .base import Servicio


class CobroService(Servicio):
    roles_permitidos = ("recepcion",)

    def por_cobrar(self) -> list[dict]:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return CitaRepoPG(conn).por_cobrar()

    def registrar(self, id_cita: int, monto: float, metodo: str, simular_error: bool = False) -> int:
        if monto <= 0:
            raise DatosInvalidos("El monto debe ser mayor a cero.")
        if metodo not in METODOS_PAGO:
            raise DatosInvalidos("Método de pago inválido.")
        with self.f.pg(self.sesion) as conn:
            return CobroRepoPG(conn).registrar(
                id_cita, monto, metodo, self.sesion.id_usuario,
                simular_error and self.f.settings.modo_demo,
            )

    def de_cita(self, id_cita: int) -> dict | None:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return CobroRepoPG(conn).de_cita(id_cita)

    def listar(self, desde: date, hasta: date) -> list[dict]:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return CobroRepoPG(conn).listar(desde, hasta)
