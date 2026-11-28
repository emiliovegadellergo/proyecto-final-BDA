"""Catálogos (RF-03) y usuarios. Las altas son solo del administrador.

Al dar de alta un médico o cambiar sus horarios, se actualiza su perfil en
la red de MongoDB (medicos_red): PostgreSQL es la fuente oficial y Mongo
guarda la copia que usa la red de médicos.
"""
from __future__ import annotations

from collections import defaultdict

from ..errores import DatosInvalidos
from ..modelos import ROLES, Medico
from ..repositorios import CatalogoRepoPG, RedRepoMongo, UsuarioRepoPG
from .base import Servicio

DIAS = {1: "Lun", 2: "Mar", 3: "Mie", 4: "Jue", 5: "Vie", 6: "Sab", 7: "Dom"}


class CatalogoService(Servicio):
    """Lecturas para todos los roles; altas solo para admin."""

    def _leer(self, metodo: str, *args, **kw):
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return getattr(CatalogoRepoPG(conn), metodo)(*args, **kw)

    def especialidades(self): return self._leer("especialidades")
    def hospitales(self): return self._leer("hospitales")
    def consultorios(self, id_hospital=None): return self._leer("consultorios", id_hospital)
    def medicos(self, id_especialidad=None, solo_activos=True):
        return self._leer("medicos", id_especialidad, solo_activos)
    def horarios(self, id_medico=None, dia_semana=None, id_consultorio=None):
        return self._leer("horarios", id_medico, dia_semana, id_consultorio)

    # ------------------------------------------------------------- altas
    def crear_especialidad(self, nombre: str) -> int:
        self._exigir_rol("admin")
        if not nombre.strip():
            raise DatosInvalidos("El nombre es obligatorio.")
        with self.f.pg(self.sesion) as conn:
            return CatalogoRepoPG(conn).crear_especialidad(nombre)

    def crear_hospital(self, nombre, direccion, ciudad, telefono=None) -> int:
        self._exigir_rol("admin")
        if not nombre.strip():
            raise DatosInvalidos("El nombre es obligatorio.")
        with self.f.pg(self.sesion) as conn:
            return CatalogoRepoPG(conn).crear_hospital(nombre, direccion, ciudad, telefono)

    def crear_consultorio(self, id_hospital: int, numero: str, piso: int | None) -> int:
        self._exigir_rol("admin")
        if not numero.strip():
            raise DatosInvalidos("El número de consultorio es obligatorio.")
        with self.f.pg(self.sesion) as conn:
            return CatalogoRepoPG(conn).crear_consultorio(id_hospital, numero, piso)

    def crear_medico(self, m: Medico) -> int:
        self._exigir_rol("admin")
        m.validar()
        with self.f.pg(self.sesion) as conn:
            id_medico = CatalogoRepoPG(conn).crear_medico(m)
        self.sincronizar_perfil_red(id_medico)
        return id_medico

    def cambiar_activo_medico(self, id_medico: int, activo: bool) -> None:
        self._exigir_rol("admin")
        with self.f.pg(self.sesion) as conn:
            CatalogoRepoPG(conn).cambiar_activo_medico(id_medico, activo)
        self.sincronizar_perfil_red(id_medico)

    def crear_horario(self, id_medico, id_consultorio, dia_semana, hora_inicio, hora_fin) -> int:
        self._exigir_rol("admin")
        if hora_fin <= hora_inicio:
            raise DatosInvalidos("La hora de fin debe ser posterior a la de inicio.")
        with self.f.pg(self.sesion) as conn:
            id_h = CatalogoRepoPG(conn).crear_horario(id_medico, id_consultorio, dia_semana,
                                                      hora_inicio, hora_fin)
        self.sincronizar_perfil_red(id_medico)
        return id_h

    def eliminar_horario(self, id_horario: int, id_medico: int) -> None:
        self._exigir_rol("admin")
        with self.f.pg(self.sesion) as conn:
            CatalogoRepoPG(conn).eliminar_horario(id_horario)
        self.sincronizar_perfil_red(id_medico)

    def sincronizar_perfil_red(self, id_medico: int) -> None:
        """Copia nombre, especialidades y ubicaciones del médico a medicos_red."""
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            repo = CatalogoRepoPG(conn)
            m = repo.medico(id_medico)
            horarios = repo.horarios(id_medico=id_medico)
        if not m:
            return
        por_consultorio: dict[int, dict] = {}
        dias = defaultdict(set)
        for h in horarios:
            por_consultorio[h["id_consultorio"]] = {
                "hospital_id": h["id_hospital"], "hospital": h["hospital"],
                "consultorio": h["consultorio"],
            }
            dias[h["id_consultorio"]].add(h["dia_semana"])
        ubicaciones = [
            {**u, "dias": [DIAS[d] for d in sorted(dias[c])]} for c, u in por_consultorio.items()
        ]
        nombre = f"Dr(a). {m['nombre_completo']}"
        especialidades = [e.strip() for e in (m["especialidades"] or "").split(",") if e.strip()]
        RedRepoMongo(self.f.mongo(self.sesion)).upsert_perfil(id_medico, nombre, especialidades,
                                                             ubicaciones, bool(m["activo"]))


class UsuarioService(Servicio):
    roles_permitidos = ("admin",)

    def listar(self):
        with self.f.pg(self.sesion, solo_lectura=True) as conn:
            return UsuarioRepoPG(conn).listar()

    def crear(self, username: str, password: str, rol: str, id_medico: int | None) -> int:
        username = username.strip().lower()
        if rol not in ROLES:
            raise DatosInvalidos("Rol inválido.")
        if len(password) < 8:
            raise DatosInvalidos("La contraseña debe tener al menos 8 caracteres.")
        if rol == "medico" and not id_medico:
            raise DatosInvalidos("Un usuario médico debe estar ligado a un médico.")
        with self.f.pg(self.sesion) as conn:
            return UsuarioRepoPG(conn).crear(username, password, rol,
                                             id_medico if rol == "medico" else None)

    def cambiar_activo(self, id_usuario: int, activo: bool) -> None:
        if id_usuario == self.sesion.id_usuario and not activo:
            raise DatosInvalidos("No puedes desactivar tu propio usuario.")
        with self.f.pg(self.sesion) as conn:
            UsuarioRepoPG(conn).cambiar_activo(id_usuario, activo)
