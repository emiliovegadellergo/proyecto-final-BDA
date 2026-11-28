"""Clase base de los servicios: reglas de negocio y coordinación entre bases."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from ..conexion import ConexionFactory
from ..errores import PermisoDenegado
from ..modelos import Sesion
from ..repositorios import AuditoriaRepoMongo


class Servicio:
    roles_permitidos: tuple[str, ...] = ("admin", "recepcion", "medico")

    def __init__(self, fabrica: ConexionFactory, sesion: Sesion):
        if sesion.rol not in self.roles_permitidos:
            # Primera barrera (la app). La segunda y definitiva es la base de datos.
            raise PermisoDenegado(f"El rol '{sesion.rol}' no puede usar {type(self).__name__}.")
        self.f = fabrica
        self.sesion = sesion
        self.tz = fabrica.settings.zona_horaria

    # ---------------------------------------------------------- utilidades
    def _exigir_rol(self, *roles: str) -> None:
        if self.sesion.rol not in roles:
            raise PermisoDenegado(f"Esta acción es solo para: {', '.join(roles)}.")

    def _auditar(self, db, s, accion: str, coleccion: str, documento_id=None,
                 paciente_id: int | None = None, detalle=None) -> None:
        AuditoriaRepoMongo(db, s).registrar(
            self.sesion.username, self.sesion.rol, accion, coleccion, documento_id, paciente_id, detalle
        )

    def dia_local(self, dia: date) -> tuple[datetime, datetime]:
        """[00:00, 24:00) del día en la zona horaria de la clínica."""
        inicio = datetime.combine(dia, time.min, tzinfo=self.tz)
        return inicio, inicio + timedelta(days=1)

    def local(self, dia: date, hora: time) -> datetime:
        return datetime.combine(dia, hora, tzinfo=self.tz)


def a_bson_fecha(valor: date | datetime | None) -> datetime | None:
    """BSON no tiene tipo date; se guarda como Date UTC a medianoche."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)
    return datetime(valor.year, valor.month, valor.day, tzinfo=timezone.utc)
