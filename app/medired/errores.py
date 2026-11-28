"""Errores de dominio y traducción de errores de los drivers.

La interfaz solo conoce estas excepciones; cada una trae un mensaje listo para
mostrarse al usuario. Así un error de la base (restricción de exclusión,
permiso denegado, conflicto de versión...) llega a la pantalla con un texto
claro y no como un stack trace.
"""
from __future__ import annotations

from contextlib import contextmanager

import psycopg
from psycopg import errors as pgerr
from pymongo import errors as mgerr


class MediRedError(Exception):
    """Error esperado del sistema, con mensaje para el usuario."""

    titulo = "No se pudo completar la operación"

    def __init__(self, mensaje: str, detalle: str | None = None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.detalle = detalle


class CredencialesInvalidas(MediRedError):
    titulo = "Acceso denegado"


class PermisoDenegado(MediRedError):
    titulo = "Permiso denegado por la base de datos"


class HorarioOcupado(MediRedError):
    """RN-01 / RN-02: la restricción de exclusión rechazó la cita."""

    titulo = "Horario ya ocupado"


class FueraDeHorario(MediRedError):
    """RN-03."""

    titulo = "Fuera del horario del médico"


class TransicionInvalida(MediRedError):
    """RN-04."""

    titulo = "Cambio de estado no permitido"


class ConflictoVersion(MediRedError):
    """Control optimista: alguien más modificó el registro primero."""

    titulo = "El registro cambió mientras lo editabas"


class ReglaNegocio(MediRedError):
    titulo = "Regla de negocio"


class DatosInvalidos(MediRedError):
    titulo = "Datos inválidos"


class Duplicado(MediRedError):
    titulo = "Registro duplicado"


class ErrorConexion(MediRedError):
    titulo = "Sin conexión con la base de datos"


class SimulacionFalla(MediRedError):
    """Falla provocada a propósito para demostrar el rollback."""

    titulo = "Falla simulada: la transacción se revirtió"


_CONSTRAINT_MENSAJES = {
    "cita_sin_choque_medico": "El médico ya tiene una cita que se encima con ese horario (RN-01).",
    "cita_sin_choque_paciente": "El paciente ya tiene una cita que se encima con ese horario (RN-02).",
}


def traducir_pg(e: Exception) -> MediRedError:
    """Convierte una excepción de psycopg en un error de dominio."""
    diag = getattr(e, "diag", None)
    mensaje_bd = (getattr(diag, "message_primary", None) or str(e)).strip()
    constraint = getattr(diag, "constraint_name", None)

    # Los triggers y funciones de la base lanzan mensajes "RN-xx: ..." con
    # distintos SQLSTATE (check_violation, insufficient_privilege...): el
    # código de regla de negocio manda sobre el SQLSTATE.
    if mensaje_bd.upper().startswith("RN-"):
        return _por_codigo_rn(mensaje_bd)
    if isinstance(e, pgerr.InvalidAuthorizationSpecification):
        return CredencialesInvalidas("Tu sesión expiró o no es válida. Vuelve a iniciar sesión.", mensaje_bd)
    if isinstance(e, pgerr.ExclusionViolation):
        return HorarioOcupado(_CONSTRAINT_MENSAJES.get(constraint, "El horario ya está ocupado."), mensaje_bd)
    if isinstance(e, pgerr.InsufficientPrivilege):
        return PermisoDenegado(
            "Tu rol no tiene privilegio para esta operación en PostgreSQL.", mensaje_bd
        )
    if isinstance(e, pgerr.UniqueViolation):
        return Duplicado(f"Ya existe un registro con ese valor ({constraint or 'único'}).", mensaje_bd)
    if isinstance(e, (pgerr.CheckViolation, pgerr.NotNullViolation, pgerr.ForeignKeyViolation,
                      pgerr.InvalidTextRepresentation, pgerr.InvalidDatetimeFormat)):
        return DatosInvalidos(mensaje_bd, constraint)
    if isinstance(e, (pgerr.SerializationFailure, pgerr.DeadlockDetected, pgerr.LockNotAvailable)):
        return ConflictoVersion(
            "Otra transacción usaba los mismos datos; vuelve a intentarlo.", mensaje_bd
        )
    if isinstance(e, pgerr.QueryCanceled):
        return ErrorConexion("La consulta tardó demasiado y se canceló.", mensaje_bd)
    if isinstance(e, pgerr.RaiseException):
        return _por_codigo_rn(mensaje_bd)
    if isinstance(e, psycopg.OperationalError):
        return ErrorConexion("No hay conexión con PostgreSQL. Intenta de nuevo en un momento.", str(e))
    return MediRedError("Error inesperado en PostgreSQL.", mensaje_bd)


def _por_codigo_rn(mensaje: str) -> MediRedError:
    """Los triggers y funciones lanzan mensajes 'RN-xx: ...'."""
    codigo = mensaje.split(":", 1)[0].strip().upper()
    texto = mensaje.split(":", 1)[1].strip() if ":" in mensaje else mensaje
    if codigo == "RN-03":
        return FueraDeHorario(texto, mensaje)
    if codigo == "RN-04":
        return TransicionInvalida(texto, mensaje)
    if codigo in {"RN-01", "RN-02"}:
        return HorarioOcupado(texto, mensaje)
    if codigo == "RN-06":
        return PermisoDenegado(texto, mensaje)
    if codigo.startswith("RN-"):
        return ReglaNegocio(f"{codigo}: {texto}", mensaje)
    if "simulado" in mensaje.lower():
        return SimulacionFalla(
            "PostgreSQL lanzó un error después del INSERT y revirtió la transacción completa.", mensaje)
    if "credencial" in mensaje.lower() or "token" in mensaje.lower() or "sesi" in mensaje.lower():
        return CredencialesInvalidas(mensaje, mensaje)
    return ReglaNegocio(mensaje, mensaje)


def traducir_mongo(e: Exception) -> MediRedError:
    if isinstance(e, MediRedError):
        return e
    if isinstance(e, mgerr.DuplicateKeyError):
        return Duplicado("Ya existe un documento con esa llave en MongoDB.", str(e))
    if isinstance(e, (mgerr.ServerSelectionTimeoutError, mgerr.ConnectionFailure)):
        return ErrorConexion("No hay conexión con MongoDB. Intenta de nuevo en un momento.", str(e))
    if isinstance(e, mgerr.OperationFailure):
        if e.code in (13, 8000):  # Unauthorized / AtlasError
            return PermisoDenegado("Tu rol no tiene privilegio para esta operación en MongoDB.", str(e))
        if e.code == 18:
            return PermisoDenegado("MongoDB rechazó las credenciales del rol.", str(e))
        if e.code == 121:
            return DatosInvalidos("El documento no cumple la validación $jsonSchema de MongoDB.", str(e))
        if e.code == 112 or e.has_error_label("TransientTransactionError"):
            return ConflictoVersion(
                "Otra transacción modificó el mismo documento; vuelve a intentarlo.", str(e)
            )
    return MediRedError("Error inesperado en MongoDB.", str(e))


@contextmanager
def errores_pg():
    try:
        yield
    except MediRedError:
        raise
    except psycopg.Error as e:
        raise traducir_pg(e) from e


@contextmanager
def errores_mongo():
    try:
        yield
    except MediRedError:
        raise
    except mgerr.PyMongoError as e:
        raise traducir_mongo(e) from e
