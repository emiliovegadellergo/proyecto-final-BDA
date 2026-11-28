"""ConexionFactory: entrega la conexión de cada base con el usuario del rol.

Cada rol de la app (admin, recepcion, medico) abre sus conexiones con su
propio usuario de base de datos (app_admin, app_recepcion, app_medico), así
que aunque la app tuviera un error, la base sigue negando lo que el rol no
puede hacer. Solo el login usa app_login, que únicamente puede ejecutar
fn_autenticar.

PostgreSQL: un pool pequeño por usuario de BD. Al tomar una conexión, la
primera sentencia de la transacción es ``fn_abrir_sesion(token)``: la base
valida el token firmado y fija app.id_usuario / app.id_medico, de los que
dependen las políticas de seguridad por fila (RLS).

MongoDB: un MongoClient por usuario de BD (el cliente ya es un pool) y un
helper para transacciones multi-documento con write concern majority y read
concern snapshot.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator, TypeVar

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pymongo import MongoClient
from pymongo.client_session import ClientSession
from pymongo.database import Database
from pymongo.read_concern import ReadConcern
from pymongo.read_preferences import ReadPreference
from pymongo.write_concern import WriteConcern

from .config import USUARIO_BD_LOGIN, USUARIO_BD_POR_ROL, Settings, cargar_settings
from .errores import errores_mongo, errores_pg
from .modelos import Sesion

T = TypeVar("T")

NIVELES_AISLAMIENTO = {
    "read committed": "READ COMMITTED",
    "repeatable read": "REPEATABLE READ",
    "serializable": "SERIALIZABLE",
}


class ConexionFactory:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or cargar_settings()
        self._pools: dict[str, ConnectionPool] = {}
        self._clientes: dict[str, MongoClient] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ PostgreSQL
    def _pool(self, usuario_bd: str) -> ConnectionPool:
        with self._lock:
            pool = self._pools.get(usuario_bd)
            if pool is None:
                pool = ConnectionPool(
                    conninfo=self.settings.pg_conninfo(usuario_bd),
                    min_size=0,
                    max_size=4 if usuario_bd != USUARIO_BD_LOGIN else 2,
                    timeout=10,
                    max_idle=300,
                    kwargs={"row_factory": dict_row, "autocommit": False},
                    check=ConnectionPool.check_connection,
                    name=f"pool-{usuario_bd}",
                    open=True,
                )
                self._pools[usuario_bd] = pool
            return pool

    @contextmanager
    def pg(
        self,
        sesion: Sesion,
        aislamiento: str = "read committed",
        solo_lectura: bool = False,
    ) -> Iterator[psycopg.Connection]:
        """Una transacción de PostgreSQL con el usuario de BD del rol.

        Al salir del bloque sin excepción se hace COMMIT; con excepción,
        ROLLBACK (lo hace el pool). Los errores se traducen a errores de
        dominio.
        """
        usuario_bd = USUARIO_BD_POR_ROL[sesion.rol]
        nivel = NIVELES_AISLAMIENTO[aislamiento.lower()]
        with errores_pg():
            with self._pool(usuario_bd).connection() as conn:
                modo = " READ ONLY" if solo_lectura else ""
                conn.execute(f"SET TRANSACTION ISOLATION LEVEL {nivel}{modo}")
                conn.execute("SELECT fn_abrir_sesion(%s)", (sesion.token,))
                yield conn

    @contextmanager
    def pg_login(self) -> Iterator[psycopg.Connection]:
        with errores_pg():
            with self._pool(USUARIO_BD_LOGIN).connection() as conn:
                yield conn

    # --------------------------------------------------------------- MongoDB
    def _cliente(self, usuario_bd: str) -> MongoClient:
        with self._lock:
            cliente = self._clientes.get(usuario_bd)
            if cliente is None:
                cliente = MongoClient(**self.settings.mongo_kwargs(usuario_bd))
                self._clientes[usuario_bd] = cliente
            return cliente

    def mongo(self, sesion: Sesion) -> Database:
        cliente = self._cliente(USUARIO_BD_POR_ROL[sesion.rol])
        return cliente.get_database(
            self.settings.mongo_db,
            write_concern=WriteConcern("majority", wtimeout=10000),
            read_preference=ReadPreference.PRIMARY,
        )

    def mongo_tx(self, sesion: Sesion, operacion: Callable[[ClientSession, Database], T]) -> T:
        """Ejecuta ``operacion`` dentro de una transacción multi-documento.

        with_transaction reintenta automáticamente errores transitorios (por
        ejemplo, un conflicto de escritura con otra transacción). Los
        conflictos de versión del control optimista se lanzan como
        ConflictoVersion y no se reintentan.
        """
        cliente = self._cliente(USUARIO_BD_POR_ROL[sesion.rol])
        db = self.mongo(sesion)
        with errores_mongo():
            with cliente.start_session() as s:
                return s.with_transaction(
                    lambda sess: operacion(sess, db),
                    read_concern=ReadConcern("snapshot"),
                    write_concern=WriteConcern("majority", wtimeout=10000),
                    read_preference=ReadPreference.PRIMARY,
                    max_commit_time_ms=10000,
                )

    # ----------------------------------------------------------------- Salud
    def salud(self, sesion: Sesion) -> dict[str, Any]:
        """Comprueba ambas bases con el usuario del rol (para la portada)."""
        estado: dict[str, Any] = {}
        try:
            with self.pg(sesion, solo_lectura=True) as conn:
                fila = conn.execute(
                    "SELECT current_user AS usuario, version() AS version, "
                    "inet_server_addr()::text AS servidor, "
                    "(SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()) AS ssl"
                ).fetchone()
            estado["postgres"] = {"ok": True, **fila}
        except Exception as e:  # noqa: BLE001 - se muestra en la UI
            estado["postgres"] = {"ok": False, "error": getattr(e, "mensaje", str(e))}
        try:
            db = self.mongo(sesion)
            with errores_mongo():
                info = db.command("connectionStatus")
                hello = db.command("hello")
            usuario = (info.get("authInfo", {}).get("authenticatedUsers") or [{}])[0].get("user")
            estado["mongo"] = {
                "ok": True,
                "usuario": usuario,
                "replica_set": hello.get("setName"),
                "primario": hello.get("isWritablePrimary"),
                "tls": self.settings.mongo_tls,
            }
        except Exception as e:  # noqa: BLE001
            estado["mongo"] = {"ok": False, "error": getattr(e, "mensaje", str(e))}
        return estado

    def cerrar(self) -> None:
        for pool in self._pools.values():
            pool.close()
        for cliente in self._clientes.values():
            cliente.close()
        self._pools.clear()
        self._clientes.clear()

