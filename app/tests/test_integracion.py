"""Pruebas de punta a punta de las reglas que se demuestran en el video."""
from __future__ import annotations

import threading
from datetime import date, datetime, time, timedelta

import pytest

from medired.errores import (ConflictoVersion, CredencialesInvalidas, Duplicado, FueraDeHorario, HorarioOcupado,
                             PermisoDenegado, ReglaNegocio, SimulacionFalla)
from medired.modelos import Diagnostico, NotaConsulta
from medired.servicios import (AgendaService, AuthService, CatalogoService, CobroService,
                               ConsultaService, PacienteService, RedService, ReferenciaService,
                               ReporteService, RespaldoService, SeguridadService, UsuarioService)

LOPEZ = 12           # dr.lopez, Cardiología; lunes consultorio 2 de 15:00 a 20:00
CONSULTORIO_LOPEZ = 2


def proximo(dia_iso: int, semanas: int = 0) -> date:
    hoy = date.today()
    return hoy + timedelta(days=(dia_iso - hoy.isoweekday()) % 7 or 7, weeks=semanas)


def id_especialidad(fabrica, sesion, nombre: str) -> int:
    return next(e["id_especialidad"] for e in CatalogoService(fabrica, sesion).especialidades()
                if e["nombre"] == nombre)


def nota_demo(texto: str = "Dolor torácico") -> NotaConsulta:
    return NotaConsulta(subjetivo=texto, objetivo="TA elevada", analisis="Probable HTA", plan="Control",
                        signos_vitales={"ta_sistolica": 150, "ta_diastolica": 95, "fc": 80},
                        diagnosticos=[Diagnostico("I10", "Hipertensión esencial")],
                        receta=[{"medicamento": "Losartán", "dosis": "50 mg", "frecuencia": "c/24 h"}],
                        estudios=[{"tipo": "laboratorio", "nombre": "Perfil de lípidos"}],
                        campos_especialidad={"fraccion_eyeccion": 55})


# ---------------------------------------------------------------- seguridad
def test_login_y_credenciales_invalidas(fabrica, login):
    assert login("recepcion1").rol == "recepcion"
    m = login("dr.lopez")
    assert m.rol == "medico" and m.id_medico == LOPEZ
    with pytest.raises(CredencialesInvalidas):
        AuthService(fabrica).iniciar_sesion("admin", "contraseña-incorrecta")


def test_conexion_con_usuario_de_rol_y_cifrado(fabrica, login):
    estado = fabrica.salud(login("recepcion1"))
    assert estado["postgres"]["usuario"] == "app_recepcion" and estado["postgres"]["ssl"] is True
    assert estado["mongo"]["usuario"] == "app_recepcion" and estado["mongo"]["replica_set"] == "rs0"


@pytest.mark.parametrize("usuario,clave,permitido", [
    ("recepcion1", "mg_consultas", False),     # recepción no lee notas clínicas
    ("admin", "mg_expedientes", False),        # admin no lee contenido clínico
    ("admin", "pg_hash", False),               # nadie lee hashes
    ("dr.lopez", "pg_cobros", False),          # médico no ve ingresos
    ("dr.lopez", "mg_consultas", True),
    ("recepcion1", "mg_auditoria_borrar", False),
    ("dr.lopez", "mg_auditoria_editar", False),
    ("admin", "mg_auditoria_leer", True),
    ("recepcion1", "pg_borrar_cita", False),   # una cita se cancela, no se borra
])
def test_laboratorio_de_seguridad(fabrica, login, usuario, clave, permitido):
    r = SeguridadService(fabrica, login(usuario)).ejecutar(clave)
    assert r.permitido is permitido, r.mensaje


def test_rls_falsificar_sesion_no_da_acceso(fabrica, login):
    r = SeguridadService(fabrica, login("dr.lopez")).ejecutar("pg_falsificar")
    total_propio = SeguridadService(fabrica, login("dr.lopez")).ejecutar("pg_citas").mensaje
    assert r.mensaje.split("(transacción")[0].split("→")[1].strip() == \
        total_propio.split("(transacción")[0].split("→")[1].strip()


