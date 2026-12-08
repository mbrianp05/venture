"""Esquemas de validación para productos, fotos y descuentos."""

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

from .comun import Texto, cargar, finito, recortar

MAX_FOTOS = 8
MAX_NOMBRE = 120
MAX_UNIDAD = 30
MAX_CATEGORIA = 60

MENSAJE_PRECIO = "El precio debe ser mayor a cero."
MENSAJE_STOCK = "El stock debe ser un número entero."
MENSAJE_DESCUENTO = (
    "El descuento debe incluir un porcentaje y un periodo."
)
MENSAJE_PORCENTAJE = (
    "El porcentaje de descuento debe estar entre 0 y 100."
)


def _fecha_descuento(etiqueta):
    return {
        "required": f"La fecha de {etiqueta} del descuento no es válida.",
        "null": f"La fecha de {etiqueta} del descuento no es válida.",
        "invalid": f"La fecha de {etiqueta} del descuento no es válida.",
        "format": f"La fecha de {etiqueta} del descuento no es válida.",
    }


class DescuentoSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    def load(self, data, *, many=None, partial=None, unknown=None):
        # El descuento siempre se reemplaza completo: aunque el producto se
        # actualice de forma parcial, aquí se exigen todas sus fechas.
        return super().load(
            data, many=many, partial=False, unknown=unknown
        )

    porcentaje = fields.Float(
        required=True,
        validate=[
            validate.Range(
                min=0,
                min_inclusive=False,
                max=100,
                max_inclusive=False,
                error=MENSAJE_PORCENTAJE,
            ),
            finito(MENSAJE_PORCENTAJE),
        ],
        error_messages={
            "required": "El porcentaje de descuento debe ser un número.",
            "null": "El porcentaje de descuento debe ser un número.",
            "invalid": "El porcentaje de descuento debe ser un número.",
        },
    )
    desde = fields.Date(
        required=True,
        format="iso",
        error_messages=_fecha_descuento("inicio"),
    )
    hasta = fields.Date(
        required=True,
        format="iso",
        error_messages=_fecha_descuento("fin"),
    )

    @validates_schema
    def validar_periodo(self, data, **_kwargs):
        desde = data.get("desde")
        hasta = data.get("hasta")
        if desde and hasta and desde > hasta:
            raise ValidationError(
                "La fecha de fin debe ser igual o posterior al inicio.",
                "hasta",
            )

    @post_load
    def normalizar(self, data, **_kwargs):
        return {
            "porcentaje": round(float(data["porcentaje"]), 2),
            "desde": data["desde"].isoformat(),
            "hasta": data["hasta"].isoformat(),
        }


def _limpiar_fotos(valor):
    if not isinstance(valor, list):
        return []
    return [url for url in valor if isinstance(url, str) and url]


class ProductoSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    nombre = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio="El nombre no puede estar vacío.",
        validate=validate.Length(
            max=MAX_NOMBRE, error="El nombre es demasiado largo."
        ),
        error_messages={
            "required": "El nombre no puede estar vacío.",
            "null": "El nombre no puede estar vacío.",
        },
    )
    precio = fields.Float(
        required=True,
        validate=[
            validate.Range(
                min=0,
                min_inclusive=False,
                error=MENSAJE_PRECIO,
            ),
            finito(MENSAJE_PRECIO),
        ],
        error_messages={
            "required": "El precio debe ser un número.",
            "null": "El precio debe ser un número.",
            "invalid": "El precio debe ser un número.",
        },
    )
    stock = fields.Integer(
        load_default=0,
        validate=[
            validate.Range(min=0, error="El stock no puede ser negativo."),
            finito(MENSAJE_STOCK),
        ],
        error_messages={
            "null": MENSAJE_STOCK,
            "invalid": MENSAJE_STOCK,
        },
    )
    unidad_medida = Texto(
        load_default="unidad",
        validate=validate.Length(
            max=MAX_UNIDAD, error="La unidad es demasiado larga."
        ),
    )
    descripcion = Texto(load_default="")
    categoria = Texto(load_default="")
    fotos = fields.Raw(load_default=list)
    descuento = fields.Nested(
        DescuentoSchema,
        allow_none=True,
        load_default=None,
        error_messages={
            "type": MENSAJE_DESCUENTO,
            "null": MENSAJE_DESCUENTO,
        },
    )
    reposicion_pendiente = fields.Boolean(
        load_default=False,
        error_messages={"invalid": "El aviso de reposición no es válido."},
    )

    @pre_load
    def normalizar_entrada(self, data, **_kwargs):
        if not isinstance(data, dict):
            return {}

        data = dict(data)

        if "descuento" in data and data.get("descuento") in (None, "", {}):
            data["descuento"] = None

        if "fotos" in data and not isinstance(data["fotos"], list):
            data.pop("fotos", None)
            if data.get("foto"):
                data["fotos"] = [data["foto"]]
        elif "fotos" not in data and data.get("foto"):
            data["fotos"] = [data["foto"]]

        return data

    @post_load
    def normalizar_salida(self, data, **_kwargs):
        if "unidad_medida" in data and not data["unidad_medida"]:
            data["unidad_medida"] = "unidad"
        if "categoria" in data:
            data["categoria"] = recortar(data["categoria"], MAX_CATEGORIA)
        if "fotos" in data:
            data["fotos"] = _limpiar_fotos(data["fotos"])
        return data


def validar_producto(datos):
    return cargar(ProductoSchema(), datos)


def validar_producto_update(datos):
    return cargar(ProductoSchema(), datos, partial=True)
