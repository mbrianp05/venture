"""Esquemas de validación para envíos."""

from marshmallow import (
    EXCLUDE,
    Schema,
    ValidationError,
    fields,
    post_load,
    validate,
)

from .comun import Texto, cargar, recortar
from .paginacion import (
    PaginacionSchema,
    campo_pagina,
    campo_por_pagina,
    normalizar_paginacion,
    sin_vacios,
)

MENSAJE_SELECCION = "Selecciona al menos una factura para el envío."
MENSAJE_FACTURA = "Hay una factura inválida en la selección."
MENSAJE_ESTADO = "El estado del envío no es válido."


class EnvioCreateSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    facturas = fields.Raw(
        required=True,
        error_messages={
            "required": MENSAJE_SELECCION,
            "null": MENSAJE_SELECCION,
        },
    )
    notas = Texto(
        load_default="",
        validate=validate.Length(
            max=300, error="Las notas son demasiado largas."
        ),
    )

    @post_load
    def normalizar(self, data, **_kwargs):
        entradas = data.get("facturas")
        if not isinstance(entradas, list) or not entradas:
            raise ValidationError(MENSAJE_SELECCION, "facturas")

        codigos = []
        for entrada in entradas:
            codigo = (
                entrada.get("codigo")
                if isinstance(entrada, dict)
                else entrada
            )
            codigo = str(codigo or "").strip()
            if not codigo:
                raise ValidationError(MENSAJE_FACTURA, "facturas")
            codigos.append(codigo)

        data["facturas"] = codigos
        data["notas"] = recortar(data.get("notas"), 300)
        return data


class EstadoEnvioSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    estado = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio=MENSAJE_ESTADO,
        validate=validate.OneOf(
            ("entregado", "cancelado"), error=MENSAJE_ESTADO
        ),
        error_messages={
            "required": MENSAJE_ESTADO,
            "null": MENSAJE_ESTADO,
        },
    )


class ConsultaEnviosSchema(PaginacionSchema):
    busqueda = Texto(load_default="")
    disponibles_pagina = campo_pagina()
    disponibles_por_pagina = campo_por_pagina()


def validar_envio(datos):
    return cargar(EnvioCreateSchema(), datos)


def validar_estado_envio(datos):
    return cargar(EstadoEnvioSchema(), datos)


def validar_consulta_envios(datos):
    valores = cargar(ConsultaEnviosSchema(), sin_vacios(datos))
    normalizar_paginacion(valores, 8)
    valores["disponibles_pagina"] = valores.get("disponibles_pagina") or 1
    valores["disponibles_por_pagina"] = (
        valores.get("disponibles_por_pagina") or 8
    )
    return valores