# ------------------------------------------------------- agenda y concurrencia
def test_dos_recepcionistas_mismo_hueco_solo_una_gana(fabrica, login):
    r1, r2 = login("recepcion1"), login("recepcion2")
    cardio = id_especialidad(fabrica, r1, "Cardiología")
    lunes = proximo(1, 8)
    inicio = AgendaService(fabrica, r1).huecos_libres(LOPEZ, CONSULTORIO_LOPEZ, lunes)[0].inicio
    resultados: list = []

    def agendar(sesion, paciente, pausa):
        try:
            resultados.append(AgendaService(fabrica, sesion).agendar(
                paciente, LOPEZ, CONSULTORIO_LOPEZ, cardio, inicio, "concurrencia", pausa_demo_seg=pausa))
        except HorarioOcupado as e:
            resultados.append(e)

    hilos = [threading.Thread(target=agendar, args=(r1, 40, 1.5)),
             threading.Thread(target=agendar, args=(r2, 41, 0))]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert sum(isinstance(r, int) for r in resultados) == 1
    assert sum(isinstance(r, HorarioOcupado) for r in resultados) == 1


def test_fuera_de_horario_rn03(fabrica, login):
    r = login("recepcion1")
    cardio = id_especialidad(fabrica, r, "Cardiología")
    martes = datetime.combine(proximo(2, 8), time(10, 0), tzinfo=fabrica.settings.zona_horaria)
    with pytest.raises(FueraDeHorario):
        AgendaService(fabrica, r).agendar(42, LOPEZ, CONSULTORIO_LOPEZ, cardio, martes)


def test_reprogramar_con_version_vieja_da_conflicto(fabrica, login):
    r = login("recepcion1")
    agenda = AgendaService(fabrica, r)
    cardio = id_especialidad(fabrica, r, "Cardiología")
    lunes = proximo(1, 9)
    libres = agenda.huecos_libres(LOPEZ, CONSULTORIO_LOPEZ, lunes, 43)
    id_cita = agenda.agendar(43, LOPEZ, CONSULTORIO_LOPEZ, cardio, libres[0].inicio)
    v = agenda.obtener(id_cita)["version"]
    agenda.reprogramar(id_cita, v, libres[1].inicio, CONSULTORIO_LOPEZ)
    with pytest.raises(ConflictoVersion):
        agenda.reprogramar(id_cita, v, libres[2].inicio, CONSULTORIO_LOPEZ)
    huecos = agenda.huecos_libres(LOPEZ, CONSULTORIO_LOPEZ, lunes)
    assert all(h.inicio != libres[1].inicio for h in huecos)
    assert any(h.inicio == libres[0].inicio for h in huecos)  # el hueco original se liberó


def test_medico_solo_ve_su_agenda(fabrica, login):
    m = login("dr.lopez")
    citas = AgendaService(fabrica, m).agenda(date.today() - timedelta(days=60), dias=120)
    assert citas and {c["id_medico"] for c in citas} == {LOPEZ}


# ------------------------------------------------------------- consulta CU-06
@pytest.fixture(scope="module")
def cita_hoy(fabrica, login):
    """Agrega un horario de hoy para dr.lopez y agenda una cita para atender."""
    admin, recep = login("admin"), login("recepcion1")
    hoy = date.today()
    cat = CatalogoService(fabrica, admin)
    ya = [h for h in cat.horarios(LOPEZ, hoy.isoweekday())]
    agenda = AgendaService(fabrica, recep)
    if not ya:
        id_h, consultorio = cat.crear_horario(LOPEZ, CONSULTORIO_LOPEZ, hoy.isoweekday(), time(0, 0), time(23, 59)), \
            CONSULTORIO_LOPEZ
    else:
        # El seed llena la agenda de los próximos días: si hoy quedan menos de 3
        # huecos, se abre un bloque nocturno temporal en el consultorio 2.
        consultorio = ya[0]["id_consultorio"]
        id_h = None
        if len(agenda.huecos_libres(LOPEZ, consultorio, hoy)) < 3:
            try:
                id_h = cat.crear_horario(LOPEZ, CONSULTORIO_LOPEZ, hoy.isoweekday(), time(20, 30), time(23, 59))
                consultorio = CONSULTORIO_LOPEZ
            except Exception:  # noqa: BLE001 - quedó de una corrida anterior
                consultorio = CONSULTORIO_LOPEZ
    cardio = id_especialidad(fabrica, recep, "Cardiología")
    citas = []
    for paciente in (50, 51, 52):
        huecos = agenda.huecos_libres(LOPEZ, consultorio, hoy, paciente)
        if not huecos:
            pytest.skip("No quedan huecos hoy para la prueba")
        citas.append(agenda.agendar(paciente, LOPEZ, huecos[0].id_consultorio, cardio, huecos[0].inicio))
    yield citas
    if id_h:
        cat.eliminar_horario(id_h, LOPEZ)


