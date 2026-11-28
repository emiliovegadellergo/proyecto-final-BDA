"""Capa de repositorios: la única que habla con las bases de datos."""
from .mongo import (AuditoriaRepoMongo, ConsultaRepoMongo, ExpedienteRepoMongo,  # noqa: F401
                    RedRepoMongo, ReferenciaRepoMongo, ReporteRepoMongo)
from .postgres import (CatalogoRepoPG, CitaRepoPG, CobroRepoPG, PacienteRepoPG,  # noqa: F401
                       ReporteRepoPG, RespaldoRepoPG, UsuarioRepoPG)
