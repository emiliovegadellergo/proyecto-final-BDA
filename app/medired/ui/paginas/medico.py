"""Páginas del Médico: agenda, atender consulta, expedientes, red y referencias."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from ...errores import MediRedError
from ...modelos import SIGNOS_VITALES, TIPOS_ESTUDIO, URGENCIAS, Diagnostico, NotaConsulta
from ...servicios import (AgendaService, CatalogoService, ConsultaService, PacienteService, RedService,
                          ReferenciaService)
from .. import tema
from ..calendario import calendario, controles, ficha
from .. import grafo as grafo_ui
from ..comun import encabezado, hora_local, intentar, modo_demo, mostrar_error, servicio, tabla
from .recepcion import COLS_AGENDA, _tabla_seleccionable

ETIQUETA_SIGNO = {k: v[0] for k, v in SIGNOS_VITALES.items()}


def _banner_pendientes(svc: ConsultaService) -> None:
    """Reintento automático de la sincronización Mongo → PostgreSQL."""
    ok, siguen = svc.sincronizar_pendientes()
    if ok:
        st.toast(f"{ok} consulta(s) sincronizada(s) con PostgreSQL.")
    if siguen:
        c1, c2 = st.columns([4, 1])
        c1.warning(f"{siguen} consulta(s) guardadas en MongoDB siguen 'pendiente_sincronizar'.")
        if c2.button("Reintentar"):
            st.rerun()


def _acciones_mi_cita(agenda: AgendaService, sel: dict, pagina_atender) -> None:
    ficha(sel, [sel.get("especialidad", ""), f"{sel.get('hospital', '')}, consultorio {sel.get('consultorio', '')}"])
    if sel["estado"] in ("agendada", "confirmada"):
        if st.button("Atender consulta", icon=":material/stethoscope:", type="primary",
                     use_container_width=True, key="mi_atender"):
            st.session_state["cita_atender"] = sel["id_cita"]
            st.session_state.pop("ctx_consulta", None)
            st.switch_page(pagina_atender)
        if st.button("No asistió", icon=":material/person_off:", use_container_width=True, key="mi_noasistio"):
            cita = agenda.obtener(sel["id_cita"])
            if intentar(agenda.cambiar_estado, cita["id_cita"], cita["version"], "no_asistio"):
                st.rerun()
    elif sel["estado"] == "atendida":
        if st.button("Ver nota", icon=":material/description:", use_container_width=True, key="mi_vernota"):
            st.session_state["cita_atender"] = sel["id_cita"]
            st.session_state.pop("ctx_consulta", None)
            st.switch_page(pagina_atender)


def pagina_mi_agenda(pagina_atender) -> None:
    encabezado("Mi agenda", "La seguridad por fila (RLS) de PostgreSQL solo te deja ver tus propias citas, "
                            "aunque la consulta no filtre por médico.", "pg")
    consulta = servicio(ConsultaService)
    agenda = servicio(AgendaService)
    intentar(_banner_pendientes, consulta)
    clave = "cal_medico"
    r = controles(clave, "Semana")
    filas = intentar(agenda.agenda, r.desde, dias=r.dias) or []
    if r.vista == "Lista":
        calendario(filas, r, clave, lambda f: f["paciente"])
        sel = _tabla_seleccionable(filas, {k: v for k, v in COLS_AGENDA.items() if k != "medico"},
                                   "mi_agenda")
        if sel:
            st.divider()
            _acciones_mi_cita(agenda, sel, pagina_atender)
        return
    cal, panel = st.columns([3, 1.15], gap="medium")
    with cal:
        sel = calendario(filas, r, clave, lambda f: f["paciente"])
    with panel:
        if sel:
            _acciones_mi_cita(agenda, sel, pagina_atender)
        elif filas:
            st.markdown("Elige una cita en el calendario para atenderla o ver su nota.")
        else:
            st.markdown("No tienes citas en este periodo.")


def _form_nota(clave: str, previa: dict | None = None) -> tuple[NotaConsulta | None, dict]:
    """Formulario SOAP. Devuelve (nota, opciones_demo) al enviar."""
    previa = previa or {}
    nota_prev = previa.get("nota", {})
    with st.form(clave):
        st.markdown("**Signos vitales**")
        cols = st.columns(4)
        sv_prev = previa.get("signos_vitales", {})
        signos = {}
        for i, (k, (etq, minimo, maximo)) in enumerate(SIGNOS_VITALES.items()):
            signos[k] = cols[i % 4].number_input(etq, min_value=float(minimo), max_value=float(maximo),
                                                 value=sv_prev.get(k), step=1.0 if maximo > 50 else 0.1,
                                                 key=f"{clave}_{k}")
        st.markdown("**Nota (SOAP)** · las cuatro secciones son obligatorias")
        c1, c2 = st.columns(2)
        subj = c1.text_area("Subjetivo", nota_prev.get("subjetivo", ""), height=100)
        obj = c2.text_area("Objetivo", nota_prev.get("objetivo", ""), height=100)
        anal = c1.text_area("Análisis", nota_prev.get("analisis", ""), height=100)
        plan = c2.text_area("Plan", nota_prev.get("plan", ""), height=100)
        st.markdown("**Diagnósticos (CIE-10)**")
        dx = st.data_editor(pd.DataFrame(previa.get("diagnosticos") or [{"cie10": "", "descripcion": ""}]),
                            num_rows="dynamic", use_container_width=True, key=f"{clave}_dx",
                            column_config={"cie10": "CIE-10 (p. ej. I10)", "descripcion": "Descripción"})
        st.markdown("**Receta**")
        rx_cols = ["medicamento", "dosis", "frecuencia", "duracion"]
        rx = st.data_editor(
            pd.DataFrame(previa.get("receta") or [dict.fromkeys(rx_cols, "")], columns=rx_cols),
            num_rows="dynamic", use_container_width=True, key=f"{clave}_rx",
            column_config={"medicamento": "Medicamento", "dosis": "Dosis", "frecuencia": "Frecuencia",
                           "duracion": "Duración"})
        st.markdown("**Estudios solicitados**")
        es = st.data_editor(
            pd.DataFrame(previa.get("estudios") or [{"tipo": "laboratorio", "nombre": ""}], columns=["tipo", "nombre"]),
            num_rows="dynamic", use_container_width=True, key=f"{clave}_es",
            column_config={"tipo": st.column_config.SelectboxColumn("Tipo", options=list(TIPOS_ESTUDIO)),
                           "nombre": "Estudio"})
        st.markdown("**Campos de la especialidad** (flexibles: solo existen en MongoDB)")
        ce_prev = previa.get("campos_especialidad") or {"": ""}
        ce = st.data_editor(pd.DataFrame([{"campo": k, "valor": str(v)} for k, v in ce_prev.items()]),
                            num_rows="dynamic", use_container_width=True, key=f"{clave}_ce",
                            column_config={"campo": "Campo (p. ej. fraccion_eyeccion)", "valor": "Valor"})
        demo = {"mongo": False, "pg": False}
        if modo_demo() and not previa:
            d1, d2 = st.columns(2)
            demo["mongo"] = d1.checkbox("Demo: simular falla en MongoDB (rollback total)", key=f"{clave}_fm")
            demo["pg"] = d2.checkbox("Demo: simular falla en PostgreSQL (queda pendiente)", key=f"{clave}_fp")
        enviado = st.form_submit_button("Guardar nota", type="primary")
    if not enviado:
        return None, demo
    nota = NotaConsulta(
        subjetivo=subj, objetivo=obj, analisis=anal, plan=plan,
        signos_vitales={k: v for k, v in signos.items() if v is not None},
        diagnosticos=[Diagnostico(str(r.cie10 or ""), str(r.descripcion or ""))
                      for r in dx.itertuples() if str(r.cie10 or "").strip()],
        receta=[{k: str(v) for k, v in r.items() if v} for r in rx.to_dict("records")
                if str(r.get("medicamento") or "").strip()],
        estudios=[{"tipo": r["tipo"], "nombre": str(r["nombre"] or "")} for r in es.to_dict("records")
                  if str(r.get("nombre") or "").strip()],
        campos_especialidad={str(r["campo"]).strip(): _numero_o_texto(r["valor"])
                             for r in ce.to_dict("records") if str(r.get("campo") or "").strip()},
    )
    return nota, demo


def _numero_o_texto(valor):
    try:
        return float(valor) if "." in str(valor) else int(valor)
    except (TypeError, ValueError):
        return valor


def _mostrar_consulta(c: dict, editable: bool, svc: ConsultaService) -> None:
    titulo = f"{hora_local(c['fecha'], '%d/%m/%Y')} · {c.get('especialidad', '')} · " \
             f"{', '.join(d['cie10'] for d in c.get('diagnosticos', []))}"
    if c.get("estado") == "reemplazada":
        titulo = "~~" + titulo + "~~ (reemplazada)"
    with st.expander(titulo):
        n = c.get("nota", {})
        st.markdown(f"**S:** {n.get('subjetivo', '')}  \n**O:** {n.get('objetivo', '')}  \n"
                    f"**A:** {n.get('analisis', '')}  \n**P:** {n.get('plan', '')}")
        if c.get("signos_vitales"):
            st.caption(" · ".join(f"{ETIQUETA_SIGNO.get(k, k)}: {v:g}" for k, v in c["signos_vitales"].items()))
        if c.get("estudios"):
            st.caption("Estudios: " + ", ".join(f"{e['nombre']} ({e['tipo']})" for e in c["estudios"]))
        if c.get("receta"):
            tabla(c["receta"])
        if c.get("campos_especialidad"):
            st.json(c["campos_especialidad"], expanded=False)
        st.caption(f"Estado: {c.get('estado')} · versión {c.get('version')} · médico {c.get('medico_id')}"
                   + (f" · corrige a {c['reemplaza_a']}" if c.get("reemplaza_a") else ""))
        if editable and c.get("estado") != "reemplazada":
            if st.button("Corregir nota (RN-11)", key=f"corr_{c['_id']}"):
                st.session_state["corrigiendo"] = c  # foto con la versión leída ahora


def _corrector(svc: ConsultaService) -> None:
    c = st.session_state.get("corrigiendo")
    if not c:
        return
    st.subheader("Corregir nota")
    st.caption(f"Se creará una versión nueva; la original queda como 'reemplazada'. "
               f"Versión leída: {c['version']}.")
    nota, _ = _form_nota(f"corr_form_{c['_id']}", c)
    if nota:
        try:
            nuevo = svc.corregir(c["_id"], c["version"], nota)
            st.session_state.pop("corrigiendo", None)
            st.success(f"Corrección guardada como {nuevo}.")
        except MediRedError as e:
            mostrar_error(e)
    if st.button("Cancelar corrección"):
        st.session_state.pop("corrigiendo", None)
        st.rerun()


ANTECEDENTES = {  # sección: columnas del $jsonSchema (la primera es obligatoria)
    "alergias": ["sustancia", "reaccion", "severidad"],
    "cronicas": ["cie10", "descripcion"],
    "quirurgicos": ["procedimiento"],
    "familiares": ["parentesco", "padecimiento"],
}
TIPOS_SANGRE = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]


def _antecedentes(svc: ConsultaService, exp: dict, clave_version: tuple[str, str]) -> None:
    """Edición de antecedentes con control optimista (la versión es la leída al abrir)."""
    ant = exp.get("antecedentes", {})
    ctx_key, campo = clave_version
    version = st.session_state[ctx_key][campo]
    with st.expander(f"Antecedentes · versión del expediente {version}"):
        with st.form(f"ant_{exp['_id']}"):
            tablas = {}
            for seccion, columnas in ANTECEDENTES.items():
                st.markdown(f"**{seccion.capitalize()}**")
                filas = [{c: x.get(c) for c in columnas} for x in ant.get(seccion, [])]
                config = {}
                if seccion == "alergias":
                    config["severidad"] = st.column_config.SelectboxColumn(
                        "severidad", options=["leve", "moderada", "grave"])
                tablas[seccion] = st.data_editor(pd.DataFrame(filas, columns=columnas), num_rows="dynamic",
                                                 use_container_width=True, key=f"ant_{seccion}_{exp['_id']}",
                                                 column_config=config)
            actual = exp.get("datos_generales", {}).get("tipo_sangre") or ""
            sangre = st.selectbox("Tipo de sangre", TIPOS_SANGRE, index=TIPOS_SANGRE.index(actual))
            if st.form_submit_button("Guardar antecedentes"):
                nuevos = {}
                for seccion, columnas in ANTECEDENTES.items():
                    registros = []
                    for r in tablas[seccion].to_dict("records"):
                        r = {k: str(v).strip().upper() if k == "cie10" else str(v).strip()
                             for k, v in r.items() if v is not None and str(v).strip() and str(v) != "nan"}
                        if r.get(columnas[0]):
                            registros.append(r)
                    nuevos[seccion] = registros
                try:
                    nueva = svc.actualizar_antecedentes(exp["paciente_id"], exp["_id"], version,
                                                        nuevos, sangre or None)
                    st.session_state[ctx_key][campo] = nueva
                    st.success(f"Guardado. Versión {nueva}.")
                except MediRedError as e:
                    mostrar_error(e)


def pagina_atender() -> None:
    encabezado("Atender consulta",
               "La nota y la bitácora se guardan en una transacción de MongoDB; luego la cita pasa a "
               "'atendida' en PostgreSQL.", "ambas")
    svc = servicio(ConsultaService)
    agenda = servicio(AgendaService)
    id_cita = st.session_state.get("cita_atender")
    if not id_cita:
        hoy = [c for c in (intentar(agenda.agenda, date.today()) or [])
               if c["estado"] in ("agendada", "confirmada")]
        if not hoy:
            st.info("No tienes citas pendientes hoy. Elige una desde «Mi agenda».")
            return
        c = st.selectbox("Cita", hoy, format_func=lambda c: f"{hora_local(c['inicio'], '%H:%M')} · {c['paciente']}")
        if not st.button("Abrir", type="primary"):
            return
        id_cita = st.session_state["cita_atender"] = c["id_cita"]

    ctx = st.session_state.get("ctx_consulta")
    if not ctx or ctx["cita"]["id_cita"] != id_cita:
        ctx = intentar(svc.abrir_cita, id_cita)
        if not ctx:
            return
        ctx["version_exp"] = ctx["expediente"]["version"]
        st.session_state["ctx_consulta"] = ctx
    cita, pac, exp = ctx["cita"], ctx["paciente"], ctx["expediente"]

    edad = (date.today() - pac["fecha_nacimiento"]).days // 365
    dg = exp.get("datos_generales", {})
    ant = exp.get("antecedentes", {})
    datos = [f"{edad} años", "Mujer" if pac["sexo"] == "F" else "Hombre", f"CURP {pac['curp']}"]
    if dg.get("tipo_sangre"):
        datos.append(f"Sangre {dg['tipo_sangre']}")
    st.markdown(
        f'<div class="mr-paciente"><div class="nombre">{tema.e(pac["nombre"])} {tema.e(pac["apellidos"])}</div>'
        f'<div class="datos">{"".join(f"<span>{tema.e(d)}</span>" for d in datos)}</div>'
        f'<div class="cita">Cita {cita["id_cita"]}, {tema.e(hora_local(cita["inicio"]))}, '
        f'{tema.e(cita["especialidad"])}, {tema.e(cita["hospital"])}</div></div>',
        unsafe_allow_html=True)
    if ant.get("alergias"):
        st.error("**Alergias:** " + ", ".join(a.get("sustancia", "") + (f" ({a['severidad']})" if a.get("severidad") else "")
                                              for a in ant["alergias"]), icon=":material/warning:")
    _antecedentes(svc, exp, ("ctx_consulta", "version_exp"))

    if st.toggle(f"Ver historial ({len(ctx['historial'])} consultas)"):
        for c in ctx["historial"]:
            _mostrar_consulta(c, c["medico_id"] == svc.sesion.id_medico, svc)
    _corrector(svc)

    actual = ctx.get("consulta_actual")
    if actual or cita["estado"] == "atendida":
        st.success("Esta cita ya tiene nota registrada.")
        if actual:
            _mostrar_consulta(actual, True, svc)
        if st.button("Cerrar"):
            st.session_state.pop("cita_atender", None)
            st.session_state.pop("ctx_consulta", None)
            st.rerun()
        return

    st.divider()
    nota, demo = _form_nota(f"nota_{id_cita}")
    if nota:
        try:
            with st.spinner("Guardando en MongoDB y PostgreSQL…"):
                r = svc.registrar(id_cita, nota, st.session_state["ctx_consulta"]["version_exp"],
                                  demo["mongo"], demo["pg"])
            if r.sincronizada:
                st.success(f"Consulta guardada ({r.consulta_id}) y cita marcada como atendida.")
            else:
                st.warning(r.aviso)
            st.session_state.pop("ctx_consulta", None)
            st.session_state.pop("cita_atender", None)
        except MediRedError as e:
            mostrar_error(e)


def pagina_expedientes() -> None:
    encabezado("Expedientes",
               "Solo puedes abrir expedientes de pacientes que atendiste o que te refirieron (RN-07). "
               "Cada apertura queda en la bitácora.", "mongo")
    svc = servicio(ConsultaService)
    pacientes = servicio(PacienteService)
    tab_mios, tab_buscar = st.tabs(["Mis pacientes", "Buscar otro paciente"])
    elegido = None
    with tab_mios:
        mios = intentar(svc.mis_pacientes) or []
        if mios:
            elegido = st.selectbox("Paciente", mios, index=None, key="exp_mios", placeholder="Elige un paciente",
                                   format_func=lambda d: f"{d['nombre_paciente']} (ID {d['paciente_id']})")
            elegido = elegido["paciente_id"] if elegido else None
        else:
            st.info("Aún no tienes pacientes con acceso.")
    with tab_buscar:
        texto = st.text_input("CURP o apellidos", key="exp_buscar")
        if texto:
            ops = intentar(pacientes.buscar, texto) or []
            p = st.selectbox("Resultado", ops, index=None, key="exp_res", placeholder="Elige un paciente",
                             format_func=lambda p: f"{p['apellidos']}, {p['nombre']} · {p['curp']}")
            if p and st.button("Abrir expediente"):
                elegido = p["id_paciente"]
    if not elegido:
        return
    datos = intentar(svc.expediente, elegido)
    if not datos:
        return
    exp = datos["expediente"]
    st.subheader(exp.get("nombre_paciente", ""))
    st.json({"datos_generales": exp.get("datos_generales"), "antecedentes": exp.get("antecedentes"),
             "acceso": exp.get("acceso"), "version": exp.get("version")}, expanded=False)
    ver_todas = st.toggle("Incluir notas reemplazadas (RN-11)")
    historial = intentar(svc.historial_completo, elegido) if ver_todas else datos["historial"]
    for c in historial or []:
        _mostrar_consulta(c, c["medico_id"] == svc.sesion.id_medico, svc)
    _corrector(svc)


def _red_grafo(red: RedService, niveles: int, esp: str | None, hospital_id: int | None) -> None:
    g = intentar(red.mi_grafo, niveles)
    if not g or len(g["nodos"]) <= 1:
        st.info("Aún no tienes contactos en tu red. Agrega uno en la pestaña Conectar.")
        return

    def coincide(m: dict) -> bool:
        return ((not esp or esp in (m.get("especialidades") or []))
                and (hospital_id is None
                     or any(u.get("hospital_id") == hospital_id for u in m.get("ubicaciones") or [])))

    filtrando = bool(esp or hospital_id is not None)
    por_nivel: dict[int, int] = {}
    for m in g["nodos"]:
        if m["nivel"] > 0 and (not filtrando or coincide(m)):
            por_nivel[m["nivel"]] = por_nivel.get(m["nivel"], 0) + 1
    cols = st.columns(niveles + 1)
    cols[0].metric("Coinciden" if filtrando else "Médicos en tu red", sum(por_nivel.values()))
    for n in range(1, niveles + 1):
        cols[n].metric(grafo_ui.NOMBRE_NIVEL[n], por_nivel.get(n, 0))
    c1, c2 = st.columns([3, 1])
    with c1:
        grafo_ui.leyenda(niveles)
    anillos = c2.toggle("Anillos por grado", value=True,
                        help="Apagado, los nodos se acomodan solos con simulación de fuerzas.")
    elegido = grafo_ui.dibujar(g, coincide if filtrando else None, anillos)
    st.caption("Arrastra para mover, usa la rueda para acercar y haz clic en un médico para ver su ficha "
               "y cómo llegas a él.")
    nodos = {m["_id"]: m for m in g["nodos"]}
    if elegido in nodos and nodos[elegido]["nivel"] > 0:
        m = nodos[elegido]
        camino = grafo_ui.ruta(g, red.sesion.id_medico, elegido)
        with st.container(border=True):
            st.markdown(f"**{m['nombre']}** · {grafo_ui.NOMBRE_NIVEL[min(m['nivel'], 4)]}")
            st.write(", ".join(m.get("especialidades") or []) or "Sin especialidad registrada")
            hosp = grafo_ui.hospitales(m)
            if hosp:
                st.write("Atiende en: " + ", ".join(hosp))
            if len(camino) > 1:
                st.caption("Ruta: " + " → ".join("Tú" if i == 0 else nodos[x]["nombre"]
                                                  for i, x in enumerate(camino)))


def pagina_red() -> None:
    encabezado("Mi red de médicos", "Tus contactos y los contactos de tus contactos, con $graphLookup sobre la "
                                    "colección medicos_red.", "mongo")
    red = servicio(RedService)
    catalogo = servicio(CatalogoService)
    especialidades = intentar(red.especialidades) or []
    hospitales = intentar(catalogo.hospitales) or []
    tab_red, tab_buscar, tab_conectar = st.tabs(["Mi red", "Buscar especialista", "Conectar"])
    with tab_red:
        c1, c2, c3 = st.columns(3)
        niveles = c1.slider("Niveles", 1, 4, 2)
        esp = c2.selectbox("Especialidad", especialidades, index=None, placeholder="Todas")
        hosp = c3.selectbox("Hospital", hospitales, index=None, placeholder="Todos",
                            format_func=lambda h: h["nombre"])
        vista = st.radio("Vista", ["Grafo", "Tabla"], horizontal=True, label_visibility="collapsed")
        if vista == "Grafo":
            _red_grafo(red, niveles, esp, hosp["id_hospital"] if hosp else None)
        else:
            filas = intentar(red.mi_red, niveles, esp, hosp["id_hospital"] if hosp else None) or []
            tabla([{"nivel": f["nivel"], "nombre": f["nombre"], "especialidades": ", ".join(f["especialidades"]),
                    "ubicaciones": "; ".join(f"{u['hospital']} {u.get('consultorio', '')} "
                                             f"({', '.join(u.get('dias', []))})" for u in f.get("ubicaciones", []))}
                   for f in filas], {"nivel": "Nivel", "nombre": "Médico", "especialidades": "Especialidades",
                                     "ubicaciones": "Dónde atiende"})
            st.caption("Nivel 1 es un contacto directo; nivel 2, el contacto de un contacto.")
    with tab_buscar:
        c1, c2 = st.columns(2)
        esp2 = c1.selectbox("Especialidad ", especialidades, key="esp_buscar")
        hosp2 = c2.selectbox("Hospital ", hospitales, index=None, placeholder="Cualquiera",
                             format_func=lambda h: h["nombre"], key="hosp_buscar")
        if esp2:
            filas = intentar(red.especialistas, esp2, hosp2["id_hospital"] if hosp2 else None) or []
            tabla([{"id": f["_id"], "nombre": f["nombre"], "especialidades": ", ".join(f["especialidades"]),
                    "hospitales": ", ".join(u["hospital"] for u in f.get("ubicaciones", []))} for f in filas],
                  {"nombre": "Médico", "especialidades": "Especialidades", "hospitales": "Hospitales"})
    with tab_conectar:
        yo = red.sesion.id_medico
        directorio = [d for d in (intentar(red.directorio) or []) if d["_id"] != yo]
        with st.form("conectar"):
            otro = st.selectbox("Médico", directorio,
                                format_func=lambda d: f"{d['nombre']} · {', '.join(d.get('especialidades', []))}")
            tipo = st.radio("Tipo", ["colega", "refiere_a"], horizontal=True)
            if st.form_submit_button("Conectar"):
                r = intentar(red.conectar, otro["_id"], tipo)
                if r is True:
                    st.success("Conexión agregada.")
                elif r is False:
                    st.info("Ya estaban conectados.")


def pagina_referencias() -> None:
    encabezado("Referencias", "Al aceptar una referencia obtienes acceso al expediente del paciente en la "
                              "misma transacción de MongoDB (RN-08).", "mongo")
    svc = servicio(ReferenciaService)
    consulta = servicio(ConsultaService)
    red = servicio(RedService)
    tab_rec, tab_nueva, tab_env = st.tabs(["Recibidas", "Nueva referencia", "Enviadas"])
    with tab_rec:
        pendientes = intentar(svc.recibidas, "pendiente") or []
        if not pendientes:
            st.info("No tienes referencias pendientes.")
        for r in pendientes:
            with st.container(border=True):
                st.markdown(f"**{r.get('paciente')}** · de {r.get('de_medico')} · urgencia "
                            f"**{r['urgencia']}**")
                st.write(r["motivo"])
                c1, c2, c3 = st.columns([1, 2, 1])
                if c1.button("Aceptar", key=f"ac_{r['_id']}", type="primary"):
                    try:
                        svc.responder(str(r["_id"]), True)
                        st.success("Referencia aceptada: ya tienes acceso al expediente.")
                    except MediRedError as e:
                        mostrar_error(e)
                motivo = c2.text_input("Motivo de rechazo", key=f"mr_{r['_id']}", label_visibility="collapsed",
                                       placeholder="Motivo de rechazo")
                if c3.button("Rechazar", key=f"re_{r['_id']}"):
                    try:
                        svc.responder(str(r["_id"]), False, motivo)
                        st.info("Referencia rechazada.")
                    except MediRedError as e:
                        mostrar_error(e)
        st.caption("Historial")
        tabla(intentar(svc.recibidas) or [], {"paciente": "Paciente", "de_medico": "De",
                                              "estado": "Estado", "urgencia": "Urgencia",
                                              "creada_en": "Creada"})
    with tab_nueva:
        mios = intentar(consulta.mis_pacientes) or []
        mi_red = intentar(red.mi_red, 2) or []
        if not mios or not mi_red:
            st.info("Necesitas pacientes con expediente y médicos en tu red.")
        else:
            with st.form("referir"):
                p = st.selectbox("Paciente", mios, format_func=lambda d: d["nombre_paciente"])
                m = st.selectbox("Médico destino (de tu red)", mi_red,
                                 format_func=lambda d: f"{d['nombre']} · {', '.join(d['especialidades'])} "
                                                       f"(nivel {d['nivel']})")
                urg = st.radio("Urgencia", URGENCIAS, index=1, horizontal=True)
                motivo = st.text_area("Motivo")
                if st.form_submit_button("Referir", type="primary"):
                    rid = intentar(svc.referir, p["paciente_id"], m["_id"], motivo, urg,
                                   (m.get("especialidades") or [None])[0])
                    if rid:
                        st.success(f"Referencia {rid} enviada.")
    with tab_env:
        tabla(intentar(svc.enviadas) or [], {"paciente": "Paciente", "a_medico": "Para",
                                             "estado": "Estado", "urgencia": "Urgencia",
                                             "motivo_rechazo": "Motivo rechazo", "creada_en": "Creada"})
