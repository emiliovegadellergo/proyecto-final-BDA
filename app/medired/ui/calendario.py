"""Vista de calendario (día / semana / mes / lista) para las agendas.

Usa el componente streamlit-calendar (FullCalendar). La navegación (anterior,
hoy, siguiente y el tipo de vista) se controla desde Python para pedir a
PostgreSQL solo el rango visible: AgendaService.agenda(desde, dias=n).
Hacer clic en una cita la devuelve como fila seleccionada.
"""
from __future__ import annotations

import hashlib
import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable

import streamlit as st
from streamlit_calendar import calendar as fc_calendar

from . import tema
from .comun import fabrica

VISTAS = {"Día": "timeGridDay", "Semana": "timeGridWeek", "Mes": "dayGridMonth", "Lista": "lista"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


@dataclass(frozen=True)
class Rango:
    vista: str          # clave de VISTAS
    fecha: date         # fecha de referencia
    desde: date
    dias: int

    @property
    def titulo(self) -> str:
        f = self.fecha
        if self.vista in ("Día", "Lista"):
            return f"{DIAS[f.weekday()].capitalize()} {f.day} de {MESES[f.month - 1]} de {f.year}"
        if self.vista == "Semana":
            fin = self.desde + timedelta(days=6)
            if self.desde.month == fin.month:
                return f"{self.desde.day} – {fin.day} de {MESES[fin.month - 1]} de {fin.year}"
            return (f"{self.desde.day} de {MESES[self.desde.month - 1]} – "
                    f"{fin.day} de {MESES[fin.month - 1]} de {fin.year}")
        return f"{MESES[f.month - 1].capitalize()} de {f.year}"


def _rango(vista: str, f: date) -> Rango:
    if vista == "Semana":
        lunes = f - timedelta(days=f.weekday())
        return Rango(vista, f, lunes, 7)
    if vista == "Mes":
        primero = f.replace(day=1)
        inicio = primero - timedelta(days=primero.weekday())
        return Rango(vista, f, inicio, 42)
    return Rango(vista, f, f, 1)


def _mover(f: date, vista: str, paso: int) -> date:
    if vista == "Semana":
        return f + timedelta(days=7 * paso)
    if vista == "Mes":
        m = f.month - 1 + paso
        y, m = f.year + m // 12, m % 12 + 1
        return date(y, m, min(f.day, monthrange(y, m)[1]))
    return f + timedelta(days=paso)


def hoy() -> date:
    """Fecha de hoy en la zona horaria de la clínica (el servidor puede estar en UTC)."""
    return datetime.now(fabrica().settings.zona_horaria).date()


def controles(clave: str, vista_inicial: str = "Semana") -> Rango:
    """Barra de navegación del calendario. Guarda vista y fecha en la sesión."""
    k_vista, k_fecha = f"{clave}_vista", f"{clave}_fecha"
    st.session_state.setdefault(k_fecha, hoy())
    st.session_state.setdefault(k_vista, vista_inicial)

    def mover(paso: int) -> None:
        st.session_state[k_fecha] = (hoy() if paso == 0 else
                                     _mover(st.session_state[k_fecha], st.session_state[k_vista], paso))

    titulo = st.empty()
    c_nav, _, c_vista = st.columns([3.6, 1.4, 3.2], vertical_alignment="center")
    with c_nav:
        b1, b2, b3 = st.columns([1.25, 0.8, 1.25], gap="small")
        b1.button("Anterior", icon=":material/chevron_left:", key=f"{clave}_ant", on_click=mover, args=(-1,),
                  use_container_width=True)
        b2.button("Hoy", key=f"{clave}_hoy", on_click=mover, args=(0,), use_container_width=True)
        b3.button("Siguiente", icon=":material/chevron_right:", key=f"{clave}_sig", on_click=mover,
                  args=(1,), use_container_width=True)
    with c_vista:
        vista = st.segmented_control("Vista", list(VISTAS), key=k_vista, label_visibility="collapsed")
        if vista is None:  # el control permite deseleccionar; se vuelve a la vista anterior
            vista = vista_inicial
    r = _rango(vista, st.session_state[k_fecha])
    titulo.markdown(f'<div class="mr-cal-titulo">{tema.e(r.titulo)}</div>', unsafe_allow_html=True)
    return r


def _local(v: datetime) -> str:
    """ISO sin zona en la hora de la clínica (FullCalendar la toma tal cual)."""
    tz = fabrica().settings.zona_horaria
    if v.tzinfo is not None:
        v = v.astimezone(tz)
    return v.replace(tzinfo=None).isoformat(timespec="minutes")


def _limites_horario(filas: list[dict]) -> tuple[str, str]:
    tz = fabrica().settings.zona_horaria
    inicio, fin = 8, 20
    for f in filas:
        a = f["inicio"].astimezone(tz) if f["inicio"].tzinfo else f["inicio"]
        b = f["fin"].astimezone(tz) if f.get("fin") and f["fin"].tzinfo else (f.get("fin") or a)
        inicio = min(inicio, a.hour)
        fin = max(fin, b.hour + (1 if b.minute else 0))
    return f"{inicio:02d}:00:00", f"{min(fin, 24):02d}:00:00"


def _primera_hora(filas: list[dict]) -> str:
    """Hora a la que se desplaza la rejilla: la de la primera cita (o las 8:00)."""
    tz = fabrica().settings.zona_horaria
    horas = [(f["inicio"].astimezone(tz) if f["inicio"].tzinfo else f["inicio"]).hour for f in filas]
    return f"{min(horas, default=8):02d}:00:00"


def _css() -> str:
    reglas = []
    for estado, (_, tinta, fondo) in tema.ESTADOS.items():
        borde = tema.AZUL if estado in ("agendada", "confirmada") else tinta
        extra = ""
        if estado == "cancelada":
            extra = "text-decoration: line-through; border-style: dashed; opacity: .8;"
        if estado == "no_asistio":
            extra = ("background-image: repeating-linear-gradient(135deg, transparent 0 6px, "
                     "rgba(184,110,0,.14) 6px 12px);")
        reglas.append(
            f".fc .fc-event.st-{estado} {{ background-color: {fondo}; border: 1.5px solid {borde}; "
            f"border-left-width: 4px; color: {tinta}; {extra} }}"
            f".fc .fc-event.st-{estado} .fc-event-main, .fc .fc-event.st-{estado} .fc-event-time,"
            f".fc .fc-event.st-{estado} .fc-event-title {{ color: {tinta}; }}")
    return f"""
@import url('{tema.URL_FUENTE}');
.fc {{ font-family: {tema.FUENTE}; color: {tema.TINTA}; font-variant-numeric: tabular-nums;
  --fc-border-color: {tema.LINEA}; --fc-page-bg-color: {tema.SUPERFICIE};
  --fc-today-bg-color: {tema.AZUL_CLARO}66; --fc-now-indicator-color: #C2410C;
  --fc-neutral-bg-color: {tema.PAPEL}; }}
.fc .fc-scrollgrid {{ border-radius: 8px; overflow: hidden; background: {tema.SUPERFICIE}; }}
.fc .fc-col-header-cell {{ background: {tema.PAPEL}; }}
.fc .fc-col-header-cell-cushion {{ color: {tema.TINTA}; font-weight: 700; padding: 8px 4px;
  text-decoration: none; text-transform: lowercase; }}
.fc .fc-daygrid-day-number {{ color: {tema.TINTA_SUAVE}; text-decoration: none; font-weight: 600; }}
.fc .fc-day-today .fc-daygrid-day-number {{ background: {tema.AZUL}; color: #fff; border-radius: 999px;
  min-width: 1.7em; text-align: center; margin: 3px; padding: 2px 6px; }}
.fc .fc-timegrid-slot {{ height: 2.9em; }}
.fc .fc-timegrid-slot-minor {{ border-top-style: dotted; }}
.fc .fc-timegrid-slot-label-cushion, .fc .fc-timegrid-axis-cushion {{ color: {tema.TINTA_SUAVE};
  font-size: .82rem; }}
.fc .fc-event {{ border-radius: 5px; cursor: pointer; box-shadow: none; font-size: .83rem; }}
.fc .fc-event:focus-visible {{ outline: 2px solid {tema.TINTA}; outline-offset: 1px; }}
.fc .fc-event-main {{ padding: 2px 5px; line-height: 1.25; }}
.fc .fc-timegrid-more-link {{ background: {tema.PAPEL}; color: {tema.AZUL}; font-weight: 700;
  border: 1px solid {tema.LINEA}; border-radius: 5px; }}
.fc .fc-event-time {{ font-weight: 700; }}
.fc .fc-event-title {{ font-weight: 600; }}
.fc .fc-daygrid-event {{ white-space: nowrap; overflow: hidden; }}
.fc .fc-daygrid-more-link {{ color: {tema.AZUL}; font-weight: 700; }}
.fc .fc-bg-event.mr-atencion {{ background: {tema.AZUL_CLARO}; opacity: .55; }}
.fc .fc-popover {{ border-radius: 8px; box-shadow: 0 8px 24px rgba(22,33,46,.14); }}
{''.join(reglas)}
"""


def calendario(filas: list[dict], r: Rango, clave: str, titulo: Callable[[dict], str],
               detalle: Callable[[dict], str] | None = None, alto: int | None = None,
               atencion: list[tuple[datetime, datetime]] | None = None) -> dict | None:
    """Dibuja las citas del rango y devuelve la fila de la cita en la que se hizo clic.

    atencion: ventanas del horario de atención, que se sombrean como fondo.
    """
    conteo: dict[str, int] = {}
    for f in filas:
        conteo[f["estado"]] = conteo.get(f["estado"], 0) + 1
    tema.leyenda(conteo)

    k_sel = f"{clave}_sel"
    if r.vista == "Lista":
        return None  # la vista de lista la dibuja la página con su tabla

    eventos = [{
        "id": str(f["id_cita"]),
        "title": titulo(f),
        "start": _local(f["inicio"]),
        "end": _local(f["fin"]) if f.get("fin") else None,
        "classNames": [f"st-{f['estado']}"],
        "extendedProps": {"detalle": detalle(f) if detalle else ""},
    } for f in filas]
    ventanas = [{"start": _local(a), "end": _local(b), "display": "background",
                 "classNames": ["mr-atencion"]} for a, b in (atencion or [])]
    min_t, max_t = _limites_horario(filas + [{"inicio": a, "fin": b} for a, b in (atencion or [])])
    hora = {"hour": "2-digit", "minute": "2-digit", "hour12": False}
    opciones = {
        "initialView": VISTAS[r.vista],
        "initialDate": r.fecha.isoformat(),
        "headerToolbar": False,
        "firstDay": 1,
        "locale": "es",
        "allDaySlot": False,
        "nowIndicator": True,
        "slotMinTime": min_t,
        "slotMaxTime": max_t,
        "scrollTime": _primera_hora(filas + [{"inicio": a} for a, _ in (atencion or [])]),
        "slotDuration": "00:30:00",
        "slotLabelFormat": hora,
        "eventTimeFormat": hora,
        "dayHeaderFormat": ({"weekday": "long", "day": "numeric", "month": "long"} if r.vista == "Día"
                            else {"weekday": "short", "day": "numeric"} if r.vista == "Semana"
                            else {"weekday": "short"}),
        "expandRows": True,
        "height": alto or (760 if r.vista == "Mes" else 700),
        "dayMaxEvents": 4,
        "eventMaxStack": 2,
        "eventDisplay": "block",
        "displayEventEnd": False,
        "displayEventTime": r.vista != "Mes",
        "moreLinkText": "más",
        "noEventsText": "Sin citas",
        "slotEventOverlap": False,
        "navLinks": False,
    }
    # La clave incluye vista y fecha: al navegar se monta un calendario nuevo en esa fecha.
    # La clave cambia con la vista, la fecha y los datos: así el calendario se vuelve a
    # montar (y a desplazar a la primera cita) cuando algo cambia en la base.
    huella = hashlib.md5(json.dumps([eventos, ventanas], sort_keys=True, default=str).encode()).hexdigest()[:10]
    estado = fc_calendar(events=eventos + ventanas, options=opciones, custom_css=_css(),
                         callbacks=["eventClick", "dateClick"], key=f"{clave}_{r.vista}_{r.fecha}_{huella}")
    if estado and estado.get("callback") == "eventClick":
        st.session_state[k_sel] = int(estado["eventClick"]["event"]["id"])
    elif estado and estado.get("callback") == "dateClick" and r.vista == "Mes":
        # En el mes, un clic en un día abre ese día.
        dia = date.fromisoformat(estado["dateClick"]["date"][:10])
        marca = (r.fecha, dia)
        if st.session_state.get(f"{clave}_ultimo_clic") != marca:
            st.session_state[f"{clave}_ultimo_clic"] = marca
            st.session_state[f"{clave}_fecha"] = dia
            st.session_state[f"{clave}_vista"] = "Día"
            st.rerun()
    sel = st.session_state.get(k_sel)
    return next((f for f in filas if f["id_cita"] == sel), None)


def horario_semanal(horarios: list[dict], clave: str) -> None:
    """Semana tipo con los bloques de atención del médico (eventos recurrentes por día)."""
    eventos = [{
        "title": f"{h['hospital']}, consultorio {h['consultorio']}",
        "daysOfWeek": [h["dia_semana"] % 7],  # FullCalendar: 0 = domingo
        "startTime": f"{h['hora_inicio']:%H:%M}",
        "endTime": f"{h['hora_fin']:%H:%M}",
        "classNames": ["st-confirmada"],
    } for h in horarios]
    inicios = [h["hora_inicio"].hour for h in horarios] or [8]
    fines = [h["hora_fin"].hour + (1 if h["hora_fin"].minute else 0) for h in horarios] or [20]
    hora = {"hour": "2-digit", "minute": "2-digit", "hour12": False}
    opciones = {
        "initialView": "timeGridWeek", "headerToolbar": False, "firstDay": 1, "locale": "es",
        "allDaySlot": False, "slotMinTime": f"{min(inicios + [8]):02d}:00:00",
        "slotMaxTime": f"{max(fines + [14]):02d}:00:00", "slotDuration": "01:00:00",
        "slotLabelFormat": hora, "eventTimeFormat": hora, "dayHeaderFormat": {"weekday": "long"},
        "height": "auto", "expandRows": True, "displayEventEnd": True,
    }
    huella = hashlib.md5(json.dumps(eventos, sort_keys=True).encode()).hexdigest()[:10]
    fc_calendar(events=eventos, options=opciones, custom_css=_css(), callbacks=[],
                key=f"{clave}_{huella}")


def ficha(cita: dict, lineas: list[str]) -> None:
    """Resumen grande de la cita seleccionada."""
    tz = fabrica().settings.zona_horaria
    ini = cita["inicio"].astimezone(tz) if cita["inicio"].tzinfo else cita["inicio"]
    fin = cita.get("fin")
    if fin is not None and fin.tzinfo:
        fin = fin.astimezone(tz)
    hora = f"{ini:%H:%M}" + (f"–{fin:%H:%M}" if fin else "")
    fecha = f"{DIAS[ini.weekday()]} {ini.day} de {MESES[ini.month - 1]}"
    extra = "".join(f'<div class="donde">{tema.e(x)}</div>' for x in lineas if x)
    st.markdown(
        f'<div class="mr-ficha"><div class="fecha">{tema.e(fecha.capitalize())}'
        f'{tema.chip_estado(cita["estado"])}</div><div class="hora">{hora}</div>'
        f'<div class="quien">{tema.e(cita.get("paciente", ""))}</div>{extra}</div>',
        unsafe_allow_html=True)
