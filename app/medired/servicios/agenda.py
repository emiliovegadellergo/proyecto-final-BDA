"""Agenda de citas (RF-04, RF-05, CU-04, CU-05).

La regla de no encimar citas (RN-01, RN-02) la garantiza PostgreSQL con
restricciones de exclusión sobre cita.periodo. Aquí no se hace "primero
consulto si está libre y luego inserto" como mecanismo de seguridad, porque
entre la consulta y el insert otra recepcionista podría ganar el hueco: la
consulta de huecos es solo para mostrar opciones, y la autoridad es la base.
"""
from __future__ import annotations

import time as _time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ..errores import DatosInvalidos
from ..modelos import Cita
from ..repositorios import CatalogoRepoPG, CitaRepoPG
from .base import Servicio

ESTADOS_MANUALES = {
    "confirmada": ("recepcion",),
    "cancelada": ("recepcion",),
    "no_asistio": ("recepcion", "medico"),
}


@dataclass(frozen=True)
class Hueco:
    inicio: datetime
    fin: datetime
    id_consultorio: int

    @property
    def etiqueta(self) -> str:
        return f"{self.inicio:%H:%M} – {self.fin:%H:%M}"


class AgendaService(Servicio):
    roles_permitidos = ("recepcion", "medico", "admin")

    def agenda(self, dia: date, id_medico: int | None = None, id_consultorio: int | None = None,
               dias: int = 1) -> list[dict]:
        if self.sesion.es_medico:
            id_medico = self.sesion.id_medico  # además, la RLS lo impone en la base
        desde, _ = self.dia_local(dia)
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return CitaRepoPG(conn).agenda(desde, desde + timedelta(days=dias), id_medico, id_consultorio)

    def obtener(self, id_cita: int) -> dict | None:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return CitaRepoPG(conn).obtener(id_cita)

    def huecos_libres(self, id_medico: int, id_consultorio: int, dia: date,
                      id_paciente: int | None = None, duracion_min: int | None = None,
                      excluir_cita: int | None = None) -> list[Hueco]:
        """Huecos dentro del horario de atención (RN-03) sin choques (RN-01, RN-02)."""
        duracion = timedelta(minutes=duracion_min or self.f.settings.duracion_cita_min)
        desde, hasta = self.dia_local(dia)
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            horarios = CatalogoRepoPG(conn).horarios(id_medico, dia.isoweekday(), id_consultorio)
            ocupados = CitaRepoPG(conn).ocupados(id_medico, id_paciente, desde, hasta, excluir_cita)
        ahora = datetime.now(self.tz)
        huecos: list[Hueco] = []
        for h in horarios:
            t = self.local(dia, h["hora_inicio"])
            limite = self.local(dia, h["hora_fin"])
            while t + duracion <= limite:
                fin = t + duracion
                choca = any(o["inicio"] < fin and t < o["fin"] for o in ocupados)
                if not choca and t > ahora:
                    huecos.append(Hueco(t, fin, h["id_consultorio"]))
                t = fin
        return huecos

    def agendar(self, id_paciente: int, id_medico: int, id_consultorio: int, id_especialidad: int,
                inicio: datetime, motivo: str = "", duracion_min: int | None = None,
                pausa_demo_seg: float = 0) -> int:
        """Inserta la cita en una transacción.

        pausa_demo_seg mantiene la transacción abierta unos segundos antes del
        COMMIT, para que en el video se vea cómo la segunda recepcionista
        queda esperando y luego recibe "Horario ya ocupado".
        """
        self._exigir_rol("recepcion")
        duracion = timedelta(minutes=duracion_min or self.f.settings.duracion_cita_min)
        if inicio < datetime.now(self.tz):
            raise DatosInvalidos("No se pueden agendar citas en el pasado.")
        cita = Cita(id_paciente, id_medico, id_consultorio, id_especialidad, inicio,
                    inicio + duracion, motivo.strip()).validar()
        with self.f.pg(self.sesion) as conn:
            id_cita = CitaRepoPG(conn).crear(cita)
            if pausa_demo_seg and self.f.settings.modo_demo:
                _time.sleep(min(pausa_demo_seg, 15))
        return id_cita

    def reprogramar(self, id_cita: int, version: int, nuevo_inicio: datetime,
                    id_consultorio: int, duracion_min: int | None = None) -> int:
        self._exigir_rol("recepcion")
        duracion = timedelta(minutes=duracion_min or self.f.settings.duracion_cita_min)
        if nuevo_inicio < datetime.now(self.tz):
            raise DatosInvalidos("No se puede reprogramar al pasado.")
        with self.f.pg(self.sesion) as conn:
            return CitaRepoPG(conn).reprogramar(id_cita, version, nuevo_inicio,
                                                nuevo_inicio + duracion, id_consultorio)

    def cambiar_estado(self, id_cita: int, version: int, estado: str) -> int:
        """Confirmar, cancelar o marcar no asistió. 'atendida' solo vía ConsultaService."""
        if estado not in ESTADOS_MANUALES:
            raise DatosInvalidos(f"El estado '{estado}' no se asigna desde la agenda.")
        self._exigir_rol(*ESTADOS_MANUALES[estado])
        with self.f.pg(self.sesion) as conn:
            return CitaRepoPG(conn).cambiar_estado(id_cita, version, estado)
