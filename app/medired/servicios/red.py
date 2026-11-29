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

    def mi_grafo(self, niveles: int = 2) -> dict:
        """Red como grafo: nodos con su nivel y aristas entre ellos.

        Las conexiones "colega" son simétricas y se devuelven una sola vez
        (dirigida=False); "refiere_a" conserva su dirección. Solo se incluyen
        aristas cuyos dos extremos están dentro de los N niveles pedidos.
        """
        self._exigir_rol("medico")
        if not 1 <= niveles <= 4:
            raise DatosInvalidos("La red se consulta de 1 a 4 niveles.")
        yo = self.sesion.id_medico
        doc = self._repo.grafo(yo, niveles)
        if not doc:
            return {"nodos": [], "aristas": []}
        nodos = {yo: {**{k: doc.get(k) for k in ("_id", "nombre", "especialidades", "ubicaciones")}, "nivel": 0,
                      "conexiones": doc.get("conexiones", [])}}
        for m in doc.get("red", []):
            if m["_id"] != yo:
                nodos[m["_id"]] = m
        aristas: dict[tuple, dict] = {}
        for origen, m in nodos.items():
            for c in m.get("conexiones") or []:
                destino = c["medico_id"]
                if destino not in nodos or destino == origen:
                    continue
                if c.get("tipo") == "refiere_a":
                    aristas.setdefault((origen, destino, "refiere_a"),
                                       {"de": origen, "a": destino, "tipo": "refiere_a", "dirigida": True})
                else:
                    a, b = sorted((origen, destino))
                    aristas.setdefault((a, b, "colega"), {"de": a, "a": b, "tipo": "colega", "dirigida": False})
        for m in nodos.values():
            m.pop("conexiones", None)
        return {"nodos": sorted(nodos.values(), key=lambda m: (m["nivel"], m["nombre"])),
                "aristas": list(aristas.values())}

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
