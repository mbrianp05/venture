"""Utilidades compartidas por los esquemas de validación del backend.

Los esquemas usan Marshmallow y viven en este paquete. `cargar()` convierte
los errores de Marshmallow en `ErrorValidacion`, que `app.py` traduce a una
respuesta JSON 400 con el detalle por campo.
"""

import math

from marshmallow import ValidationError, fields

from texto import sin_etiquetas


def _primer_mensaje(detalle):
    if isinstance(detalle, (list, tuple)):
        return str(detalle[0]) if detalle else "Dato inválido."
    return str(detalle)


def aplanar_errores(mensajes, prefijo=""):
    """Convierte el árbol de errores de Marshmallow en ``{campo: mensaje}``."""
    errores = {}

    if isinstance(mensajes, dict):
        for campo, detalle in mensajes.items():
            nombre = f"{prefijo}.{campo}" if prefijo else str(campo)
            if campo == "_schema":
                errores[prefijo or "_schema"] = _primer_mensaje(detalle)
            elif isinstance(detalle, dict):
                errores.update(aplanar_errores(detalle, nombre))
            else:
                errores[nombre] = _primer_mensaje(detalle)
    else:
        errores[prefijo or "_schema"] = _primer_mensaje(mensajes)

    return errores


class ErrorValidacion(Exception):
    """Error de validación con el primer mensaje y el detalle por campo."""

    def __init__(self, mensajes):
        self.mensajes = mensajes
        self.campos = aplanar_errores(mensajes)
        self.mensaje = next(
            iter(self.campos.values()), "Revisa los datos ingresados."
        )
        super().__init__(self.mensaje)


def cargar(esquema, datos, **opciones):
    """Valida ``datos`` con ``esquema``; lanza ``ErrorValidacion`` si falla."""
    if not isinstance(datos, dict):
        datos = {}

    try:
        return esquema.load(datos, **opciones)
    except ValidationError as error:
        raise ErrorValidacion(error.messages) from error


class Texto(fields.String):
    """Texto libre normalizado: sin HTML, sin espacios externos y no vacío."""

    default_error_messages = {"invalid": "Debe ser texto."}

    def __init__(
        self,
        *,
        obligatorio=False,
        mensaje_vacio="Este campo es obligatorio.",
        **kwargs,
    ):
        self.obligatorio = obligatorio
        self.mensaje_vacio = mensaje_vacio
        super().__init__(**kwargs)

    def deserialize(self, value, attr=None, data=None, **kwargs):
        # `null` se trata como texto vacío; así los campos opcionales quedan
        # en "" y los obligatorios caen en `mensaje_vacio`.
        if value is None:
            value = ""
        return super().deserialize(value, attr, data, **kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        if not isinstance(value, str):
            raise ValidationError(self.error_messages["invalid"])

        value = sin_etiquetas(value).strip()
        if self.obligatorio and not value:
            raise ValidationError(self.mensaje_vacio)
        return value


def finito(mensaje):
    """Validador reutilizable para rechazar NaN e infinito."""

    def _validar(value):
        if not math.isfinite(value):
            raise ValidationError(mensaje)

    return _validar


def recortar(valor, maximo):
    """Recorta un texto al máximo permitido por la columna de la base."""
    return str(valor or "")[:maximo]
