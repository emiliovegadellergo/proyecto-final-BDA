"""Páginas para todos los roles: login, inicio (estado de conexiones) y laboratorio de seguridad."""
from __future__ import annotations

import time

import streamlit as st

from ...errores import MediRedError
from ...servicios import PRUEBAS, AuthService, SeguridadService
from ..comun import encabezado, fabrica, mostrar_error, servicio, sesion

NOMBRE_ROL = {"admin": "Administrador", "recepcion": "Recepción", "medico": "Médico"}


def pagina_login() -> None:
    st.title("🩺 MediRed")
    st.caption("Expediente médico electrónico · Proyecto final de Bases de Datos Avanzadas")
    intentos = st.session_state.setdefault("intentos_login", 0)
    bloqueado_hasta = st.session_state.get("bloqueado_hasta", 0)
    col, _ = st.columns([2, 1])
    with col, st.form("login"):
        usuario = st.text_input("Usuario", autocomplete="username")
        password = st.text_input("Contraseña", type="password", autocomplete="current-password")
        entrar = st.form_submit_button("Entrar", type="primary", use_container_width=True)
    if not entrar:
        return
    if time.time() < bloqueado_hasta:
        st.error(f"Demasiados intentos. Espera {int(bloqueado_hasta - time.time())} s.")
        return
    try:
        with st.spinner("Validando credenciales en PostgreSQL…"):
            st.session_state["sesion"] = AuthService(fabrica()).iniciar_sesion(usuario, password)
        st.session_state["intentos_login"] = 0
        st.rerun()
    except MediRedError as e:
        st.session_state["intentos_login"] = intentos + 1
        if intentos + 1 >= fabrica().settings.max_intentos_login:
            st.session_state["bloqueado_hasta"] = time.time() + 60
            st.session_state["intentos_login"] = 0
        mostrar_error(e)


def pagina_inicio() -> None:
    s = sesion()
    encabezado(f"Hola, {s.nombre}", f"Rol: {NOMBRE_ROL[s.rol]} · usuario {s.username}")
    st.subheader("Conexiones de esta sesión")
    st.caption(
        "Cada rol se conecta a las bases con su propio usuario de base de datos; "
        "esto es lo que ve el servidor en este momento."
    )
    with st.spinner("Comprobando ambas bases…"):
        estado = fabrica().salud(s)
    c1, c2 = st.columns(2)
    with c1:
        pg = estado["postgres"]
        st.markdown("#### 🐘 PostgreSQL")
        if pg["ok"]:
            st.success(f"Conectado como **{pg['usuario']}**")
            st.write(f"Servidor: `{pg.get('servidor') or 'socket local'}` · SSL: "
                     f"**{'sí' if pg.get('ssl') else 'no'}**")
            st.caption(pg["version"].split(",")[0])
        else:
            st.error(pg["error"])
    with c2:
        mg = estado["mongo"]
        st.markdown("#### 🍃 MongoDB")
        if mg["ok"]:
            st.success(f"Conectado como **{mg['usuario']}**")
            st.write(f"Replica set: `{mg['replica_set']}` · primario: **{mg['primario']}** · "
                     f"TLS: **{'sí' if mg['tls'] else 'no'}**")
        else:
            st.error(mg["error"])


def pagina_seguridad() -> None:
    s = sesion()
    encabezado(
        "🔐 Laboratorio de seguridad",
        "Ejecuta operaciones fijas con TU usuario de base de datos para ver qué permite y qué "
        "niega cada base. Las escrituras se revierten o no coinciden con ningún documento: "
        "ninguna prueba cambia datos.",
    )
    st.info(f"Estás probando como **{NOMBRE_ROL[s.rol]}** → PostgreSQL `app_{s.rol}` y "
            f"MongoDB `app_{s.rol}`. Repite con otro rol para comparar.")
    svc = servicio(SeguridadService)
    if st.button("Ejecutar todas las pruebas", type="primary"):
        st.session_state["resultados_seguridad"] = [svc.ejecutar(p.clave) for p in PRUEBAS]
    for r in st.session_state.get("resultados_seguridad", []):
        with st.container(border=True):
            icono = "🟢 PERMITIDO" if r.permitido else "🔴 DENEGADO"
            st.markdown(f"**{icono}** · {r.prueba.motor} · {r.prueba.descripcion}")
            st.code(r.prueba.sentencia, language="sql" if r.prueba.motor == "PostgreSQL" else "javascript")
            st.caption(r.mensaje)
