"""Identidad visual de MediRed.

Paleta «tinta sobre expediente»: fondo de papel clínico frío, texto en tinta
azul-pizarra y un azul de bolígrafo como color de acción. Los estados de la
cita tienen color propio y se usan igual en el calendario, en la leyenda y en
las tablas, para que la persona aprenda un solo código.

Tipografía: Atkinson Hyperlegible Next, diseñada para máxima legibilidad
(Braille Institute); los horarios usan cifras tabulares.
"""
from __future__ import annotations

import html

import streamlit as st

PAPEL = "#F4F7F6"
SUPERFICIE = "#FFFFFF"
TINTA = "#16212E"
TINTA_SUAVE = "#556170"
LINEA = "#D6DEDB"
AZUL = "#2440B3"
AZUL_CLARO = "#E5EAFA"

# estado: (etiqueta, color de tinta, fondo)
ESTADOS = {
    "agendada": ("Agendada", AZUL, SUPERFICIE),
    "confirmada": ("Confirmada", SUPERFICIE, AZUL),
    "atendida": ("Atendida", "#3F5E50", "#E2EBE6"),
    "no_asistio": ("No asistió", "#7A4A00", "#FBEBCF"),
    "cancelada": ("Cancelada", "#A3271F", "#FBECEA"),
}

FUENTE = ("'Atkinson Hyperlegible Next', 'Atkinson Hyperlegible', system-ui, -apple-system, "
          "'Segoe UI', sans-serif")
URL_FUENTE = ("https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Next:"
              "wght@400;500;600;700;800&display=swap")

_CSS = f"""
<style>
@import url('{URL_FUENTE}');
:root {{
  --mr-papel: {PAPEL}; --mr-superficie: {SUPERFICIE}; --mr-tinta: {TINTA};
  --mr-tinta-suave: {TINTA_SUAVE}; --mr-linea: {LINEA}; --mr-azul: {AZUL};
  --mr-azul-claro: {AZUL_CLARO};
}}
.stApp, .stApp :is(p, li, label, button, input, textarea, h1, h2, h3, h4, h5, h6, td, th, a, div, span)
  :not([data-testid="stIconMaterial"]):not(code *):not(pre *) {{
  font-family: {FUENTE};
}}
/* Los íconos de Streamlit (alertas, botones, toasts) deben conservar su fuente de símbolos;
   si heredan la fuente del tema se ve el nombre del ícono ("warning") encimado sobre el texto. */
.stApp [data-testid*="Icon"], .stApp [data-testid*="Icon"] * {{
  font-family: "Material Symbols Rounded" !important;
}}
.stApp h1 {{ font-weight: 800; letter-spacing: -0.02em; font-size: 2.1rem; line-height: 1.15; }}
.stApp h2, .stApp h3 {{ font-weight: 700; letter-spacing: -0.01em; }}
.block-container {{ padding-top: 2.2rem; max-width: 1240px; }}

/* Barra lateral: superficie blanca con filo, como la pestaña de un expediente */
section[data-testid="stSidebar"] {{
  background: var(--mr-superficie); border-right: 1px solid var(--mr-linea);
}}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {{ border-radius: 6px; }}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] {{
  background: var(--mr-azul-claro);
}}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] span {{
  color: var(--mr-azul); font-weight: 700;
}}

[data-testid="stHeaderActionElements"] {{ display: none; }}

/* Encabezado de página */
.mr-titulo {{ margin: 0 0 0.35rem 0; }}
.mr-nota {{
  display: flex; gap: 0.75rem; align-items: baseline; max-width: 78ch;
  color: var(--mr-tinta-suave); font-size: 0.95rem; line-height: 1.5;
  margin: 0 0 1.4rem 0;
}}
.mr-motor {{
  flex: none; font-size: 0.78rem; font-weight: 700; padding: 0.1rem 0.5rem;
  border-radius: 999px; border: 1px solid currentColor; line-height: 1.4;
}}
.mr-motor.pg {{ color: #1F4E8C; }}
.mr-motor.mongo {{ color: #2F6B3A; }}
.mr-motor.ambas {{ color: var(--mr-tinta-suave); }}

/* Identidad en la barra lateral */
.mr-marca {{ font-weight: 800; font-size: 1.35rem; letter-spacing: -0.02em; color: var(--mr-tinta); }}
.mr-marca b {{ color: var(--mr-azul); font-weight: 800; }}
.mr-quien {{ margin-top: 0.6rem; line-height: 1.35; }}
.mr-quien .nombre {{ font-weight: 700; color: var(--mr-tinta); }}
.mr-quien .rol {{ color: var(--mr-tinta-suave); font-size: 0.9rem; }}

.mr-cal-titulo {{ font-size: 1.45rem; font-weight: 800; letter-spacing: -0.015em; line-height: 1.2;
  color: var(--mr-tinta); margin: 0.2rem 0 0.1rem 0; }}

/* Leyenda / conteo de estados */
.mr-leyenda {{ display: flex; flex-wrap: wrap; gap: 0.45rem 1.1rem; margin: 0.4rem 0 0.2rem 0;
  font-size: 0.92rem; color: var(--mr-tinta); font-variant-numeric: tabular-nums; }}
.mr-leyenda span {{ display: inline-flex; align-items: center; gap: 0.4rem; }}
.mr-leyenda i {{ width: 0.95rem; height: 0.95rem; border-radius: 3px; display: inline-block;
  border: 1.5px solid; }}
.mr-leyenda .total {{ font-weight: 700; }}

/* Ficha de la cita seleccionada */
.mr-ficha {{ border-left: 4px solid var(--mr-azul); padding: 0.2rem 0 0.2rem 1rem; margin: 0.2rem 0 0.8rem 0; }}
.mr-ficha .hora {{ font-size: 1.7rem; font-weight: 800; font-variant-numeric: tabular-nums;
  letter-spacing: -0.01em; color: var(--mr-tinta); line-height: 1.1; }}
.mr-ficha .fecha {{ color: var(--mr-tinta-suave); font-weight: 600; margin-bottom: 0.1rem; }}
.mr-ficha .fecha .mr-chip {{ margin-left: 0.4rem; }}
.mr-ficha .quien {{ font-size: 1.15rem; font-weight: 700; margin-top: 0.15rem; }}
.mr-ficha .donde {{ color: var(--mr-tinta-suave); margin-top: 0.15rem; }}
.mr-chip {{ display: inline-block; font-size: 0.82rem; font-weight: 700; padding: 0.08rem 0.55rem;
  border-radius: 999px; border: 1.5px solid; vertical-align: middle; margin-left: 0.5rem; }}

/* Encabezado del paciente en la consulta */
.mr-paciente {{ border-left: 4px solid var(--mr-azul); padding: 0.1rem 0 0.2rem 1rem; margin: 0.4rem 0 1rem 0; }}
.mr-paciente .nombre {{ font-size: 1.6rem; font-weight: 800; letter-spacing: -0.015em; line-height: 1.2; }}
.mr-paciente .datos {{ display: flex; flex-wrap: wrap; gap: 0.3rem 1.2rem; margin-top: 0.3rem;
  font-weight: 600; font-variant-numeric: tabular-nums; }}
.mr-paciente .cita {{ color: var(--mr-tinta-suave); margin-top: 0.2rem; }}

/* Tarjeta de conexión en inicio */
.mr-conexion {{ border-top: 3px solid var(--mr-linea); padding-top: 0.7rem; }}
.mr-conexion.ok {{ border-top-color: #2F7D5B; }}
.mr-conexion.error {{ border-top-color: #A3271F; }}
.mr-conexion h4 {{ margin: 0 0 0.2rem 0; font-size: 1.05rem; }}
.mr-conexion .dato {{ font-variant-numeric: tabular-nums; }}

/* Login */
.mr-login-marca {{ font-size: clamp(2.8rem, 6vw, 4.4rem); font-weight: 800; letter-spacing: -0.035em;
  line-height: 0.95; color: var(--mr-tinta); margin: 1.5rem 0 0.8rem 0; }}
.mr-login-marca b {{ color: var(--mr-azul); }}
.mr-login-texto {{ font-size: 1.1rem; color: var(--mr-tinta-suave); max-width: 34ch; line-height: 1.5; }}
.mr-roles {{ margin-top: 1.6rem; display: grid; gap: 0.7rem; max-width: 40ch; }}
.mr-roles div {{ border-left: 3px solid var(--mr-linea); padding-left: 0.8rem; color: var(--mr-tinta-suave); }}
.mr-roles b {{ color: var(--mr-tinta); display: block; }}

/* Resultados del laboratorio de seguridad */
.mr-prueba {{ display: flex; gap: 0.6rem; align-items: baseline; }}
.mr-veredicto {{ flex: none; font-weight: 800; font-size: 0.85rem; padding: 0.05rem 0.5rem;
  border-radius: 4px; }}
.mr-veredicto.si {{ background: #E2EBE6; color: #2F6B3A; }}
.mr-veredicto.no {{ background: #FBECEA; color: #A3271F; }}

@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}
</style>
"""


