"""Laboratorio de seguridad para la demostración en video (RNF-04).

Ejecuta un conjunto FIJO de operaciones con el usuario de BD del rol que
inició sesión y reporta si la base las permitió o las negó. No acepta SQL
libre. Las pruebas de PostgreSQL se ejecutan dentro de una transacción que
SIEMPRE se revierte, y las de MongoDB que escriben usan filtros que no
coinciden con ningún documento, así que ninguna prueba cambia datos.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..errores import MediRedError, PermisoDenegado, errores_mongo
from .base import Servicio


@dataclass(frozen=True)
class Prueba:
    clave: str
    motor: str
    descripcion: str
    sentencia: str


@dataclass
class ResultadoPrueba:
    prueba: Prueba
    permitido: bool
    mensaje: str


class _Revertir(Exception):
    def __init__(self, resultado: str):
        self.resultado = resultado


PRUEBAS = [
    Prueba("pg_citas", "PostgreSQL", "Contar las citas visibles para mi usuario",
           "SELECT count(*) FROM cita"),
    Prueba("pg_cobros", "PostgreSQL", "Leer cobros (ingresos)",
           "SELECT count(*), coalesce(sum(monto),0) FROM cobro"),
    Prueba("pg_hash", "PostgreSQL", "Leer hashes de contraseñas",
           "SELECT username, password_hash FROM usuario LIMIT 1"),
    Prueba("pg_especialidad", "PostgreSQL", "Crear una especialidad (se revierte)",
           "INSERT INTO especialidad (nombre) VALUES ('Prueba de seguridad')"),
    Prueba("pg_borrar_cita", "PostgreSQL", "Borrar citas (se revierte)",
           "DELETE FROM cita WHERE id_cita = -1"),
    Prueba("pg_falsificar", "PostgreSQL",
           "Falsificar la sesión: set_config('app.id_medico', '1') y contar citas",
           "SELECT set_config('app.id_medico','1',true); SELECT count(*) FROM cita"),
    Prueba("mg_consultas", "MongoDB", "Leer notas clínicas", "db.consultas.findOne()"),
    Prueba("mg_expedientes", "MongoDB", "Leer expedientes", "db.expedientes.findOne()"),
    Prueba("mg_red", "MongoDB", "Leer la red de médicos", "db.medicos_red.findOne()"),
    Prueba("mg_auditoria_leer", "MongoDB", "Leer la bitácora de auditoría", "db.auditoria.findOne()"),
    Prueba("mg_auditoria_borrar", "MongoDB", "Borrar de la bitácora (RN-10)",
           "db.auditoria.deleteOne({_id: 'no-existe'})"),
    Prueba("mg_auditoria_editar", "MongoDB", "Editar la bitácora (RN-10)",
           "db.auditoria.updateOne({_id: 'no-existe'}, {$set: {accion: 'x'}})"),
]


class SeguridadService(Servicio):
    def ejecutar(self, clave: str) -> ResultadoPrueba:
        prueba = next(p for p in PRUEBAS if p.clave == clave)
        try:
            if prueba.motor == "PostgreSQL":
                mensaje = self._pg(prueba)
            else:
                mensaje = self._mongo(prueba)
            return ResultadoPrueba(prueba, True, mensaje)
        except PermisoDenegado as e:
            return ResultadoPrueba(prueba, False, str(e.detalle or e.mensaje).splitlines()[0].split(", full error:")[0])
        except MediRedError as e:
            return ResultadoPrueba(prueba, False, f"{e.titulo}: {e.mensaje}")

    def _pg(self, prueba: Prueba) -> str:
        try:
            with self.f.pg(self.sesion) as conn:
                resultado = ""
                for sentencia in prueba.sentencia.split(";"):
                    cur = conn.execute(sentencia)
                    if cur.description:
                        resultado = str(cur.fetchone())
                    else:
                        resultado = f"{cur.rowcount} fila(s) afectadas"
                raise _Revertir(resultado)  # nunca se hace COMMIT
        except _Revertir as r:
            return f"Permitido → {r.resultado} (transacción revertida)"

    def _mongo(self, prueba: Prueba) -> str:
        db = self.f.mongo(self.sesion)
        acciones: dict[str, Callable[[], str]] = {
            "mg_consultas": lambda: _doc(db.consultas.find_one({}, {"nota": 1})),
            "mg_expedientes": lambda: _doc(db.expedientes.find_one({}, {"nombre_paciente": 1})),
            "mg_red": lambda: _doc(db.medicos_red.find_one({}, {"nombre": 1})),
            "mg_auditoria_leer": lambda: _doc(db.auditoria.find_one({}, {"accion": 1})),
            "mg_auditoria_borrar": lambda: f"{db.auditoria.delete_one({'_id': 'no-existe'}).deleted_count} borrados",
            "mg_auditoria_editar": lambda: f"{db.auditoria.update_one({'_id': 'no-existe'}, {'$set': {'accion': 'x'}}).matched_count} modificados",
        }
        with errores_mongo():
            return "Permitido → " + acciones[prueba.clave]()


def _doc(d) -> str:
    return "sin documentos" if d is None else f"documento {str(d)[:120]}"
