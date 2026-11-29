"""Gráficas sin dependencias externas (HTML y CSS).

Streamlit dibuja sus gráficas con altair, y altair no se importa en Python 3.14
(rompe al cargar sus tipos). Este gráfico de barras evita esa dependencia y
funciona igual en cualquier versión de Python.
"""
from __future__ import annotations

from html import escape
from typing import Sequence

import streamlit as st

from . import tema


def barras(etiquetas: Sequence[str], valores: Sequence[float], detalles: Sequence[str] | None = None,
           altura: int = 240, formato: str = "${:,.0f}") -> None:
    """Gráfico de barras verticales; `detalles` es el texto que sale al pasar el cursor."""
    if not valores:
        return
    maximo = max(valores) or 1.0
    columnas = []
    for i, (etq, val) in enumerate(zip(etiquetas, valores)):
        pct = max(val / maximo * 100, 1.5 if val else 0)
        ayuda = escape(detalles[i]) if detalles else escape(f"{etq}: {formato.format(val)}")
        columnas.append(
            f'<div class="mr-bar" title="{ayuda}">'
            f'<span class="mr-bar-val">{escape(formato.format(val))}</span>'
            f'<div class="mr-bar-col" style="height:{pct:.1f}%"></div>'
            f'<span class="mr-bar-etq">{escape(str(etq))}</span></div>')
    st.markdown(
        f"""<style>
.mr-barras {{display:flex;align-items:flex-end;gap:6px;height:{altura}px;padding:8px 0 0;
  overflow-x:auto;border-bottom:1px solid {tema.LINEA}}}
.mr-bar {{flex:1 0 34px;height:100%;display:flex;flex-direction:column;justify-content:flex-end;
  align-items:center;gap:4px;min-width:34px}}
.mr-bar-col {{width:100%;background:{tema.AZUL};border-radius:3px 3px 0 0;min-height:0}}
.mr-bar-val {{font-size:.7rem;color:{tema.TINTA_SUAVE};white-space:nowrap}}
.mr-bar-etq {{font-size:.72rem;color:{tema.TINTA_SUAVE};padding-top:4px;white-space:nowrap}}
.mr-bar:hover .mr-bar-col {{opacity:.8}}
</style><div class="mr-barras" role="img" aria-label="Gráfico de barras">{''.join(columnas)}</div>""",
        unsafe_allow_html=True)
