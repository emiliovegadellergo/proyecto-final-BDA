"""Punto de entrada de MediRed (Streamlit).

Local:      streamlit run app/streamlit_app.py
Streamlit Community Cloud: archivo principal = app/streamlit_app.py
"""
from __future__ import annotations

import sys
from functools import partial
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))

from medired.ui import tema  # noqa: E402
from medired.ui.comun import sesion  # noqa: E402
from medired.ui.paginas import admin, comunes, medico, recepcion  # noqa: E402

st.set_page_config(page_title="MediRed", page_icon=":material/stethoscope:", layout="wide")
tema.aplicar()


def cerrar_sesion() -> None:
    for k in list(st.session_state.keys()):
        if k not in ("intentos_login", "bloqueado_hasta"):
            del st.session_state[k]
    st.rerun()


def paginas_por_rol(rol: str) -> dict[str, list[st.Page]]:
    inicio = st.Page(comunes.pagina_inicio, title="Inicio", icon=":material/home:", url_path="inicio", default=True)
    seguridad = st.Page(comunes.pagina_seguridad, title="Laboratorio de seguridad", icon=":material/shield_lock:",
                        url_path="seguridad")
    salir = st.Page(cerrar_sesion, title="Cerrar sesión", icon=":material/logout:", url_path="salir")
    if rol == "recepcion":
        trabajo = [
            st.Page(recepcion.pagina_agendar, title="Agendar cita", icon=":material/event_available:", url_path="agendar"),
            st.Page(recepcion.pagina_agenda_dia, title="Agenda", icon=":material/calendar_month:", url_path="agenda"),
            st.Page(recepcion.pagina_pacientes, title="Pacientes", icon=":material/group:", url_path="pacientes"),
            st.Page(recepcion.pagina_cobros, title="Cobros", icon=":material/payments:", url_path="cobros"),
            st.Page(recepcion.pagina_referencias_recepcion, title="Referencias aceptadas", icon=":material/move_to_inbox:",
                    url_path="referencias"),
        ]
    elif rol == "medico":
        atender = st.Page(medico.pagina_atender, title="Atender consulta", icon=":material/stethoscope:", url_path="atender")
        trabajo = [
            st.Page(partial(medico.pagina_mi_agenda, atender), title="Mi agenda", icon=":material/calendar_month:",
                    url_path="mi-agenda"),
            atender,
            st.Page(medico.pagina_expedientes, title="Expedientes", icon=":material/folder_shared:", url_path="expedientes"),
            st.Page(medico.pagina_referencias, title="Referencias", icon=":material/forward_to_inbox:", url_path="referencias"),
            st.Page(medico.pagina_red, title="Mi red", icon=":material/hub:", url_path="red"),
        ]
    else:
        trabajo = [
            st.Page(admin.pagina_catalogos, title="Catálogos", icon=":material/local_hospital:", url_path="catalogos"),
            st.Page(admin.pagina_usuarios, title="Usuarios", icon=":material/manage_accounts:", url_path="usuarios"),
            st.Page(admin.pagina_reportes, title="Reportes", icon=":material/monitoring:", url_path="reportes"),
            st.Page(admin.pagina_bitacora, title="Bitácora", icon=":material/receipt_long:", url_path="bitacora"),
            st.Page(admin.pagina_respaldos, title="Respaldos", icon=":material/backup:", url_path="respaldos"),
        ]
    return {"": [inicio], "Trabajo": trabajo, "Sistema": [seguridad, salir]}


s = sesion()
if s is None:
    pg = st.navigation([st.Page(comunes.pagina_login, title="Iniciar sesión", icon=":material/login:")])
else:
    with st.sidebar:
        st.markdown(
            f'<div class="mr-marca">Medi<b>Red</b></div><div class="mr-quien">'
            f'<div class="nombre">{tema.e(s.nombre)}</div>'
            f'<div class="rol">{comunes.NOMBRE_ROL[s.rol]}</div>'
            f'<div class="rol">Usuario {tema.e(s.username)}</div></div>',
            unsafe_allow_html=True)
    pg = st.navigation(paginas_por_rol(s.rol))
pg.run()
