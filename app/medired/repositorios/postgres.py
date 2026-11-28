"""Repositorios de PostgreSQL.

Cada repositorio recibe una conexión ya abierta por ConexionFactory.pg(), de
modo que el servicio decide dónde empieza y termina la transacción y puede
usar varios repositorios dentro de la misma. Todas las consultas van
parametrizadas (%s), nunca con f-strings de datos del usuario.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

import psycopg

from ..errores import ConflictoVersion, ReglaNegocio
from ..modelos import ESTADOS_ACTIVOS, Cita, Medico, Paciente

Fila = dict[str, Any]


class _RepoPG:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def _todas(self, sql: str, params: tuple | dict = ()) -> list[Fila]:
        return self.conn.execute(sql, params).fetchall()

    def _una(self, sql: str, params: tuple | dict = ()) -> Fila | None:
        return self.conn.execute(sql, params).fetchone()


class UsuarioRepoPG(_RepoPG):
    def autenticar(self, username: str, password: str) -> Fila | None:
        return self._una(
            "SELECT id_usuario, username, rol, id_medico, token FROM fn_autenticar(%s, %s)",
            (username, password),
        )

    def crear(self, username: str, password: str, rol: str, id_medico: int | None) -> int:
        fila = self._una(
            "SELECT fn_crear_usuario(%s, %s, %s, %s) AS id", (username, password, rol, id_medico)
        )
        return fila["id"]

    def listar(self) -> list[Fila]:
        return self._todas(
            """SELECT u.id_usuario, u.username, u.rol, u.id_medico, u.activo,
                      m.nombre || ' ' || m.apellidos AS medico
                 FROM usuario u LEFT JOIN medico m ON m.id_medico = u.id_medico
                ORDER BY u.rol, u.username"""
        )

    def cambiar_activo(self, id_usuario: int, activo: bool) -> None:
        self.conn.execute("UPDATE usuario SET activo = %s WHERE id_usuario = %s", (activo, id_usuario))


class PacienteRepoPG(_RepoPG):
    _COLS = "id_paciente, curp, nombre, apellidos, fecha_nacimiento, sexo, telefono, email"

    def buscar(self, texto: str = "", limite: int = 50) -> list[Fila]:
        texto = (texto or "").strip()
        if not texto:
            return self._todas(
                f"SELECT {self._COLS} FROM paciente ORDER BY apellidos, nombre LIMIT %s", (limite,)
            )
        return self._todas(
            f"""SELECT {self._COLS} FROM paciente
                 WHERE curp = upper(%s)
                    OR apellidos ILIKE %s
                    OR (nombre || ' ' || apellidos) ILIKE %s
                 ORDER BY apellidos, nombre LIMIT %s""",
            (texto, f"{texto}%", f"%{texto}%", limite),
        )

    def obtener(self, id_paciente: int) -> Fila | None:
        return self._una(f"SELECT {self._COLS} FROM paciente WHERE id_paciente = %s", (id_paciente,))

    def crear(self, p: Paciente) -> int:
        fila = self._una(
            """INSERT INTO paciente (curp, nombre, apellidos, fecha_nacimiento, sexo, telefono, email)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id_paciente""",
            (p.curp, p.nombre, p.apellidos, p.fecha_nacimiento, p.sexo, p.telefono, p.email),
        )
        return fila["id_paciente"]

    def actualizar(self, p: Paciente) -> None:
        self.conn.execute(
            """UPDATE paciente SET curp=%s, nombre=%s, apellidos=%s, fecha_nacimiento=%s,
                      sexo=%s, telefono=%s, email=%s
                WHERE id_paciente=%s""",
            (p.curp, p.nombre, p.apellidos, p.fecha_nacimiento, p.sexo, p.telefono, p.email,
             p.id_paciente),
        )


class CatalogoRepoPG(_RepoPG):
    def especialidades(self) -> list[Fila]:
        return self._todas("SELECT id_especialidad, nombre FROM especialidad ORDER BY nombre")

    def hospitales(self) -> list[Fila]:
        return self._todas(
            "SELECT id_hospital, nombre, direccion, ciudad, telefono FROM hospital ORDER BY nombre"
        )

    def consultorios(self, id_hospital: int | None = None) -> list[Fila]:
        return self._todas(
            """SELECT c.id_consultorio, c.id_hospital, c.numero, c.piso, h.nombre AS hospital
                 FROM consultorio c JOIN hospital h USING (id_hospital)
                WHERE %(h)s::int IS NULL OR c.id_hospital = %(h)s
                ORDER BY h.nombre, c.numero""",
            {"h": id_hospital},
        )

    def medicos(self, id_especialidad: int | None = None, solo_activos: bool = True) -> list[Fila]:
        return self._todas(
            """SELECT m.id_medico, m.cedula_profesional, m.nombre, m.apellidos, m.email,
                      m.telefono, m.activo,
                      m.nombre || ' ' || m.apellidos AS nombre_completo,
                      array_agg(e.id_especialidad ORDER BY e.nombre) AS ids_especialidad,
                      string_agg(e.nombre, ', ' ORDER BY e.nombre) AS especialidades
                 FROM medico m
                 JOIN medico_especialidad me USING (id_medico)
                 JOIN especialidad e USING (id_especialidad)
                WHERE (NOT %(act)s OR m.activo)
                GROUP BY m.id_medico
               HAVING %(esp)s::int IS NULL OR %(esp)s = ANY(array_agg(e.id_especialidad))
                ORDER BY m.apellidos, m.nombre""",
            {"act": solo_activos, "esp": id_especialidad},
        )

    def medico(self, id_medico: int) -> Fila | None:
        filas = [m for m in self.medicos(solo_activos=False) if m["id_medico"] == id_medico]
        return filas[0] if filas else None

    def horarios(self, id_medico: int | None = None, dia_semana: int | None = None,
                 id_consultorio: int | None = None) -> list[Fila]:
        return self._todas(
            """SELECT ha.id_horario, ha.id_medico, ha.id_consultorio, ha.dia_semana,
                      ha.hora_inicio, ha.hora_fin, c.numero AS consultorio, h.id_hospital,
                      h.nombre AS hospital, m.nombre || ' ' || m.apellidos AS medico
                 FROM horario_atencion ha
                 JOIN consultorio c USING (id_consultorio)
                 JOIN hospital h USING (id_hospital)
                 JOIN medico m USING (id_medico)
                WHERE (%(m)s::int IS NULL OR ha.id_medico = %(m)s)
                  AND (%(d)s::int IS NULL OR ha.dia_semana = %(d)s)
                  AND (%(c)s::int IS NULL OR ha.id_consultorio = %(c)s)
                ORDER BY ha.dia_semana, ha.hora_inicio""",
            {"m": id_medico, "d": dia_semana, "c": id_consultorio},
        )

    # --- altas (solo app_admin tiene INSERT en estas tablas)
    def crear_especialidad(self, nombre: str) -> int:
        return self._una(
            "INSERT INTO especialidad (nombre) VALUES (%s) RETURNING id_especialidad", (nombre.strip(),)
        )["id_especialidad"]

    def crear_hospital(self, nombre: str, direccion: str, ciudad: str, telefono: str | None) -> int:
        return self._una(
            """INSERT INTO hospital (nombre, direccion, ciudad, telefono)
               VALUES (%s, %s, %s, %s) RETURNING id_hospital""",
            (nombre.strip(), direccion, ciudad, telefono),
        )["id_hospital"]

    def crear_consultorio(self, id_hospital: int, numero: str, piso: int | None) -> int:
        return self._una(
            """INSERT INTO consultorio (id_hospital, numero, piso)
               VALUES (%s, %s, %s) RETURNING id_consultorio""",
            (id_hospital, numero.strip(), piso),
        )["id_consultorio"]

    def crear_medico(self, m: Medico) -> int:
        id_medico = self._una(
            """INSERT INTO medico (cedula_profesional, nombre, apellidos, email, telefono, activo)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_medico""",
            (m.cedula_profesional, m.nombre, m.apellidos, m.email, m.telefono, m.activo),
        )["id_medico"]
        with self.conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO medico_especialidad (id_medico, id_especialidad) VALUES (%s, %s)",
                [(id_medico, e) for e in m.especialidades],
            )
        return id_medico

    def cambiar_activo_medico(self, id_medico: int, activo: bool) -> None:
        self.conn.execute("UPDATE medico SET activo = %s WHERE id_medico = %s", (activo, id_medico))

    def crear_horario(self, id_medico: int, id_consultorio: int, dia_semana: int,
                      hora_inicio, hora_fin) -> int:
        return self._una(
            """INSERT INTO horario_atencion (id_medico, id_consultorio, dia_semana, hora_inicio, hora_fin)
               VALUES (%s, %s, %s, %s, %s) RETURNING id_horario""",
            (id_medico, id_consultorio, dia_semana, hora_inicio, hora_fin),
        )["id_horario"]

    def eliminar_horario(self, id_horario: int) -> None:
        self.conn.execute("DELETE FROM horario_atencion WHERE id_horario = %s", (id_horario,))


class CitaRepoPG(_RepoPG):
    def crear(self, c: Cita) -> int:
        return self._una(
            # creada_por lo llena la base con fn_usuario_actual() (sesión firmada);
            # recepción ni siquiera tiene privilegio sobre esa columna.
            """INSERT INTO cita (id_paciente, id_medico, id_consultorio, id_especialidad,
                                 inicio, fin, estado, motivo)
               VALUES (%s, %s, %s, %s, %s, %s, 'agendada', %s)
               RETURNING id_cita""",
            (c.id_paciente, c.id_medico, c.id_consultorio, c.id_especialidad, c.inicio, c.fin,
             c.motivo or None),
        )["id_cita"]

    def obtener(self, id_cita: int) -> Fila | None:
        return self._una(
            """SELECT c.id_cita, c.id_paciente, c.id_medico, c.id_consultorio, c.id_especialidad,
                      c.inicio, c.fin, c.estado::text AS estado, c.motivo, c.version,
                      p.nombre || ' ' || p.apellidos AS paciente, p.curp,
                      m.nombre || ' ' || m.apellidos AS medico,
                      e.nombre AS especialidad, co.numero AS consultorio, h.nombre AS hospital
                 FROM cita c
                 JOIN paciente p USING (id_paciente)
                 JOIN medico m USING (id_medico)
                 JOIN especialidad e USING (id_especialidad)
                 JOIN consultorio co USING (id_consultorio)
                 JOIN hospital h ON h.id_hospital = co.id_hospital
                WHERE c.id_cita = %s""",
            (id_cita,),
        )

    def agenda(self, desde: datetime, hasta: datetime, id_medico: int | None = None,
               id_consultorio: int | None = None, estados: tuple[str, ...] | None = None) -> list[Fila]:
        """Usa la vista v_agenda_dia (índice cita(id_medico, inicio))."""
        return self._todas(
            """SELECT id_cita, inicio, fin, estado::text AS estado, id_medico, medico,
                      id_consultorio, consultorio, hospital, id_paciente, paciente, especialidad
                 FROM v_agenda_dia
                WHERE inicio >= %(d)s AND inicio < %(h)s
                  AND (%(m)s::int IS NULL OR id_medico = %(m)s)
                  AND (%(c)s::int IS NULL OR id_consultorio = %(c)s)
                  AND (%(e)s::text[] IS NULL OR estado::text = ANY(%(e)s))
                ORDER BY inicio, medico""",
            {"d": desde, "h": hasta, "m": id_medico, "c": id_consultorio,
             "e": list(estados) if estados else None},
        )

    def del_paciente(self, id_paciente: int) -> list[Fila]:
        return self._todas(
            """SELECT id_cita, inicio, fin, estado::text AS estado, medico, especialidad,
                      hospital, consultorio
                 FROM v_agenda_dia WHERE id_paciente = %s ORDER BY inicio DESC""",
            (id_paciente,),
        )

    def ocupados(self, id_medico: int, id_paciente: int | None, desde: datetime,
                 hasta: datetime, excluir_cita: int | None = None) -> list[Fila]:
        """Rangos ocupados del médico o del paciente (usa el índice GiST de periodo)."""
        return self._todas(
            """SELECT inicio, fin FROM cita
                WHERE (id_medico = %(m)s OR id_paciente = %(p)s)
                  AND estado IN ('agendada', 'confirmada', 'atendida')
                  AND periodo && tstzrange(%(d)s, %(h)s, '[)')
                  AND (%(x)s::int IS NULL OR id_cita <> %(x)s)""",
            {"m": id_medico, "p": id_paciente, "d": desde, "h": hasta, "x": excluir_cita},
        )

    def reprogramar(self, id_cita: int, version: int, inicio: datetime, fin: datetime,
                    id_consultorio: int) -> int:
        fila = self._una(
            """UPDATE cita SET inicio = %s, fin = %s, id_consultorio = %s
                WHERE id_cita = %s AND version = %s
                  AND estado IN ('agendada', 'confirmada')
            RETURNING version""",
            (inicio, fin, id_consultorio, id_cita, version),
        )
        if fila is None:
            self._explicar_fallo(id_cita, version)
        return fila["version"]

    def cambiar_estado(self, id_cita: int, version: int, estado: str) -> int:
        fila = self._una(
            """UPDATE cita SET estado = %s WHERE id_cita = %s AND version = %s RETURNING version""",
            (estado, id_cita, version),
        )
        if fila is None:
            self._explicar_fallo(id_cita, version)
        return fila["version"]

    def marcar_atendida(self, id_cita: int, id_medico: int) -> bool:
        """Sin control de versión: la usa la sincronización Mongo -> PostgreSQL.

        Devuelve True si la cita quedó (o ya estaba) atendida.
        """
        # RN-04 solo permite confirmada -> atendida: si el paciente llegó sin
        # confirmar, primero se confirma (misma transacción).
        self.conn.execute(
            "UPDATE cita SET estado = 'confirmada' WHERE id_cita = %s AND id_medico = %s"
            " AND estado = 'agendada'",
            (id_cita, id_medico),
        )
        fila = self._una(
            """UPDATE cita SET estado = 'atendida'
                WHERE id_cita = %s AND id_medico = %s AND estado = 'confirmada'
            RETURNING id_cita""",
            (id_cita, id_medico),
        )
        if fila:
            return True
        actual = self._una("SELECT estado::text AS estado FROM cita WHERE id_cita = %s", (id_cita,))
        return bool(actual and actual["estado"] == "atendida")

    def _explicar_fallo(self, id_cita: int, version: int) -> None:
        actual = self._una(
            "SELECT version, estado::text AS estado FROM cita WHERE id_cita = %s", (id_cita,)
        )
        if actual is None:
            raise ReglaNegocio("La cita no existe o no tienes acceso a ella.")
        if actual["version"] != version:
            raise ConflictoVersion(
                f"Otra persona modificó esta cita (versión {version} → {actual['version']}). "
                "Recarga para ver el cambio."
            )
        raise ReglaNegocio(f"La cita está '{actual['estado']}' y ya no puede modificarse así.")

    def por_cobrar(self) -> list[Fila]:
        return self._todas(
            """SELECT v.id_cita, v.inicio, v.paciente, v.medico, v.especialidad, v.hospital
                 FROM v_agenda_dia v
                WHERE v.estado = 'atendida'
                  AND NOT EXISTS (SELECT 1 FROM cobro co WHERE co.id_cita = v.id_cita)
                ORDER BY v.inicio DESC LIMIT 200"""
        )


class CobroRepoPG(_RepoPG):
    def registrar(self, id_cita: int, monto: float, metodo: str, registrado_por: int,
                  simular_error: bool = False) -> int:
        """sp_registrar_cobro bloquea la cita (FOR UPDATE), valida RN-05 e inserta."""
        return self._una(
            "SELECT sp_registrar_cobro(%s, %s, %s, %s, %s) AS id_cobro",
            (id_cita, monto, metodo, registrado_por, simular_error),
        )["id_cobro"]

    def de_cita(self, id_cita: int) -> Fila | None:
        return self._una("SELECT * FROM cobro WHERE id_cita = %s", (id_cita,))

    def listar(self, desde: date, hasta: date) -> list[Fila]:
        return self._todas(
            """SELECT co.id_cobro, co.id_cita, co.monto, co.metodo_pago, co.fecha,
                      v.paciente, v.medico, v.especialidad
                 FROM cobro co JOIN v_agenda_dia v USING (id_cita)
                WHERE co.fecha >= %s AND co.fecha < %s + 1
                ORDER BY co.fecha DESC""",
            (desde, hasta),
        )


class ReporteRepoPG(_RepoPG):
    def ingresos(self, desde: date, hasta: date) -> list[Fila]:
        return self._todas(
            """SELECT fecha, total, num_cobros FROM v_ingresos_periodo
                WHERE fecha BETWEEN %s AND %s ORDER BY fecha""",
            (desde, hasta),
        )

    def citas_por_especialidad(self, desde: date, hasta: date) -> list[Fila]:
        return self._todas(
            """SELECT e.nombre AS especialidad,
                      count(*) AS total,
                      count(*) FILTER (WHERE c.estado = 'atendida') AS atendidas,
                      count(*) FILTER (WHERE c.estado = 'cancelada') AS canceladas,
                      count(*) FILTER (WHERE c.estado = 'no_asistio') AS no_asistio
                 FROM cita c JOIN especialidad e USING (id_especialidad)
                WHERE c.inicio >= %s AND c.inicio < %s + 1
                GROUP BY e.nombre ORDER BY total DESC""",
            (desde, hasta),
        )


class RespaldoRepoPG(_RepoPG):
    def solicitar(self, usuario: str) -> list[int]:
        """El contenedor de respaldo sondea las filas 'solicitado' y las ejecuta."""
        filas = self._todas(
            """INSERT INTO respaldo_log (motor, estado, ejecutado_por, tipo)
               VALUES ('postgres', 'solicitado', %(u)s, 'manual'),
                      ('mongo', 'solicitado', %(u)s, 'manual')
               RETURNING id_respaldo""",
            {"u": usuario},
        )
        return [f["id_respaldo"] for f in filas]

    def historial(self, limite: int = 50) -> list[Fila]:
        return self._todas(
            """SELECT id_respaldo, motor, tipo, estado, archivo, tamano_bytes, inicio, fin,
                      ejecutado_por, detalle
                 FROM respaldo_log ORDER BY id_respaldo DESC LIMIT %s""",
            (limite,),
        )


__all__ = [
    "UsuarioRepoPG", "PacienteRepoPG", "CatalogoRepoPG", "CitaRepoPG", "CobroRepoPG",
    "ReporteRepoPG", "RespaldoRepoPG", "ESTADOS_ACTIVOS",
]