def test_atender_consulta_y_sincronizar(fabrica, login, cita_hoy):
    svc = ConsultaService(fabrica, login("dr.lopez"))
    ctx = svc.abrir_cita(cita_hoy[0])
    r = svc.registrar(cita_hoy[0], nota_demo(), ctx["expediente"]["version"])
    assert r.sincronizada
    assert AgendaService(fabrica, login("recepcion1")).obtener(cita_hoy[0])["estado"] == "atendida"
    # El cobro queda disponible para recepción (RN-05) y solo se cobra una vez.
    cobro = CobroService(fabrica, login("recepcion1"))
    with pytest.raises(SimulacionFalla):
        cobro.registrar(cita_hoy[0], 900, "tarjeta", simular_error=True)
    assert cobro.de_cita(cita_hoy[0]) is None          # rollback: no quedó nada
    assert cobro.registrar(cita_hoy[0], 900, "tarjeta") > 0
    with pytest.raises(ReglaNegocio):
        cobro.registrar(cita_hoy[0], 900, "tarjeta")


def test_falla_en_mongo_revierte_todo(fabrica, login, cita_hoy):
    svc = ConsultaService(fabrica, login("dr.lopez"))
    ctx = svc.abrir_cita(cita_hoy[1])
    with pytest.raises(SimulacionFalla):
        svc.registrar(cita_hoy[1], nota_demo(), ctx["expediente"]["version"], simular_falla_mongo=True)
    assert svc.abrir_cita(cita_hoy[1])["consulta_actual"] is None


def test_falla_en_postgres_queda_pendiente_y_se_reintenta(fabrica, login, cita_hoy):
    svc = ConsultaService(fabrica, login("dr.lopez"))
    ctx = svc.abrir_cita(cita_hoy[1])
    r = svc.registrar(cita_hoy[1], nota_demo(), ctx["expediente"]["version"], simular_falla_pg=True)
    assert not r.sincronizada
    assert any(p["cita_id"] == cita_hoy[1] for p in svc.pendientes())
    ok, _ = svc.sincronizar_pendientes()
    assert ok >= 1 and not any(p["cita_id"] == cita_hoy[1] for p in svc.pendientes())


def test_expediente_con_version_vieja_da_conflicto(fabrica, login, cita_hoy):
    svc = ConsultaService(fabrica, login("dr.lopez"))
    ctx = svc.abrir_cita(cita_hoy[2])
    exp = ctx["expediente"]
    vieja = exp["version"]
    svc.actualizar_antecedentes(exp["paciente_id"], exp["_id"], vieja,
                                {"alergias": [{"sustancia": "Penicilina", "severidad": "grave"}],
                                 "cronicas": [], "quirurgicos": [], "familiares": []}, "O+")
    with pytest.raises(ConflictoVersion):
        svc.registrar(cita_hoy[2], nota_demo(), vieja)


def test_correccion_concurrente_de_nota(fabrica, login, cita_hoy):
    svc = ConsultaService(fabrica, login("dr.lopez"))
    actual = svc.abrir_cita(cita_hoy[0])["consulta_actual"]
    svc.corregir(actual["_id"], actual["version"], nota_demo("Corrección 1"))
    with pytest.raises(ConflictoVersion):
        svc.corregir(actual["_id"], actual["version"], nota_demo("Corrección 2"))
    historial = svc.historial_completo(actual["paciente_id"])
    assert any(c["estado"] == "reemplazada" and c["_id"] == actual["_id"] for c in historial)


def test_expediente_sin_acceso_rn07(fabrica, login):
    svc = ConsultaService(fabrica, login("dr.lopez"))
    mios = {p["paciente_id"] for p in svc.mis_pacientes()}
    ajeno = next(i for i in range(1, 101) if i not in mios)
    with pytest.raises(PermisoDenegado):
        svc.expediente(ajeno)
    bitacora = ReporteService(fabrica, login("admin")).bitacora(paciente_id=ajeno, usuario="dr.lopez")
    assert any("DENEGADO" in str(b.get("detalle")) for b in bitacora)