def aplicar() -> None:
    """Inyecta la hoja de estilos (una vez por ejecución de la página)."""
    st.markdown(_CSS, unsafe_allow_html=True)


def e(texto: object) -> str:
    """Escapa texto que viene de la base antes de meterlo en HTML."""
    return html.escape("" if texto is None else str(texto))


def chip_estado(estado: str) -> str:
    etiqueta, tinta, fondo = ESTADOS.get(estado, (estado, TINTA, SUPERFICIE))
    borde = AZUL if estado in ("agendada", "confirmada") else tinta
    return (f'<span class="mr-chip" style="color:{tinta};background:{fondo};border-color:{borde}">'
            f"{e(etiqueta)}</span>")


def leyenda(conteo: dict[str, int] | None = None) -> None:
    """Leyenda de colores; con conteo, cada color dice cuántas citas hay en ese estado."""
    partes = []
    if conteo is not None:
        total = sum(conteo.values())
        partes.append(f'<span class="total">{total} {"cita" if total == 1 else "citas"}</span>')
    for clave, (etiqueta, tinta, fondo) in ESTADOS.items():
        borde = AZUL if clave in ("agendada", "confirmada") else tinta
        n = f" {conteo.get(clave, 0)}" if conteo is not None else ""
        if conteo is not None and not conteo.get(clave):
            continue
        partes.append(f'<span><i style="background:{fondo};border-color:{borde}"></i>{e(etiqueta)}{n}</span>')
    st.markdown(f'<div class="mr-leyenda">{"".join(partes)}</div>', unsafe_allow_html=True)
