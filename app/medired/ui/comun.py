"""Utilidades compartidas por las páginas de Streamlit."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, TypeVar

import pandas as pd
import streamlit as st

from ..conexion import ConexionFactory
from ..errores import ConflictoVersion, HorarioOcupado, MediRedError, PermisoDenegado, SimulacionFalla
from ..modelos import Sesion

T = TypeVar("T")

ETIQUETA_ESTADO = {
    "agendada": "🗓️ agendada",
    "confirmada": "✅ confirmada",
    "atendida": "🩺 atendida",
    "cancelada": "✖️ cancelada",
    "no_asistio": "🚫 no asistió",
}


@st.cache_resource(show_spinner=False)
def fabrica() -> ConexionFactory:
    """Una sola fábrica (y sus pools) para todo el proceso de Streamlit."""
    return ConexionFactory()


def sesion() -> Sesion | None:
    return st.session_state.get("sesion")


def servicio(clase: type[T]) -> T:
    s = sesion()
    if s is None:
        st.stop()
    return clase(fabrica(), s)


def mostrar_error(e: MediRedError) -> None:
    icono = "🔒" if isinstance(e, PermisoDenegado) else "⚠️"
    texto = f"**{e.titulo}.** {e.mensaje}"
    if isinstance(e, (SimulacionFalla,)):
        st.warning(texto, icon="🧪")
    elif isinstance(e, (HorarioOcupado, ConflictoVersion)):
        st.warning(texto, icon="⏱️")
    else:
        st.error(texto, icon=icono)
    if e.detalle and e.detalle != e.mensaje:
        with st.expander("Detalle técnico (mensaje de la base de datos)"):
            st.code(str(e.detalle)[:2000], language="text")


def intentar(fn: Callable[..., T], *args: Any, **kw: Any) -> T | None:
    """Ejecuta fn mostrando los errores de dominio de forma amigable."""
    try:
        return fn(*args, **kw)
    except MediRedError as e:
        mostrar_error(e)
        return None


def hora_local(valor: datetime | None, formato: str = "%d/%m/%Y %H:%M") -> str:
    if valor is None:
        return ""
    tz = fabrica().settings.zona_horaria
    if valor.tzinfo is None:
        return valor.strftime(formato)
    return valor.astimezone(tz).strftime(formato)


def formato_fecha(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, datetime):  # incluye pd.Timestamp y pd.NaT
        return "" if pd.isna(v) else hora_local(v)
    return str(v)


def tabla(filas: list[dict], columnas: dict[str, str] | None = None, **kw: Any) -> None:
    """Muestra filas como tabla; columnas = {campo: encabezado}."""
    if not filas:
        st.info("Sin resultados.")
        return
    df = pd.DataFrame(filas)
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]) or any(isinstance(v, datetime) for v in df[c]):
            df[c] = [formato_fecha(v) for v in df[c]]
    if "estado" in df.columns:
        df["estado"] = df["estado"].map(lambda v: ETIQUETA_ESTADO.get(v, v))
    if columnas:
        df = df[[c for c in columnas if c in df.columns]].rename(columns=columnas)
    st.dataframe(df, hide_index=True, use_container_width=True, **kw)


def encabezado(titulo: str, ayuda: str | None = None) -> None:
    st.title(titulo)
    if ayuda:
        st.caption(ayuda)


def modo_demo() -> bool:
    return fabrica().settings.modo_demo
