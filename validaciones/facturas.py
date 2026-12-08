"""Esquemas de validación para facturas y sus datos de entrega."""

from marshmallow import (
    EXCLUDE,
    Schema,
    ValidationError,
    fields,
    post_load,
    pre_load,
    validate,
    validates_schema,
)

from models import ESTADOS_FACTURA
from .comun import Texto, cargar, recortar
from .paginacion import PaginacionSchema, normalizar_paginacion, sin_vacios

MENSAJE_ARTICULO = "Hay un artículo inválido en la factura."
MENSAJE_CANTIDAD = "Las cantidades deben ser números enteros positivos."
MENSAJE_ENVIO = "Los datos de envío no son válidos."
MENSAJE_DIRECCION = "Escribe la dirección de entrega."
MENSAJE_ESTADO = "El estado indicado no es válido."
MENSAJE_FECHA = "La fecha indicada no es válida."
MENSAJE_PERIODO = "La fecha inicial no puede ser posterior a la final."
MENSAJE_SUBTOTAL = "El subtotal mínimo debe ser un número mayor o igual a cero."
MENSAJE_ALCANCE = "El alcance debe ser «todas» o «mias»."


def _cantidad_positiva(value):
    if isinstance(value, bool) or value <= 0:
        raise ValidationError(MENSAJE_CANTIDAD)


class EnvioSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    a_domicilio = fields.Boolean(
        load_default=False,
        error_messages={"invalid": MENSAJE_ENVIO},
    )
    ubicacion = Texto(load_default="")
    direccion = Texto(load_default="")

    @post_load
    def normalizar(self, data, **_kwargs):
        if not data.get("a_domicilio"):
            return {"a_domicilio": False, "ubicacion": "", "direccion": ""}

        direccion = data.get("direccion") or ""
        if not direccion:
            raise ValidationError(MENSAJE_DIRECCION, "direccion")

        return {
            "a_domicilio": True,
            "ubicacion": "",
            "direccion": recortar(direccion, 200),
        }


class ProductoRefSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    nombre = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio=MENSAJE_ARTICULO,
        error_messages={
            "required": MENSAJE_ARTICULO,
            "null": MENSAJE_ARTICULO,
        },
    )


class FacturaItemSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    producto = fields.Nested(
        ProductoRefSchema,
        required=True,
        error_messages={
            "required": MENSAJE_ARTICULO,
            "null": MENSAJE_ARTICULO,
            "type": MENSAJE_ARTICULO,
        },
    )
    cantidad = fields.Integer(
        required=True,
        strict=True,
        validate=[_cantidad_positiva],
        error_messages={
            "required": MENSAJE_CANTIDAD,
            "null": MENSAJE_CANTIDAD,
            "invalid": MENSAJE_CANTIDAD,
        },
    )


class FacturaSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    items = fields.List(
        fields.Nested(
            FacturaItemSchema,
            error_messages={"type": MENSAJE_ARTICULO},
        ),
        required=True,
        validate=validate.Length(
            min=1, error="La factura no tiene artículos."
        ),
        error_messages={
            "required": "La factura no tiene artículos.",
            "null": "La factura no tiene artículos.",
            "invalid": "La factura no tiene artículos.",
        },
    )
    envio = fields.Nested(
        EnvioSchema,
        allow_none=True,
        error_messages={
            "required": MENSAJE_ENVIO,
            "null": MENSAJE_ENVIO,
            "type": MENSAJE_ENVIO,
        },
    )

    @pre_load
    def preparar_envio(self, data, **_kwargs):
        if not isinstance(data, dict):
            return {}

        data = dict(data)
        if data.get("envio") in (None, "", {}):
            data["envio"] = {}
        return data

    @post_load
    def aplanar_items(self, data, **_kwargs):
        data["items"] = [
            {
                "nombre": item["producto"]["nombre"],
                "cantidad": item["cantidad"],
            }
            for item in data["items"]
        ]
        return data


class EstadoFacturaSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    estado = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio=MENSAJE_ESTADO,
        validate=validate.OneOf(ESTADOS_FACTURA, error=MENSAJE_ESTADO),
        error_messages={
            "required": MENSAJE_ESTADO,
            "null": MENSAJE_ESTADO,
        },
    )
    motivo_cancelacion = Texto(
        load_default="",
        validate=validate.Length(
            max=300, error="El motivo es demasiado largo."
        ),
    )
    usuario = Texto(load_default="")

    @pre_load
    def aceptar_alias(self, data, **_kwargs):
        if not isinstance(data, dict):
            return {}

        data = dict(data)
        if not data.get("motivo_cancelacion") and data.get("motivo"):
            data["motivo_cancelacion"] = data["motivo"]
        return data

    @post_load
    def normalizar(self, data, **_kwargs):
        data["motivo"] = data.pop("motivo_cancelacion", "")
        return data


class ConsultaFacturasSchema(PaginacionSchema):
    busqueda = Texto(load_default="")
    codigo = Texto(load_default="")
    desde = fields.Date(
        load_default=None,
        allow_none=True,
        format="iso",
        error_messages={
            "invalid": MENSAJE_FECHA,
            "format": MENSAJE_FECHA,
            "null": MENSAJE_FECHA,
        },
    )
    hasta = fields.Date(
        load_default=None,
        allow_none=True,
        format="iso",
        error_messages={
            "invalid": MENSAJE_FECHA,
            "format": MENSAJE_FECHA,
            "null": MENSAJE_FECHA,
        },
    )
    subtotal_min = fields.Float(
        load_default=None,
        allow_none=True,
        validate=validate.Range(min=0, error=MENSAJE_SUBTOTAL),
        error_messages={
            "invalid": MENSAJE_SUBTOTAL,
            "null": MENSAJE_SUBTOTAL,
        },
    )
    alcance = Texto(
        load_default="todas",
        validate=validate.OneOf(
            ("todas", "mias"), error=MENSAJE_ALCANCE
        ),
    )

    @validates_schema
    def validar_periodo(self, data, **_kwargs):
        desde = data.get("desde")
        hasta = data.get("hasta")
        if desde and hasta and desde > hasta:
            raise ValidationError(MENSAJE_PERIODO, "hasta")


def validar_factura(datos):
    return cargar(FacturaSchema(), datos)


def validar_estado_factura(datos):
    return cargar(EstadoFacturaSchema(), datos)


def validar_consulta_facturas(datos):
    valores = cargar(ConsultaFacturasSchema(), sin_vacios(datos))
    return normalizar_paginacion(valores, 9)
