"""Páginas de Recepción: pacientes, agendar, agenda del día, cobros y referencias."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from ...errores import HorarioOcupado, MediRedError
from ...modelos import METODOS_PAGO, SEXOS, Paciente
from ...servicios import (AgendaService, CatalogoService, CobroService, PacienteService,
                          ReferenciaService)
from ..calendario import Rango, calendario, controles, ficha
from ..comun import (ETIQUETA_ESTADO, encabezado, fabrica, formato_fecha, hora_local, intentar, modo_demo,
                     mostrar_error, servicio, tabla)

COLS_PACIENTE = {"id_paciente": "ID", "curp": "CURP", "nombre": "Nombre", "apellidos": "Apellidos",
                 "fecha_nacimiento": "Nacimiento", "sexo": "Sexo", "telefono": "Teléfono",
                 "email": "Email"}
COLS_AGENDA = {"id_cita": "Cita", "inicio": "Inicio", "estado": "Estado", "paciente": "Paciente",
               "medico": "Médico", "especialidad": "Especialidad", "hospital": "Hospital",
               "consultorio": "Consultorio"}


def _fila_seleccionada(evento, filas: list[dict]) -> dict | None:
    sel = evento.selection.rows if evento else []
    return filas[sel[0]] if sel else None


def _tabla_seleccionable(filas: list[dict], columnas: dict[str, str], clave: str) -> dict | None:
    if not filas:
        st.info("Sin resultados.")
        return None
    df = pd.DataFrame(filas)
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]) or any(isinstance(v, datetime) for v in df[c]):
            df[c] = [formato_fecha(v) for v in df[c]]
    if "estado" in df.columns:
        df["estado"] = df["estado"].map(lambda v: ETIQUETA_ESTADO.get(v, v))
    df = df[[c for c in columnas if c in df.columns]].rename(columns=columnas)
    ev = st.dataframe(df, hide_index=True, use_container_width=True, on_select="rerun",
                      selection_mode="single-row", key=clave)
    return _fila_seleccionada(ev, filas)


def _form_paciente(p: dict | None, clave: str) -> Paciente | None:
    p = p or {}
    with st.form(clave, clear_on_submit=p == {}):
        c1, c2 = st.columns(2)
        curp = c1.text_input("CURP *", p.get("curp", ""), max_chars=18)
        nac = c2.date_input("Fecha de nacimiento *", p.get("fecha_nacimiento", date(1990, 1, 1)),
                            min_value=date(1900, 1, 1), max_value=date.today(), format="DD/MM/YYYY")
        nombre = c1.text_input("Nombre(s) *", p.get("nombre", ""))
        apellidos = c2.text_input("Apellidos *", p.get("apellidos", ""))
        sexo = c1.selectbox("Sexo *", SEXOS, index=SEXOS.index(p.get("sexo", "F")))
        tel = c2.text_input("Teléfono", p.get("telefono") or "")
        email = st.text_input("Email", p.get("email") or "")
        if st.form_submit_button("Guardar", type="primary"):
            return Paciente(curp, nombre, apellidos, nac, sexo, tel or None, email or None,
                            p.get("id_paciente"))
    return None


def pagina_pacientes() -> None:
    encabezado("Pacientes", "Los datos del paciente se guardan en PostgreSQL; al registrarlo se crea su "
                            "expediente vacío en MongoDB.", "ambas")
    svc = servicio(PacienteService)
    tab_buscar, tab_nuevo = st.tabs(["Buscar y editar", "Registrar paciente"])
    with tab_nuevo:
        nuevo = _form_paciente(None, "nuevo_paciente")
        if nuevo:
            r = intentar(svc.registrar, nuevo)
            if r:
                st.success(f"Paciente registrado con ID {r[0]}.")
                if r[1]:
                    st.warning(r[1])
    with tab_buscar:
        texto = st.text_input("Buscar por CURP, apellidos o nombre", key="buscar_paciente")
        filas = intentar(svc.buscar, texto) or []
        sel = _tabla_seleccionable(filas, COLS_PACIENTE, "tabla_pacientes")
        if sel:
            st.subheader(f"{sel['nombre']} {sel['apellidos']}")
            editado = _form_paciente(sel, f"editar_{sel['id_paciente']}")
            if editado:
                try:
                    svc.actualizar(editado)
                    st.success("Datos actualizados.")
                except MediRedError as e:
                    mostrar_error(e)
            st.markdown("**Citas del paciente**")
            tabla(intentar(svc.citas, sel["id_paciente"]) or [],
                  {"id_cita": "Cita", "inicio": "Inicio", "estado": "Estado", "medico": "Médico",
                   "especialidad": "Especialidad", "hospital": "Hospital"})


def _elegir_paciente(svc: PacienteService, clave: str) -> dict | None:
    texto = st.text_input("Paciente (CURP o apellidos)", key=f"{clave}_txt")
    if not texto:
        return None
    opciones = intentar(svc.buscar, texto) or []
    if not opciones:
        st.caption("Sin coincidencias.")
        return None
    return st.selectbox("Paciente encontrado", opciones, key=f"{clave}_sel",
                        format_func=lambda p: f"{p['apellidos']}, {p['nombre']} · {p['curp']}")


def pagina_agendar() -> None:
    encabezado(
        "Agendar cita",
        "PostgreSQL impide citas encimadas con una restricción de exclusión sobre el periodo de la "
        "cita. Si otra recepcionista toma el mismo horario un instante antes, verás «Horario ya "
        "ocupado» y los horarios que siguen libres.", "pg")
    pacientes = servicio(PacienteService)
    catalogo = servicio(CatalogoService)
    agenda = servicio(AgendaService)

    datos, vista = st.columns([1.15, 1], gap="large")
    with datos:
        st.markdown("#### Paciente")
        paciente = _elegir_paciente(pacientes, "agendar_pac")
        st.markdown("#### Médico")
        especialidades = intentar(catalogo.especialidades) or []
        c1, c2 = st.columns(2)
        esp = c1.selectbox("Especialidad", especialidades, format_func=lambda e: e["nombre"], index=None,
                           placeholder="Elige una especialidad")
        medicos = intentar(catalogo.medicos, esp["id_especialidad"]) if esp else []
        medico = c2.selectbox("Médico", medicos or [], format_func=lambda m: m["nombre_completo"],
                              index=None, placeholder="Elige un médico", disabled=not esp)
        if not (paciente and esp and medico):
            faltan = [n for n, v in (("paciente", paciente), ("especialidad", esp), ("médico", medico)) if not v]
            st.caption("Falta elegir " + ", ".join(faltan) + ".")
            return
        horarios = intentar(catalogo.horarios, medico["id_medico"]) or []
        consultorios = {h["id_consultorio"]: f"{h['hospital']}, consultorio {h['consultorio']}"
                        for h in horarios}
        if not consultorios:
            st.warning("El médico no tiene horario de atención registrado. Pide a administración que lo "
                       "agregue en Catálogos.")
            return
        st.markdown("#### Fecha y horario")
        c3, c4 = st.columns(2)
        id_cons = c3.selectbox("Consultorio", list(consultorios), format_func=consultorios.get)
        dias = sorted({h["dia_semana"] for h in horarios if h["id_consultorio"] == id_cons})
        nombres = "lunes martes miércoles jueves viernes sábado domingo".split()
        dia = c4.date_input("Fecha", date.today() + timedelta(days=1), min_value=date.today(),
                            format="DD/MM/YYYY")
        st.caption("Atiende aquí los " + ", ".join(nombres[d - 1] for d in dias) + ".")
        huecos = intentar(agenda.huecos_libres, medico["id_medico"], id_cons, dia,
                          paciente["id_paciente"]) or []
        if "agendar_ok" in st.session_state:
            st.success(st.session_state.pop("agendar_ok"), icon=":material/event_available:")
        if not huecos:
            st.info("No hay horarios libres ese día en este consultorio. Prueba otro día de atención.")
        else:
            with st.form("agendar", border=False):
                hueco = st.pills("Horario libre", huecos, format_func=lambda h: f"{h.inicio:%H:%M}",
                                 key="agendar_hueco")
                motivo = st.text_input("Motivo de la consulta", placeholder="Opcional")
                pausa = 0
                if modo_demo():
                    pausa = st.slider("Demo de concurrencia: mantener la transacción abierta (segundos)",
                                      0, 10, 0,
                                      help="Agenda el mismo horario desde otra pestaña mientras esta espera.")
                enviar = st.form_submit_button("Agendar cita", type="primary", icon=":material/event_available:")
            if enviar and hueco is None:
                st.warning("Elige un horario libre.")
            elif enviar:
                try:
                    with st.spinner("Insertando la cita en PostgreSQL…"):
                        id_cita = agenda.agendar(paciente["id_paciente"], medico["id_medico"], id_cons,
                                                 esp["id_especialidad"], hueco.inicio, motivo,
                                                 pausa_demo_seg=pausa)
                    # Se vuelve a dibujar la página para que los horarios libres y el
                    # calendario ya reflejen la cita nueva.
                    st.session_state["agendar_ok"] = (f"Cita {id_cita} agendada: {hora_local(hueco.inicio)} "
                                                      f"con {medico['nombre_completo']}.")
                    st.session_state.pop("agendar_hueco", None)
                    st.rerun()
                except HorarioOcupado as e:
                    mostrar_error(e)
                    libres = intentar(agenda.huecos_libres, medico["id_medico"], id_cons, dia,
                                      paciente["id_paciente"]) or []
                    st.info("Horarios que siguen libres: " +
                            (", ".join(f"{h.inicio:%H:%M}" for h in libres) or "ninguno"))
                except MediRedError as e:
                    mostrar_error(e)
    with vista:
        st.markdown(f"#### Día de {medico['nombre_completo']}")
        ocupadas = intentar(agenda.agenda, dia, medico["id_medico"]) or []
        tz = fabrica().settings.zona_horaria
        ventanas = [(datetime.combine(dia, h["hora_inicio"], tzinfo=tz),
                     datetime.combine(dia, h["hora_fin"], tzinfo=tz))
                    for h in horarios if h["dia_semana"] == dia.isoweekday()]
        calendario(ocupadas, Rango("Día", dia, dia, 1), "cal_agendar", lambda f: f["paciente"],
                   alto=620, atencion=ventanas)
        st.caption("El fondo azul marca su horario de atención ese día.")


def _titulo_cita(con_medico: bool):
    def titulo(f: dict) -> str:
        return f"{f['paciente']} · {f['medico']}" if con_medico else f["paciente"]
    return titulo


def _acciones_cita(agenda: AgendaService, sel: dict, clave_cal: str) -> None:
    """Panel de la cita elegida: confirmar, cancelar, no asistió o reprogramar.

    Se guarda la versión leída al abrir la cita; si otra persona la cambia, el
    UPDATE de PostgreSQL no encuentra esa versión y se muestra el conflicto.
    """
    if st.session_state.get("cita_editando", {}).get("id_cita") != sel["id_cita"]:
        st.session_state["cita_editando"] = agenda.obtener(sel["id_cita"])
    cita = st.session_state.get("cita_editando")
    if not cita:
        return
    ficha(cita, [cita.get("medico", ""), f"{cita.get('hospital', '')}, consultorio {cita.get('consultorio', '')}",
                 f"Cita {cita['id_cita']}, versión leída {cita['version']}"])
    activa = cita["estado"] in ("agendada", "confirmada")
    acciones = (("confirmada", "Confirmar", ":material/check:"),
                ("cancelada", "Cancelar cita", ":material/close:"),
                ("no_asistio", "No asistió", ":material/person_off:"))
    for estado, etiqueta, icono in acciones if activa else ():
        if st.button(etiqueta, icon=icono, use_container_width=True, key=f"acc_{estado}",
                      disabled=cita["estado"] == estado,
                      type="primary" if estado == "confirmada" else "secondary"):
            v = intentar(agenda.cambiar_estado, cita["id_cita"], cita["version"], estado)
            if v:
                st.session_state.pop("cita_editando", None)
                st.toast(f"Cita {cita['id_cita']}: {ETIQUETA_ESTADO[estado].lower()} (versión {v}).")
                st.rerun()
    if st.button("Releer", icon=":material/refresh:", use_container_width=True, key="acc_releer",
                help="Vuelve a leer la cita de la base (y su versión actual)."):
        st.session_state.pop("cita_editando", None)
        st.rerun()
    if not activa:
        return
    with st.expander("Reprogramar"):
        nuevo_dia = st.date_input("Nuevo día", max(cita["inicio"].date(), date.today()),
                                  min_value=date.today(), key="rep_dia", format="DD/MM/YYYY")
        libres = intentar(agenda.huecos_libres, cita["id_medico"], cita["id_consultorio"], nuevo_dia,
                          cita["id_paciente"], excluir_cita=cita["id_cita"]) or []
        if libres:
            h = st.pills("Nuevo horario", libres, format_func=lambda x: f"{x.inicio:%H:%M}", key="rep_hueco")
            if st.button("Reprogramar", type="primary", disabled=h is None, key="rep_ok"):
                v = intentar(agenda.reprogramar, cita["id_cita"], cita["version"], h.inicio,
                             h.id_consultorio)
                if v:
                    st.session_state.pop("cita_editando", None)
                    st.session_state[f"{clave_cal}_fecha"] = nuevo_dia
                    st.toast(f"Cita reprogramada a {hora_local(h.inicio)} (versión {v}).")
                    st.rerun()
        else:
            st.caption("El médico no tiene horarios libres ese día en este consultorio.")


def pagina_agenda_dia() -> None:
    encabezado("Agenda",
               "Elige una cita en el calendario para confirmarla, cancelarla o reprogramarla. Cada "
               "cambio usa control optimista por versión: si otra persona la modificó antes, "
               "PostgreSQL rechaza el cambio.", "pg")
    agenda = servicio(AgendaService)
    catalogo = servicio(CatalogoService)
    clave = "cal_recepcion"
    medicos = intentar(catalogo.medicos) or []
    f1, f2 = st.columns([2, 3])
    medico = f1.selectbox("Médico", medicos, format_func=lambda m: m["nombre_completo"], index=None,
                          placeholder="Todos los médicos", key="agenda_medico")
    r = controles(clave, "Semana")
    filas = intentar(agenda.agenda, r.desde, medico["id_medico"] if medico else None, dias=r.dias) or []
    if r.vista == "Lista":
        calendario(filas, r, clave, _titulo_cita(medico is None))
        sel = _tabla_seleccionable(filas, COLS_AGENDA, "tabla_agenda")
        if sel:
            st.divider()
            _acciones_cita(agenda, sel, clave)
        return
    cal, panel = st.columns([3, 1.25], gap="medium")
    with cal:
        sel = calendario(filas, r, clave, _titulo_cita(medico is None))
    with panel:
        if sel:
            _acciones_cita(agenda, sel, clave)
        elif filas:
            st.markdown("Elige una cita en el calendario para ver sus datos y cambiar su estado.")
        else:
            st.markdown("No hay citas en este periodo. Para crear una, usa «Agendar cita» en el menú.")


def pagina_cobros() -> None:
    encabezado("Cobros", "sp_registrar_cobro bloquea la cita con FOR UPDATE y la cobra una sola vez (RN-05).", "pg")
    svc = servicio(CobroService)
    st.subheader("Por cobrar")
    st.caption("Elige una cita de la tabla para registrar su pago.")
    pendientes = intentar(svc.por_cobrar) or []
    sel = _tabla_seleccionable(pendientes, {"id_cita": "Cita", "inicio": "Fecha", "paciente": "Paciente",
                                            "medico": "Médico", "especialidad": "Especialidad"},
                               "tabla_por_cobrar")
    if sel:
        with st.form("cobrar"):
            st.markdown(f"**Cobrar cita {sel['id_cita']}** · {sel['paciente']}")
            c1, c2 = st.columns(2)
            monto = c1.number_input("Monto (MXN)", min_value=0.0, value=800.0, step=50.0)
            metodo = c2.selectbox("Método de pago", METODOS_PAGO)
            simular = False
            if modo_demo():
                simular = st.checkbox("Demo de rollback: simular una falla después del INSERT")
            if st.form_submit_button("Registrar cobro", type="primary"):
                idc = intentar(svc.registrar, sel["id_cita"], monto, metodo, simular)
                if idc:
                    st.success(f"Cobro {idc} registrado y confirmado (COMMIT).")
                elif simular:
                    queda = svc.de_cita(sel["id_cita"])
                    st.info("Comprobación después del error: cobro de la cita en la base → "
                            f"**{'existe' if queda else 'no existe'}**. La transacción se revirtió.")
    st.divider()
    st.subheader("Cobros registrados")
    c1, c2 = st.columns(2)
    desde = c1.date_input("Desde", date.today() - timedelta(days=7), format="DD/MM/YYYY")
    hasta = c2.date_input("Hasta", date.today(), format="DD/MM/YYYY")
    tabla(intentar(svc.listar, desde, hasta) or [],
          {"id_cobro": "Cobro", "id_cita": "Cita", "fecha": "Fecha", "paciente": "Paciente",
           "medico": "Médico", "monto": "Monto", "metodo_pago": "Método"})


def pagina_referencias_recepcion() -> None:
    encabezado("Referencias aceptadas",
               "Pacientes referidos entre médicos (MongoDB) que ya fueron aceptados: agenda su cita con "
               "el médico destino (PostgreSQL) y la referencia queda ligada a esa cita.", "ambas")
    svc = servicio(ReferenciaService)
    agenda = servicio(AgendaService)
    catalogo = servicio(CatalogoService)
    refs = intentar(svc.aceptadas_por_agendar) or []
    sel = _tabla_seleccionable(refs, {"paciente": "Paciente", "de_medico": "Refiere",
                                      "a_medico": "Médico destino", "urgencia": "Urgencia",
                                      "motivo": "Motivo", "respondida_en": "Aceptada"}, "tabla_refs")
    if not sel:
        return
    medico = next((m for m in (intentar(catalogo.medicos) or []) if m["id_medico"] == sel["a_medico_id"]), None)
    horarios = intentar(catalogo.horarios, sel["a_medico_id"]) or []
    if not medico or not horarios:
        st.warning("El médico destino no tiene horario de atención.")
        return
    nombres_esp = (medico["especialidades"] or "").split(", ")
    esp_dest = sel.get("especialidad_destino")
    idx = nombres_esp.index(esp_dest) if esp_dest in nombres_esp else 0
    c1, c2, c3 = st.columns(3)
    esp_nombre = c1.selectbox("Especialidad", nombres_esp, index=idx)
    id_esp = medico["ids_especialidad"][nombres_esp.index(esp_nombre)]
    consultorios = {h["id_consultorio"]: f"{h['hospital']} · {h['consultorio']}" for h in horarios}
    id_cons = c2.selectbox("Consultorio", list(consultorios), format_func=consultorios.get)
    dia = c3.date_input("Fecha", date.today() + timedelta(days=1), min_value=date.today(),
                        format="DD/MM/YYYY", key="ref_dia")
    huecos = intentar(agenda.huecos_libres, sel["a_medico_id"], id_cons, dia, sel["paciente_id"]) or []
    if not huecos:
        st.info("Sin huecos ese día.")
        return
    hueco = st.radio("Hueco", huecos, format_func=lambda h: h.etiqueta, horizontal=True, key="ref_hueco")
    if st.button("Agendar cita de la referencia", type="primary"):
        try:
            id_cita = agenda.agendar(sel["paciente_id"], sel["a_medico_id"], id_cons, id_esp, hueco.inicio,
                                     f"Referencia: {sel['motivo'][:250]}")
            svc.ligar_cita(sel["_id"], id_cita)
            st.success(f"Cita {id_cita} agendada y ligada a la referencia.")
        except MediRedError as e:
            mostrar_error(e)
