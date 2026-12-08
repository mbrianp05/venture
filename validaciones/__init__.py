"""Validación declarativa de las cargas de la API con Marshmallow."""

from .comun import ErrorValidacion, cargar
from .auth import (
    validar_cambio_password,
    validar_perfil,
    validar_registro,
)
from .configuracion import validar_config
from .envios import (
    validar_consulta_envios,
    validar_envio,
    validar_estado_envio,
)
from .facturas import (
    validar_consulta_facturas,
    validar_estado_factura,
    validar_factura,
)
from .productos import validar_producto, validar_producto_update
from .usuarios import validar_consulta_usuarios, validar_rol

__all__ = [
    "ErrorValidacion",
    "cargar",
    "validar_cambio_password",
    "validar_config",
    "validar_consulta_envios",
    "validar_consulta_facturas",
    "validar_consulta_usuarios",
    "validar_envio",
    "validar_estado_envio",
    "validar_estado_factura",
    "validar_factura",
    "validar_perfil",
    "validar_producto",
    "validar_producto_update",
    "validar_registro",
    "validar_rol",
]
