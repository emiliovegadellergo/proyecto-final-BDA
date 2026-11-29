"""Páginas del Administrador: catálogos, usuarios, reportes, bitácora y respaldos."""
from __future__ import annotations

from datetime import date, time, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from ...modelos import ROLES, Medico
from ...servicios import CatalogoService, ReporteService, RespaldoService, UsuarioService
from .. import tema
from ..calendario import horario_semanal
from ..comun import encabezado, intentar, servicio, tabla

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def pagina_catalogos() -> None:
    encabezado("Catálogos", "Médicos, hospitales, consultorios, especialidades y horarios viven en "
                            "PostgreSQL. Cada médico nuevo se copia también a la red de MongoDB.", "ambas")
    svc = servicio(CatalogoService)
    t_med, t_hor, t_hosp, t_esp = st.tabs(["Médicos", "Horarios", "Hospitales y consultorios",
                                           "Especialidades"])
    especialidades = intentar(svc.especialidades) or []
    hospitales = intentar(svc.hospitales) or []
    with t_med:
        tabla(intentar(svc.medicos, solo_activos=False) or [],
              {"id_medico": "ID", "cedula_profesional": "Cédula", "nombre_completo": "Nombre",
               "especialidades": "Especialidades", "email": "Email", "activo": "Activo"})
        with st.form("nuevo_medico", clear_on_submit=True):
            st.markdown("**Alta de médico**")
            c1, c2 = st.columns(2)
            ced = c1.text_input("Cédula profesional")
            email = c2.text_input("Email")
            nom = c1.text_input("Nombre(s)")
            ape = c2.text_input("Apellidos")
            tel = c1.text_input("Teléfono")
            esps = c2.multiselect("Especialidades", especialidades, format_func=lambda e: e["nombre"],
                                  placeholder="Elige una o más")
            if st.form_submit_button("Dar de alta", type="primary"):
                m = Medico(ced, nom, ape, email, tel or None, True, [e["id_especialidad"] for e in esps])
                idm = intentar(svc.crear_medico, m)
                if idm:
                    st.success(f"Médico {idm} creado en PostgreSQL y en la red de MongoDB.")
    with t_hor:
        medicos = intentar(svc.medicos) or []
        med = st.selectbox("Médico", medicos, format_func=lambda m: m["nombre_completo"], index=None,
                           placeholder="Elige un médico")
        if med:
            horarios = intentar(svc.horarios, med["id_medico"]) or []
            if horarios:
                horario_semanal(horarios, f"horario_{med['id_medico']}")
            else:
                st.info("Este médico aún no tiene horario de atención. Agrégalo abajo.")
            tabla([{**h, "dia": DIAS[h["dia_semana"] - 1], "hora_inicio": f"{h['hora_inicio']:%H:%M}",
                    "hora_fin": f"{h['hora_fin']:%H:%M}"} for h in horarios],
                  {"id_horario": "ID", "dia": "Día", "hora_inicio": "Inicio", "hora_fin": "Fin",
                   "hospital": "Hospital", "consultorio": "Consultorio"})
            consultorios = intentar(svc.consultorios) or []
            with st.form("nuevo_horario"):
                c1, c2, c3, c4 = st.columns(4)
                cons = c1.selectbox("Consultorio", consultorios,
                                    format_func=lambda c: f"{c['hospital']} · {c['numero']}")
                dia = c2.selectbox("Día", range(1, 8), format_func=lambda d: DIAS[d - 1])
                ini = c3.time_input("Inicio", time(9, 0), step=1800)
                fin = c4.time_input("Fin", time(14, 0), step=1800)
                if st.form_submit_button("Agregar horario"):
                    if intentar(svc.crear_horario, med["id_medico"], cons["id_consultorio"], dia, ini, fin):
                        st.success("Horario agregado.")
                        st.rerun()
            if horarios:
                h = st.selectbox("Eliminar horario", horarios, index=None, placeholder="Elige un horario",
                                 format_func=lambda h: f"{DIAS[h['dia_semana'] - 1]} {h['hora_inicio']}–"
                                                       f"{h['hora_fin']} · {h['hospital']}")
                if h and st.button("Eliminar"):
                    intentar(svc.eliminar_horario, h["id_horario"], med["id_medico"])
                    st.rerun()
    with t_hosp:
        tabla(hospitales, {"id_hospital": "ID", "nombre": "Hospital", "ciudad": "Ciudad",
                           "direccion": "Dirección", "telefono": "Teléfono"})
        with st.form("nuevo_hospital", clear_on_submit=True):
            c1, c2 = st.columns(2)
            nombre = c1.text_input("Nombre del hospital")
            ciudad = c2.text_input("Ciudad")
            direccion = c1.text_input("Dirección")
            tel = c2.text_input("Teléfono")
            if st.form_submit_button("Agregar hospital") and intentar(svc.crear_hospital, nombre, direccion,
                                                                     ciudad, tel or None):
                st.success("Hospital agregado.")
        tabla(intentar(svc.consultorios) or [], {"id_consultorio": "ID", "hospital": "Hospital",
                                                 "numero": "Número", "piso": "Piso"})
        with st.form("nuevo_consultorio", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            hosp = c1.selectbox("Hospital", hospitales, format_func=lambda h: h["nombre"])
            num = c2.text_input("Número")
            piso = c3.number_input("Piso", 0, 50, 1)
            if st.form_submit_button("Agregar consultorio") and hosp and intentar(
                    svc.crear_consultorio, hosp["id_hospital"], num, int(piso)):
                st.success("Consultorio agregado.")
    with t_esp:
        tabla(especialidades, {"id_especialidad": "ID", "nombre": "Especialidad"})
        with st.form("nueva_esp", clear_on_submit=True):
            nombre = st.text_input("Nueva especialidad")
            if st.form_submit_button("Agregar") and intentar(svc.crear_especialidad, nombre):
                st.success("Especialidad agregada.")


def pagina_usuarios() -> None:
    encabezado("Usuarios de la aplicación",
               "Las contraseñas se guardan con bcrypt (pgcrypto) dentro de PostgreSQL; ni la app ni "
               "el administrador pueden leerlas.", "pg")
    svc = servicio(UsuarioService)
    catalogo = servicio(CatalogoService)
    usuarios = intentar(svc.listar) or []
    tabla(usuarios, {"id_usuario": "ID", "username": "Usuario", "rol": "Rol", "medico": "Médico",
                     "activo": "Activo"})
    with st.form("nuevo_usuario", clear_on_submit=True):
        st.markdown("**Nuevo usuario**")
        c1, c2 = st.columns(2)
        username = c1.text_input("Usuario")
        password = c2.text_input("Contraseña (mín. 8)", type="password")
        rol = c1.selectbox("Rol", ROLES)
        medicos = intentar(catalogo.medicos) or []
        med = c2.selectbox("Médico (si el rol es médico)", medicos, index=None, placeholder="Ninguno",
                           format_func=lambda m: m["nombre_completo"])
        if st.form_submit_button("Crear", type="primary"):
            idu = intentar(svc.crear, username, password, rol, med["id_medico"] if med else None)
            if idu:
                st.success(f"Usuario {idu} creado.")
    if usuarios:
        u = st.selectbox("Activar / desactivar", usuarios, index=None, placeholder="Elige un usuario",
                         format_func=lambda u: f"{u['username']} ({'activo' if u['activo'] else 'inactivo'})")
        if u and st.button("Desactivar" if u["activo"] else "Activar"):
            intentar(svc.cambiar_activo, u["id_usuario"], not u["activo"])
            st.rerun()


def pagina_reportes() -> None:
    encabezado("Reportes", "Ingresos y citas salen de PostgreSQL en una transacción SERIALIZABLE READ ONLY; "
                           "los diagnósticos, de una vista agregada de MongoDB sin datos personales.", "ambas")
    svc = servicio(ReporteService)
    c1, c2 = st.columns(2)
    desde = c1.date_input("Desde", date.today() - timedelta(days=30), format="DD/MM/YYYY")
    hasta = c2.date_input("Hasta", date.today(), format="DD/MM/YYYY")
    ingresos = intentar(svc.ingresos, desde, hasta) or []
    st.subheader("Ingresos por día")
    if ingresos:
        df = pd.DataFrame(ingresos)
        df["total"] = df["total"].astype(float)
        m1, m2 = st.columns(2)
        m1.metric("Total del periodo", f"${df['total'].sum():,.2f}")
        m2.metric("Cobros", int(df["num_cobros"].sum()))
        df["fecha"] = pd.to_datetime(df["fecha"])
        st.altair_chart(
            alt.Chart(df).mark_bar(color=tema.AZUL, cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
                x=alt.X("yearmonthdate(fecha):O", title=None,
                        axis=alt.Axis(labelExpr="timeFormat(datum.value, '%d/%m')", labelAngle=0)),
                y=alt.Y("total:Q", title="MXN", axis=alt.Axis(format="$,.0f")),
                tooltip=[alt.Tooltip("fecha:T", title="Día", format="%d/%m/%Y"),
                         alt.Tooltip("total:Q", title="Total", format="$,.2f"),
                         alt.Tooltip("num_cobros:Q", title="Cobros")],
            ).properties(height=280),
            use_container_width=True)
    else:
        st.info("Sin cobros en el periodo.")
    st.subheader("Citas por especialidad")
    tabla(intentar(svc.citas_por_especialidad, desde, hasta) or [],
          {"especialidad": "Especialidad", "total": "Total", "atendidas": "Atendidas",
           "canceladas": "Canceladas", "no_asistio": "No asistió"})
    st.subheader("Pacientes por diagnóstico (MongoDB)")
    texto = st.text_input("Filtrar por CIE-10 o descripción")
    tabla(intentar(svc.pacientes_por_diagnostico, texto or None) or [],
          {"cie10": "CIE-10", "descripcion": "Diagnóstico", "pacientes": "Pacientes",
           "consultas": "Consultas"})


def pagina_bitacora() -> None:
    encabezado("Bitácora de auditoría", "Colección auditoria en MongoDB: solo admite inserciones; nadie "
                                       "puede editarla ni borrarla (RN-10).", "mongo")
    svc = servicio(ReporteService)
    c1, c2, c3 = st.columns(3)
    pid = c1.number_input("ID paciente", min_value=0, value=0, help="0 = todos")
    usuario = c2.text_input("Usuario")
    accion = c3.selectbox("Acción", ["", "leer", "crear", "modificar", "referir", "aceptar", "rechazar"],
                          format_func=lambda a: a or "Todas")
    filas = intentar(svc.bitacora, pid or None, usuario or None, accion or None) or []
    tabla(filas, {"ts": "Fecha", "usuario": "Usuario", "rol": "Rol", "accion": "Acción",
                  "coleccion": "Colección", "paciente_id": "Paciente", "detalle": "Detalle"})


def pagina_respaldos() -> None:
    encabezado("Respaldos", "pg_dump -Fc y mongodump --oplog --gzip, cada noche y bajo demanda, con copia "
                            "fuera del servidor (rclone).", "ambas")
    svc = servicio(RespaldoService)
    c1, c2 = st.columns([1, 3])
    if c1.button("Respaldar ahora", type="primary"):
        ids = intentar(svc.solicitar)
        if ids:
            st.success(f"Solicitud registrada ({len(ids)} respaldos). El servicio de respaldo la "
                       "toma en menos de 30 s.")
    if c2.button("Actualizar"):
        st.rerun()
    tabla(intentar(svc.historial) or [],
          {"id_respaldo": "ID", "motor": "Motor", "tipo": "Tipo", "estado": "Estado", "inicio": "Inicio",
           "fin": "Fin", "archivo": "Archivo", "tamano_bytes": "Bytes", "ejecutado_por": "Por",
           "detalle": "Detalle"})
    st.caption("La restauración se ejecuta en el servidor con infra/backup/restore.sh "
               "(ver manual de usuario).")
