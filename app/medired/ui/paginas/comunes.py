"""Páginas para todos los roles: login, inicio (estado de conexiones) y laboratorio de seguridad."""
from __future__ import annotations

import time
from html import escape

import streamlit as st

from ...errores import MediRedError
from ...servicios import PRUEBAS, AuthService, SeguridadService
from ..comun import encabezado, fabrica, mostrar_error, servicio, sesion

NOMBRE_ROL = {"admin": "Administrador", "recepcion": "Recepción", "medico": "Médico"}


def pagina_login() -> None:
    izq, _, der = st.columns([5, 1, 4], vertical_alignment="center")
    with izq:
        st.markdown(
            '<div class="mr-login-marca">Medi<b>Red</b></div>'
            '<div class="mr-login-texto">Expediente clínico, agenda y red de referencias para '
            'una red de consultorios.</div>'
            '<div class="mr-roles">'
            '<div><b>Recepción</b>Registra pacientes, agenda citas y cobra.</div>'
            '<div><b>Médico</b>Atiende consultas, escribe la nota y refiere pacientes.</div>'
            '<div><b>Administración</b>Catálogos, usuarios, reportes, bitácora y respaldos.</div>'
            '</div>', unsafe_allow_html=True)
    col = der
    intentos = st.session_state.setdefault("intentos_login", 0)
    bloqueado_hasta = st.session_state.get("bloqueado_hasta", 0)
    with col, st.form("login", border=False):
        st.markdown("### Inicia sesión")
        usuario = st.text_input("Usuario", autocomplete="username")
        password = st.text_input("Contraseña", type="password", autocomplete="current-password")
        entrar = st.form_submit_button("Entrar", type="primary", use_container_width=True)
    if not entrar:
        return
    with col:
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


def _tarjeta_conexion(col, titulo: str, info: dict, filas: list[tuple[str, str]]) -> None:
    with col:
        clase = "ok" if info["ok"] else "error"
        if info["ok"]:
            cuerpo = "".join(f'<div class="dato">{escape(k)}: <b>{escape(str(v))}</b></div>' for k, v in filas)
        else:
            cuerpo = f'<div style="color:#A3271F">{escape(str(info["error"]))}</div>'
        st.markdown(f'<div class="mr-conexion {clase}"><h4>{titulo}</h4>{cuerpo}</div>',
                    unsafe_allow_html=True)


def pagina_inicio() -> None:
    s = sesion()
    nombre = next((t for t in (s.nombre or "").split() if not t.endswith(".")), s.username)
    encabezado(f"Hola, {nombre}",
               "Cada rol se conecta a las bases con su propio usuario de base de datos. "
               "Esto es lo que ve el servidor ahora mismo.", "ambas")
    with st.spinner("Comprobando ambas bases…"):
        estado = fabrica().salud(s)
    c1, c2 = st.columns(2, gap="large")
    pg, mg = estado["postgres"], estado["mongo"]
    _tarjeta_conexion(c1, "PostgreSQL", pg, [
        ("Usuario de base de datos", pg.get("usuario")),
        ("Servidor", pg.get("servidor") or "socket local"),
        ("Conexión cifrada (SSL)", "sí" if pg.get("ssl") else "no"),
        ("Versión", (pg.get("version") or "").split(",")[0]),
    ])
    _tarjeta_conexion(c2, "MongoDB", mg, [
        ("Usuario de base de datos", mg.get("usuario")),
        ("Replica set", mg.get("replica_set")),
        ("Conectado al primario", "sí" if mg.get("primario") else "no"),
        ("Conexión cifrada (TLS)", "sí" if mg.get("tls") else "no"),
    ])


def pagina_seguridad() -> None:
    s = sesion()
    encabezado(
        "Laboratorio de seguridad",
        "Ejecuta operaciones fijas con tu usuario de base de datos para ver qué permite y qué "
        "niega cada base. Las escrituras se revierten o no coinciden con ningún documento: "
        "ninguna prueba cambia datos.", "ambas")
    st.markdown(f"Estás probando como **{NOMBRE_ROL[s.rol]}**: PostgreSQL `app_{s.rol}` y "
                f"MongoDB `app_{s.rol}`. Repite con otro rol para comparar.")
    svc = servicio(SeguridadService)
    if st.button("Ejecutar todas las pruebas", type="primary", icon=":material/play_arrow:"):
        st.session_state["resultados_seguridad"] = [svc.ejecutar(p.clave) for p in PRUEBAS]
    resultados = st.session_state.get("resultados_seguridad", [])
    if resultados:
        si = sum(r.permitido for r in resultados)
        st.markdown(f"{si} permitidas y {len(resultados) - si} denegadas de {len(resultados)} pruebas.")
    for r in resultados:
        with st.container(border=True):
            veredicto = ('<span class="mr-veredicto si">Permitido</span>' if r.permitido
                         else '<span class="mr-veredicto no">Denegado</span>')
            st.markdown(f'<div class="mr-prueba">{veredicto}<span><b>{escape(r.prueba.motor)}</b>: '
                        f'{escape(r.prueba.descripcion)}</span></div>', unsafe_allow_html=True)
            st.code(r.prueba.sentencia, language="sql" if r.prueba.motor == "PostgreSQL" else "javascript")
            st.caption(r.mensaje)
