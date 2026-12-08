"""Esquemas de validación para la administración de usuarios."""

from marshmallow import EXCLUDE, Schema, validate

from autenticacion import ROLES
from .comun import Texto, cargar
from .paginacion import PaginacionSchema, normalizar_paginacion, sin_vacios

MENSAJE_ROL = "El rol indicado no es válido."


class RolSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    rol = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio=MENSAJE_ROL,
        validate=validate.OneOf(ROLES, error=MENSAJE_ROL),
        error_messages={
            "required": MENSAJE_ROL,
            "null": MENSAJE_ROL,
        },
    )


class ConsultaUsuariosSchema(PaginacionSchema):
    busqueda = Texto(load_default="")


def validar_rol(datos):
    return cargar(RolSchema(), datos)


def validar_consulta_usuarios(datos):
    valores = cargar(ConsultaUsuariosSchema(), sin_vacios(datos))
    return normalizar_paginacion(valores, 8)
