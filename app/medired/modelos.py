"""Modelos de dominio (dataclasses) con validaciones simples.

Las validaciones de aquí son de forma (campos vacíos, rangos obvios). Las
reglas que dependen de otros registros (choques de horario, transiciones de
estado, cobro único) las aplica la base de datos, que es la autoridad.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .errores import DatosInvalidos

ROLES = ("admin", "recepcion", "medico")
ESTADOS_CITA = ("agendada", "confirmada", "atendida", "cancelada", "no_asistio")
ESTADOS_ACTIVOS = ("agendada", "confirmada")
METODOS_PAGO = ("efectivo", "tarjeta", "transferencia")
URGENCIAS = ("baja", "media", "alta")
ESTADOS_REFERENCIA = ("pendiente", "aceptada", "rechazada")
ESTADOS_CONSULTA = ("pendiente_sincronizar", "sincronizada", "reemplazada")
TIPOS_CONEXION = ("colega", "refiere_a")
SEXOS = ("F", "M")

_CURP = re.compile(r"^[A-Z]{4}\d{6}[HM][A-Z]{5}[0-9A-Z]\d$")
_CIE10 = re.compile(r"^[A-Z]\d{2}(\.[0-9A-Z]{1,4})?$")


@dataclass(frozen=True)
class Sesion:
    """Usuario autenticado. El token lo firma PostgreSQL (fn_autenticar)."""

    id_usuario: int
    username: str
    rol: str
    id_medico: int | None
    token: str
    nombre: str = ""

    @property
    def es_medico(self) -> bool:
        return self.rol == "medico"


@dataclass
class Paciente:
    curp: str
    nombre: str
    apellidos: str
    fecha_nacimiento: date
    sexo: str
    telefono: str | None = None
    email: str | None = None
    id_paciente: int | None = None

    def validar(self) -> "Paciente":
        self.curp = (self.curp or "").strip().upper()
        self.nombre = (self.nombre or "").strip()
        self.apellidos = (self.apellidos or "").strip()
        if not _CURP.match(self.curp):
            raise DatosInvalidos("La CURP no tiene el formato válido de 18 caracteres.")
        if not self.nombre or not self.apellidos:
            raise DatosInvalidos("Nombre y apellidos son obligatorios.")
        if self.fecha_nacimiento > date.today():
            raise DatosInvalidos("La fecha de nacimiento no puede ser futura.")
        if self.sexo not in SEXOS:
            raise DatosInvalidos("Sexo inválido.")
        if self.email and "@" not in self.email:
            raise DatosInvalidos("El email no es válido.")
        return self

    @property
    def nombre_completo(self) -> str:
        return f"{self.nombre} {self.apellidos}"


@dataclass
class Medico:
    cedula_profesional: str
    nombre: str
    apellidos: str
    email: str
    telefono: str | None = None
    activo: bool = True
    especialidades: list[int] = field(default_factory=list)
    id_medico: int | None = None

    def validar(self) -> "Medico":
        if not self.cedula_profesional.strip() or not self.nombre.strip() or not self.apellidos.strip():
            raise DatosInvalidos("Cédula, nombre y apellidos son obligatorios.")
        if "@" not in (self.email or ""):
            raise DatosInvalidos("El email no es válido.")
        if not self.especialidades:
            raise DatosInvalidos("Elige al menos una especialidad.")
        return self

    @property
    def nombre_completo(self) -> str:
        return f"{self.nombre} {self.apellidos}"


@dataclass
class Cita:
    id_paciente: int
    id_medico: int
    id_consultorio: int
    id_especialidad: int
    inicio: datetime
    fin: datetime
    motivo: str = ""
    estado: str = "agendada"
    version: int = 1
    id_cita: int | None = None

    def validar(self) -> "Cita":
        if self.inicio.tzinfo is None or self.fin.tzinfo is None:
            raise DatosInvalidos("Las fechas de la cita deben llevar zona horaria.")
        if self.fin <= self.inicio:
            raise DatosInvalidos("La hora de fin debe ser posterior a la de inicio.")
        if self.estado not in ESTADOS_CITA:
            raise DatosInvalidos("Estado de cita inválido.")
        return self


@dataclass
class Diagnostico:
    cie10: str
    descripcion: str

    def validar(self) -> "Diagnostico":
        self.cie10 = self.cie10.strip().upper()
        if not _CIE10.match(self.cie10):
            raise DatosInvalidos(f"Código CIE-10 inválido: {self.cie10}")
        if not self.descripcion.strip():
            raise DatosInvalidos("Cada diagnóstico necesita descripción.")
        return self


SIGNOS_VITALES = {  # campo: (etiqueta, mínimo, máximo) — mismos rangos que el $jsonSchema
    "ta_sistolica": ("TA sistólica (mmHg)", 40, 300),
    "ta_diastolica": ("TA diastólica (mmHg)", 20, 200),
    "fc": ("FC (lpm)", 20, 250),
    "fr": ("FR (rpm)", 5, 80),
    "temp_c": ("Temperatura (°C)", 30, 45),
    "spo2": ("SpO₂ (%)", 50, 100),
    "peso_kg": ("Peso (kg)", 0.3, 400),
    "talla_cm": ("Talla (cm)", 20, 250),
}
TIPOS_ESTUDIO = ("laboratorio", "imagen", "gabinete")


@dataclass
class NotaConsulta:
    """Datos que el médico captura al atender (formato SOAP)."""

    subjetivo: str
    objetivo: str
    analisis: str
    plan: str
    signos_vitales: dict[str, float] = field(default_factory=dict)
    diagnosticos: list[Diagnostico] = field(default_factory=list)
    receta: list[dict[str, str]] = field(default_factory=list)
    estudios: list[dict[str, str]] = field(default_factory=list)
    campos_especialidad: dict[str, Any] = field(default_factory=dict)

    def validar(self) -> "NotaConsulta":
        for campo in ("subjetivo", "objetivo", "analisis", "plan"):
            valor = (getattr(self, campo) or "").strip()
            if not valor:
                raise DatosInvalidos(f"La nota SOAP necesita la sección «{campo}».")
            setattr(self, campo, valor)
        if not self.diagnosticos:
            raise DatosInvalidos("Registra al menos un diagnóstico CIE-10.")
        for d in self.diagnosticos:
            d.validar()
        for k, v in self.signos_vitales.items():
            etiqueta, minimo, maximo = SIGNOS_VITALES[k]
            if not minimo <= v <= maximo:
                raise DatosInvalidos(f"{etiqueta} fuera de rango ({minimo}–{maximo}).")
        for r in self.receta:
            if not all((r.get(k) or "").strip() for k in ("medicamento", "dosis", "frecuencia")):
                raise DatosInvalidos("Cada medicamento necesita nombre, dosis y frecuencia.")
        for e in self.estudios:
            if e.get("tipo") not in TIPOS_ESTUDIO or not (e.get("nombre") or "").strip():
                raise DatosInvalidos("Cada estudio necesita tipo (laboratorio, imagen, gabinete) y nombre.")
        return self

    def a_documento(self) -> dict[str, Any]:
        return {
            "signos_vitales": {k: float(v) for k, v in self.signos_vitales.items()},
            "nota": {
                "subjetivo": self.subjetivo,
                "objetivo": self.objetivo,
                "analisis": self.analisis,
                "plan": self.plan,
            },
            "diagnosticos": [{"cie10": d.cie10, "descripcion": d.descripcion} for d in self.diagnosticos],
            "receta": [{k: str(v).strip() for k, v in r.items() if str(v or "").strip()} for r in self.receta],
            "estudios": [{"tipo": e["tipo"], "nombre": e["nombre"].strip()} for e in self.estudios],
            "campos_especialidad": self.campos_especialidad,
        }


@dataclass
class Referencia:
    paciente_id: int
    de_medico_id: int
    a_medico_id: int
    motivo: str
    urgencia: str = "media"

    def validar(self) -> "Referencia":
        if self.de_medico_id == self.a_medico_id:
            raise DatosInvalidos("No puedes referirte un paciente a ti mismo.")
        if not self.motivo.strip():
            raise DatosInvalidos("El motivo de la referencia es obligatorio.")
        if self.urgencia not in URGENCIAS:
            raise DatosInvalidos("Urgencia inválida.")
        return self
