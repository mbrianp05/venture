"""Esquemas de validación para la configuración de la tienda."""

from marshmallow import EXCLUDE, Schema, ValidationError, fields

from .comun import cargar, finito

MAX_COSTO_ENVIO = 1_000_000
MENSAJE_COSTO = "El costo de envío debe ser un número."


def _costo_valido(value):
    if value < 0:
        raise ValidationError("El costo de envío no puede ser negativo.")
    if value > MAX_COSTO_ENVIO:
        raise ValidationError("El costo de envío es demasiado alto.")


class ConfigSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    costo_envio = fields.Float(
        required=True,
        validate=[_costo_valido, finito(MENSAJE_COSTO)],
        error_messages={
            "required": MENSAJE_COSTO,
            "null": MENSAJE_COSTO,
            "invalid": MENSAJE_COSTO,
        },
    )


def validar_config(datos):
    return cargar(ConfigSchema(), datos)