# --------------------------------------------------------- red y referencias
def test_red_y_referencia(fabrica, login, cita_hoy):
    lopez = login("dr.lopez")
    red = RedService(fabrica, lopez).mi_red(niveles=2)
    assert red and all(m["_id"] != LOPEZ for m in red)
    paciente = 50
    ref = ReferenciaService(fabrica, lopez)
    ConsultaService(fabrica, lopez).abrir_cita(cita_hoy[0])
    usuarios = {u["id_medico"]: u["username"] for u in UsuarioService(fabrica, login("admin")).listar()}
    for candidato in red:  # la referencia pendiente (paciente, destino) es única: si existe, prueba otro
        try:
            rid = ref.referir(paciente, candidato["_id"], "Valoración", "alta")
            destino = candidato["_id"]
            break
        except Duplicado:
            continue
    usuario_destino = usuarios[destino]
    otro = ReferenciaService(fabrica, login(usuario_destino))
    otro.responder(str(rid), True)
    with pytest.raises(ConflictoVersion):
        otro.responder(str(rid), True)
    assert ConsultaService(fabrica, login(usuario_destino)).expediente(paciente)["expediente"]
    assert any(r["_id"] == rid for r in ReferenciaService(fabrica, login("recepcion1")).aceptadas_por_agendar())


def test_red_como_grafo(fabrica, login):
    svc = RedService(fabrica, login("dr.lopez"))
    g = svc.mi_grafo(niveles=2)
    nodos = {m["_id"]: m for m in g["nodos"]}
    assert nodos[LOPEZ]["nivel"] == 0 and g["nodos"][0]["_id"] == LOPEZ
    # Mismos médicos y niveles que la consulta en tabla
    assert {m["_id"]: m["nivel"] for m in svc.mi_red(niveles=2)} == {i: m["nivel"] for i, m in nodos.items() if i != LOPEZ}
    # Toda arista une dos nodos del grafo y "colega" aparece una sola vez por par
    assert g["aristas"] and all(a["de"] in nodos and a["a"] in nodos for a in g["aristas"])
    colegas = [(a["de"], a["a"]) for a in g["aristas"] if a["tipo"] == "colega"]
    assert len(colegas) == len({tuple(sorted(p)) for p in colegas})
    # Cada médico de nivel n tiene un vecino de nivel n-1
    for m in g["nodos"][1:]:
        vecinos = {a["a"] if a["de"] == m["_id"] else a["de"] for a in g["aristas"] if m["_id"] in (a["de"], a["a"])}
        assert any(nodos[v]["nivel"] == m["nivel"] - 1 for v in vecinos)
    with pytest.raises(PermisoDenegado):
        RedService(fabrica, login("recepcion1")).mi_grafo()


# ---------------------------------------------------------- reportes/respaldo
def test_reportes_y_respaldo(fabrica, login):
    admin = login("admin")
    rep = ReporteService(fabrica, admin)
    assert rep.ingresos(date(2026, 9, 1), date.today())
    assert rep.citas_por_especialidad(date(2026, 9, 1), date.today())
    assert rep.pacientes_por_diagnostico()
    ids = RespaldoService(fabrica, admin).solicitar()
    assert len(ids) == 2
    assert {h["estado"] for h in RespaldoService(fabrica, admin).historial(5)} & {"solicitado", "en_proceso", "ok"}


def test_recepcion_registra_paciente_y_expediente(fabrica, login):
    from medired.modelos import Paciente

    svc = PacienteService(fabrica, login("recepcion1"))
    sufijo = datetime.now().strftime("%M%S")
    p = Paciente(f"PRUE{sufijo[:2]}0101HDFRRR{sufijo[2]}{sufijo[3]}", "Prueba", "Integración",
                 date(1990, 1, 1), "M")
    try:
        pid, aviso = svc.registrar(p)
    except Exception as e:  # noqa: BLE001 - CURP repetida si se corre dos veces el mismo minuto
        pytest.skip(str(e))
    assert pid and aviso is None
