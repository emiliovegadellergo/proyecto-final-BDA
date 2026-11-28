"""Red de médicos (RF-09, RF-11, CU-10) sobre MongoDB con $graphLookup."""
from __future__ import annotations

from ..errores import DatosInvalidos
from ..modelos import TIPOS_CONEXION
from ..repositorios import RedRepoMongo
from .base import Servicio


class RedService(Servicio):
    roles_permitidos = ("medico", "admin", "recepcion")

    @property
    def _repo(self) -> RedRepoMongo:
        return RedRepoMongo(self.f.mongo(self.sesion))

    def perfil(self, medico_id: int | None = None):
        return self._repo.perfil(medico_id or self.sesion.id_medico)

    def mi_red(self, niveles: int = 2, especialidad: str | None = None,
               hospital_id: int | None = None) -> list[dict]:
        self._exigir_rol("medico")
        if not 1 <= niveles <= 4:
            raise DatosInvalidos("La red se consulta de 1 a 4 niveles.")
        return self._repo.red(self.sesion.id_medico, niveles, especialidad, hospital_id)

    def especialistas(self, especialidad: str, hospital_id: int | None = None) -> list[dict]:
        return self._repo.especialistas(especialidad, hospital_id)

    def especialidades(self) -> list[str]:
        return self._repo.especialidades()

    def directorio(self) -> list[dict]:
        return self._repo.todos()

    def conectar(self, a_medico_id: int, tipo: str = "colega") -> bool:
        self._exigir_rol("medico")
        if tipo not in TIPOS_CONEXION:
            raise DatosInvalidos("Tipo de conexión inválido.")
        return self._repo.conectar(self.sesion.id_medico, a_medico_id, tipo)
