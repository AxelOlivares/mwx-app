# -*- coding: utf-8 -*-
"""Esquemas Pydantic v2 de la API del MWX APP.

Solo se modelan los cuerpos de entrada. Las respuestas siguen el contrato
exacto documentado en `api/main.py` (dicts JSON) para no inventar campos.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Credenciales del ejecutable + identificador de la máquina."""

    model_config = ConfigDict(extra="ignore")

    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)
    machine_id: str = Field(default="", max_length=300)


class EventoRequest(BaseModel):
    """Evento de auditoría enviado por el cliente (sin credenciales)."""

    model_config = ConfigDict(extra="ignore")

    tipo: str = Field(..., min_length=1, max_length=200)
    detalle: str = Field(default="", max_length=10000)


class CampanaAccionRequest(BaseModel):
    """Acción reportada por el ejecutable al terminar una campaña."""

    model_config = ConfigDict(extra="ignore")

    cuenta: str = Field(default="", max_length=100)
    rol: str = Field(default="", max_length=40)
    ok: bool = True
    url: str = Field(default="", max_length=4000)
    detalle: str = Field(default="", max_length=500)
    hora: str = Field(default="", max_length=60)
    indice: int = 0


class CampanaRequest(BaseModel):
    """Reporte de campaña del ejecutable (resumen + acciones exitosas)."""

    model_config = ConfigDict(extra="ignore")

    campana_id: str = Field(default="", max_length=80)
    machine_id: str = Field(default="", max_length=300)
    inicio: str = Field(default="", max_length=60)
    fin: str = Field(default="", max_length=60)
    resumen: dict = Field(default_factory=dict)
    acciones: list[CampanaAccionRequest] = Field(
        default_factory=list, max_length=5000
    )


class UsuarioAdminCreate(BaseModel):
    """Alta de un usuario del ejecutable desde MWX COORDINADOR."""

    model_config = ConfigDict(extra="ignore")

    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)
    nombre: str = Field(default="", max_length=150)
    activo: bool = True
    es_coordinador: bool = False


class EstadoUsuarioRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    activo: bool = True


class PasswordUsuarioRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    password: str = Field(..., min_length=1, max_length=200)


class CoordinadorUsuarioRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    es_coordinador: bool = False


class AsignacionesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cuenta_ids: list[int] = Field(default_factory=list, max_length=5000)


class AsignarSeccionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    seccion: str = Field(..., min_length=1, max_length=20)


class ImagenAdminItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    filename: str = Field(..., min_length=1, max_length=300)
    contenido_b64: str = Field(..., min_length=1)


class SubirImagenesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    archivos: list[ImagenAdminItem] = Field(default_factory=list, max_length=20)


class SuspenderCuentasRequest(BaseModel):
    """Cuentas que X marcó como suspendidas durante el brandeo.

    El ejecutable envía solo los usernames internos (nunca credenciales) y un
    motivo corto. El servidor solo actualiza las cuentas visibles para el
    usuario autenticado.
    """

    model_config = ConfigDict(extra="ignore")

    usuarios: list[str] = Field(..., min_length=1, max_length=500)
    motivo: str = Field(default="", max_length=500)
