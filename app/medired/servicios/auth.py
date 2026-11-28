"""Inicio de sesión.

La contraseña se valida dentro de PostgreSQL (fn_autenticar con pgcrypto y
bcrypt) usando el usuario de BD app_login, que solo puede ejecutar esa
función. La base devuelve un token firmado con HMAC que luego abre la sesión
en cada conexión del rol (fn_abrir_sesion), y del que dependen las políticas
RLS. La app nunca guarda la contraseña.
"""
from __future__ import annotations

import time
from dataclasses import replace

from ..conexion import ConexionFactory
from ..errores import CredencialesInvalidas
from ..modelos import ROLES, Sesion
from ..repositorios import CatalogoRepoPG, UsuarioRepoPG


class AuthService:
    def __init__(self, fabrica: ConexionFactory):
        self.f = fabrica

    def iniciar_sesion(self, username: str, password: str) -> Sesion:
        username = (username or "").strip().lower()
        if not username or not password:
            raise CredencialesInvalidas("Escribe usuario y contraseña.")
        with self.f.pg_login() as conn:
            fila = UsuarioRepoPG(conn).autenticar(username, password)
        if not fila or fila["rol"] not in ROLES:
            time.sleep(0.8)  # frena ataques de fuerza bruta
            raise CredencialesInvalidas("Usuario o contraseña incorrectos, o usuario inactivo.")
        sesion = Sesion(
            id_usuario=fila["id_usuario"],
            username=fila["username"],
            rol=fila["rol"],
            id_medico=fila["id_medico"],
            token=fila["token"],
            nombre=fila["username"],
        )
        if sesion.es_medico and sesion.id_medico:
            with self.f.pg(sesion, solo_lectura=True) as conn:
                m = CatalogoRepoPG(conn).medico(sesion.id_medico)
            if m:
                sesion = replace(sesion, nombre=f"Dr(a). {m['nombre_completo']}")
        return sesion
