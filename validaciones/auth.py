"""Esquemas de validación para cuentas, registro y contraseñas."""

from marshmallow import (
    EXCLUDE,
    Schema,
    ValidationError,
    fields,
    validate,
    validates_schema,
)

from autenticacion import (
    EMAIL_PATTERN,
    PASSWORD_MAX_LENGTH,
    USUARIO_PATTERN,
    evaluar_password,
    verificar_password,
)
from .comun import ErrorValidacion, Texto, cargar

MENSAJE_USUARIO = (
    "El usuario debe tener entre 3 y 30 caracteres y usar solo letras, "
    "números, puntos, guiones o guiones bajos."
)
MENSAJE_EMAIL = "Ingresa un correo electrónico válido."


def _campo(usuario, nombre, defecto=""):
    if isinstance(usuario, dict):
        return usuario.get(nombre, defecto)
    return getattr(usuario, nombre, defecto)


def _nombres_existentes(nombres):
    return {
        str(nombre).strip().casefold()
        for nombre in (nombres or ())
        if str(nombre).strip()
    }


def _validar_email(valor):
    if valor and (len(valor) > 254 or not EMAIL_PATTERN.match(valor)):
        raise ValidationError(MENSAJE_EMAIL)


class RegistroSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    nombres = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio="Ingresa tus nombres.",
        validate=validate.Length(
            max=80, error="Los nombres son demasiado largos."
        ),
        error_messages={
            "required": "Ingresa tus nombres.",
            "null": "Ingresa tus nombres.",
        },
    )
    apellidos = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio="Ingresa tus apellidos.",
        validate=validate.Length(
            max=80, error="Los apellidos son demasiado largos."
        ),
        error_messages={
            "required": "Ingresa tus apellidos.",
            "null": "Ingresa tus apellidos.",
        },
    )
    usuario = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio="Elige un nombre de usuario.",
        validate=validate.Regexp(USUARIO_PATTERN, error=MENSAJE_USUARIO),
        error_messages={
            "required": "Elige un nombre de usuario.",
            "null": "Elige un nombre de usuario.",
        },
    )
    email = Texto(
        load_default="",
        validate=_validar_email,
    )
    password = fields.String(
        required=True,
        validate=validate.Length(
            max=PASSWORD_MAX_LENGTH,
            error=f"Usa como máximo {PASSWORD_MAX_LENGTH} caracteres.",
        ),
        error_messages={
            "required": "Elige una contraseña.",
            "null": "Elige una contraseña.",
            "invalid": "Elige una contraseña.",
        },
    )

    @validates_schema
    def validar_fuerza(self, data, **_kwargs):
        if "password" not in data:
            return
        evaluacion = evaluar_password(
            data["password"],
            datos_personales=[
                data.get("usuario"),
                data.get("nombres"),
                data.get("apellidos"),
                data.get("email"),
            ],
        )
        if not evaluacion["valida"]:
            raise ValidationError(evaluacion["mensaje"], "password")


class PerfilSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    usuario = Texto(
        required=True,
        obligatorio=True,
        mensaje_vacio="Elige un nombre de usuario.",
        validate=validate.Regexp(USUARIO_PATTERN, error=MENSAJE_USUARIO),
        error_messages={
            "required": "Elige un nombre de usuario.",
            "null": "Elige un nombre de usuario.",
        },
    )
    email = Texto(
        load_default="",
        validate=_validar_email,
    )


class CambioPasswordSchema(Schema):
    class Meta:
        unknown = EXCLUDE

    password_actual = fields.String(
        required=True,
        error_messages={
            "required": "Ingresa tu contraseña actual.",
            "null": "Ingresa tu contraseña actual.",
            "invalid": "Ingresa tu contraseña actual.",
        },
    )
    password_nueva = fields.String(
        required=True,
        validate=validate.Length(
            max=PASSWORD_MAX_LENGTH,
            error=f"Usa como máximo {PASSWORD_MAX_LENGTH} caracteres.",
        ),
        error_messages={
            "required": "Elige una contraseña nueva.",
            "null": "Elige una contraseña nueva.",
            "invalid": "Elige una contraseña nueva.",
        },
    )


def validar_registro(datos, nombres_existentes=()):
    """Devuelve ``(valores_normalizados, errores_por_campo)``."""
    try:
        valores = cargar(RegistroSchema(), datos)
    except ErrorValidacion as error:
        return {}, error.campos

    existentes = _nombres_existentes(nombres_existentes)
    if valores["usuario"].casefold() in existentes:
        return valores, {"usuario": "Ese usuario ya está en uso."}

    return valores, {}


def validar_perfil(datos, nombres_existentes, cuenta):
    """Valida los datos editables del perfil: usuario y correo."""
    try:
        valores = cargar(PerfilSchema(), datos)
    except ErrorValidacion as error:
        return {}, error.campos

    actual = str(_campo(cuenta, "usuario", "")).strip()
    existentes = _nombres_existentes(nombres_existentes)

    if (
        valores["usuario"].casefold() != actual.casefold()
        and valores["usuario"].casefold() in existentes
    ):
        return valores, {"usuario": "Ese usuario ya está en uso."}

    return valores, {}


def validar_cambio_password(datos, cuenta):
    """Valida el cambio de contraseña de una cuenta existente."""
    try:
        valores = cargar(CambioPasswordSchema(), datos)
    except ErrorValidacion as error:
        return {}, error.campos

    errores = {}
    actual = valores["password_actual"]
    nueva = valores["password_nueva"]

    if not verificar_password(cuenta, actual):
        errores["password_actual"] = "La contraseña actual no es correcta."

    evaluacion = evaluar_password(
        nueva,
        datos_personales=[
            _campo(cuenta, "usuario"),
            _campo(cuenta, "nombres"),
            _campo(cuenta, "apellidos"),
            _campo(cuenta, "email"),
        ],
    )
    if not evaluacion["valida"]:
        errores["password_nueva"] = evaluacion["mensaje"]
    elif actual == nueva:
        errores["password_nueva"] = (
            "Usa una contraseña distinta a la actual."
        )

    return valores, errores
