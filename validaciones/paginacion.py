"""Esquemas y utilidades comunes para listados paginados."""

from marshmallow import EXCLUDE, Schema, fields, validate

POR_PAGINA_MAX = 50

MENSAJE_PAGINA = "La página debe ser un número entero mayor o igual a 1."
MENSAJE_POR_PAGINA = (
    f"El tamaño de página debe ser un número entero entre 1 y "
    f"{POR_PAGINA_MAX}."
)


def campo_pagina():
    return fields.Integer(
        validate=validate.Range(min=1, error=MENSAJE_PAGINA),
        error_messages={
            "invalid": MENSAJE_PAGINA,
            "null": MENSAJE_PAGINA,
        },
    )


def campo_por_pagina():
    return fields.Integer(
        validate=validate.Range(
            min=1, max=POR_PAGINA_MAX, error=MENSAJE_POR_PAGINA
        ),
        error_messages={
            "invalid": MENSAJE_POR_PAGINA,
            "null": MENSAJE_POR_PAGINA,
        },
    )


class PaginacionSchema(Schema):
    """Base para los parámetros `pagina` y `por_pagina` de la URL."""

    class Meta:
        unknown = EXCLUDE

    pagina = campo_pagina()
    por_pagina = campo_por_pagina()


def normalizar_paginacion(valores, por_defecto):
    """Aplica la página 1 y el tamaño por defecto cuando no vienen en la URL."""
    valores["pagina"] = valores.get("pagina") or 1
    valores["por_pagina"] = valores.get("por_pagina") or por_defecto
    return valores


def sin_vacios(datos):
    """Descarta parámetros vacíos de la URL para que apliquen los valores por defecto."""
    return {
        clave: valor
        for clave, valor in datos.items()
        if valor is not None and valor != ""
    }
