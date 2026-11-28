"""Respaldos (RF-14, CU-12).

La app publicada no tiene pg_dump ni mongodump. El botón "Respaldar ahora"
deja una solicitud en respaldo_log; el contenedor ``backup`` de la VM la
sondea cada 30 s, ejecuta ambos volcados, los sube al almacenamiento remoto
con rclone y actualiza el estado. Los respaldos programados (cron) se
registran en la misma tabla.
"""
from __future__ import annotations

from ..repositorios import RespaldoRepoPG
from .base import Servicio


class RespaldoService(Servicio):
    roles_permitidos = ("admin",)

    def solicitar(self) -> list[int]:
        with self.f.pg(self.sesion) as conn:
            return RespaldoRepoPG(conn).solicitar(self.sesion.username)

    def historial(self, limite: int = 50) -> list[dict]:
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return RespaldoRepoPG(conn).historial(limite)
