"""Configuración de la app.

Los valores se leen primero de los *secrets* de Streamlit (despliegue en
Streamlit Community Cloud) y, si no existen, de variables de entorno (Docker /
desarrollo local). Ninguna credencial vive en el repositorio.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from zoneinfo import ZoneInfo


def _leer(nombre: str, defecto: str | None = None) -> str | None:
    """Busca una llave en st.secrets y luego en el entorno."""
    try:
        import streamlit as st

        # load_if_toml_exists evita el aviso "No secrets found" cuando se usa .env
        if st.secrets.load_if_toml_exists() and nombre in st.secrets:
            return str(st.secrets[nombre])
    except Exception:  # sin secrets.toml o fuera de Streamlit
        pass
    return os.environ.get(nombre, defecto)


def _bool(valor: str | None) -> bool:
    return str(valor).strip().lower() in {"1", "true", "si", "sí", "yes", "on"}


def _archivo_desde_texto(nombre: str, contenido: str | None) -> str | None:
    """Los certificados pueden venir como ruta o como texto PEM (secrets).

    Si es texto PEM se escribe en un archivo temporal y se devuelve su ruta,
    porque los drivers piden una ruta.
    """
    if not contenido:
        return None
    if "-----BEGIN" not in contenido:
        return contenido  # ya es una ruta
    ruta = os.path.join(tempfile.gettempdir(), f"medired_{nombre}.pem")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(contenido)
    os.chmod(ruta, 0o600)
    return ruta


# Rol de la aplicación -> usuario de base de datos con el que se conecta.
USUARIO_BD_POR_ROL = {
    "admin": "app_admin",
    "recepcion": "app_recepcion",
    "medico": "app_medico",
}
USUARIO_BD_LOGIN = "app_login"


@dataclass(frozen=True)
class Settings:
    pg_host: str
    pg_port: int
    pg_db: str
    pg_sslmode: str
    pg_sslrootcert: str | None
    pg_passwords: dict[str, str] = field(repr=False)

    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_db: str = "medired"
    mongo_tls: bool = True
    mongo_tls_ca: str | None = None
    mongo_tls_allow_invalid_hostnames: bool = False
    mongo_passwords: dict[str, str] = field(default_factory=dict, repr=False)

    zona_horaria: ZoneInfo = ZoneInfo("America/Mexico_City")
    modo_demo: bool = True
    duracion_cita_min: int = 30
    max_intentos_login: int = 5

    def pg_conninfo(self, usuario: str) -> str:
        partes = {
            "host": self.pg_host,
            "port": str(self.pg_port),
            "dbname": self.pg_db,
            "user": usuario,
            "password": self.pg_passwords.get(usuario, ""),
            "sslmode": self.pg_sslmode,
            "connect_timeout": "8",
            "application_name": f"medired-{usuario}",
            # Ninguna sentencia de la app debe tardar más de 15 s.
            "options": "-c statement_timeout=15000 -c lock_timeout=5000",
        }
        if self.pg_sslrootcert:
            partes["sslrootcert"] = self.pg_sslrootcert
        return " ".join(f"{k}='{_escapar(v)}'" for k, v in partes.items())

    def mongo_kwargs(self, usuario: str) -> dict:
        kw: dict = {
            "host": self.mongo_host,
            "port": self.mongo_port,
            "username": usuario,
            "password": self.mongo_passwords.get(usuario, ""),
            "authSource": self.mongo_db,
            "authMechanism": "SCRAM-SHA-256",
            "directConnection": True,
            "serverSelectionTimeoutMS": 8000,
            "connectTimeoutMS": 8000,
            "maxPoolSize": 10,
            "retryWrites": True,
            "w": "majority",
            "tz_aware": True,
            "appname": f"medired-{usuario}",
        }
        if self.mongo_tls:
            kw["tls"] = True
            if self.mongo_tls_ca:
                kw["tlsCAFile"] = self.mongo_tls_ca
            if self.mongo_tls_allow_invalid_hostnames:
                kw["tlsAllowInvalidHostnames"] = True
        return kw


def _escapar(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace("'", "\\'")


@lru_cache(maxsize=1)
def cargar_settings() -> Settings:
    pg_users = ["app_login", "app_admin", "app_recepcion", "app_medico"]
    mongo_users = ["app_admin", "app_recepcion", "app_medico"]
    return Settings(
        pg_host=_leer("PG_HOST", "localhost"),
        pg_port=int(_leer("PG_PORT", "5432")),
        pg_db=_leer("PG_DB", "medired"),
        pg_sslmode=_leer("PG_SSLMODE", "require"),
        pg_sslrootcert=_archivo_desde_texto("pg_ca", _leer("PG_SSLROOTCERT")),
        pg_passwords={u: _leer(f"PG_{u.upper()}_PASSWORD", "") for u in pg_users},
        mongo_host=_leer("MONGO_HOST", "localhost"),
        mongo_port=int(_leer("MONGO_PORT", "27017")),
        mongo_db=_leer("MONGO_DB", "medired"),
        mongo_tls=_bool(_leer("MONGO_TLS", "true")),
        mongo_tls_ca=_archivo_desde_texto("mongo_ca", _leer("MONGO_TLS_CA")),
        mongo_tls_allow_invalid_hostnames=_bool(_leer("MONGO_TLS_ALLOW_INVALID_HOSTNAMES", "false")),
        mongo_passwords={u: _leer(f"MONGO_{u.upper()}_PASSWORD", "") for u in mongo_users},
        zona_horaria=ZoneInfo(_leer("TZ_APP", "America/Mexico_City")),
        modo_demo=_bool(_leer("MODO_DEMO", "true")),
        duracion_cita_min=int(_leer("DURACION_CITA_MIN", "30")),
    )
