"""Pruebas de integración contra el docker-compose de infra/ (bases reales).

    cd infra && docker compose up -d postgres mongo
    cd .. && python -m pytest app/tests -v

Leen las contraseñas de infra/.env y la CA de infra/certs/ca.crt. Si las
bases no responden, las pruebas se saltan.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "app"))


def _cargar_env() -> None:
    env = RAIZ / "infra" / ".env"
    if env.exists():
        for linea in env.read_text().splitlines():
            linea = linea.split("#", 1)[0].strip()
            if "=" in linea:
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
    ca = str(RAIZ / "infra" / "certs" / "ca.crt")
    os.environ.setdefault("PG_HOST", "localhost")
    os.environ.setdefault("PG_SSLMODE", "verify-full")
    os.environ.setdefault("PG_SSLROOTCERT", ca)
    os.environ.setdefault("MONGO_HOST", "localhost")
    os.environ.setdefault("MONGO_TLS_CA", ca)
    os.environ.setdefault("MODO_DEMO", "true")


_cargar_env()

from medired.conexion import ConexionFactory  # noqa: E402
from medired.servicios import AuthService  # noqa: E402

DEMO_PW = os.environ.get("MEDIRED_DEMO_PASSWORD", "MediRed2026!")


@pytest.fixture(scope="session")
def fabrica():
    f = ConexionFactory()
    try:
        AuthService(f).iniciar_sesion("admin", DEMO_PW)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"Bases no disponibles: {e}")
    yield f
    f.cerrar()


@pytest.fixture(scope="session")
def login(fabrica):
    cache = {}

    def _login(usuario: str):
        if usuario not in cache:
            cache[usuario] = AuthService(fabrica).iniciar_sesion(usuario, DEMO_PW)
        return cache[usuario]

    return _login
