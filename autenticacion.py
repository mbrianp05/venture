"""Reglas de autenticación, contraseñas y validación de cuentas.

La persistencia de los usuarios vive en PostgreSQL (``models.Usuario``); este
módulo solo valida los datos y construye/verifica credenciales.
"""

import re
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash
from zxcvbn import zxcvbn

from models.Usuario import Usuario
from texto import sin_etiquetas

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
PASSWORD_MIN_SCORE = 2  # 0-4 en zxcvbn

# Roles de la aplicación. `guest` es el visitante sin sesión y no se guarda.
ROLES = ("cliente", "empleado", "admin")
ROL_POR_DEFECTO = "cliente"
ROL_ADMIN = "admin"

USUARIO_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,30}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

# zxcvbn devuelve sus mensajes en inglés; el frontend muestra español.
MENSAJES_ZXCVBN = {
    "Straight rows of keys are easy to guess": "Las filas de teclas son fáciles de adivinar.",
    "Short keyboard patterns are easy to guess": "Los patrones cortos de teclado son fáciles de adivinar.",
    "Repeats like \"aaa\" are easy to guess": "Las repeticiones como «aaa» son fáciles de adivinar.",
    "Repeats like \"abcabcabc\" are only slightly harder to guess than \"abc\"": "Las repeticiones como «abcabc» son fáciles de adivinar.",
    "Sequences like \"abc\" or \"6543\" are easy to guess": "Las secuencias como «abc» o «6543» son fáciles de adivinar.",
    "Recent years are easy to guess": "Los años recientes son fáciles de adivinar.",
    "Dates are often easy to guess": "Las fechas suelen ser fáciles de adivinar.",
    "This is a top-10 common password": "Es una de las 10 contraseñas más comunes.",
    "This is a top-100 common password": "Es una de las 100 contraseñas más comunes.",
    "This is a very common password": "Es una contraseña muy común.",
    "This is similar to a commonly used password": "Se parece a una contraseña muy usada.",
    "A word by itself is easy to guess": "Una sola palabra es fácil de adivinar.",
    "Names and surnames by themselves are easy to guess": "Los nombres y apellidos solos son fáciles de adivinar.",
    "Common names and surnames are easy to guess": "Los nombres y apellidos comunes son fáciles de adivinar.",
    "Use a few words, avoid common phrases": "Combina varias palabras y evita frases comunes.",
    "No need for symbols, digits, or uppercase letters": "No hace falta usar símbolos ni mayúsculas: suma palabras.",
    "Add another word or two. Uncommon words are better.": "Agrega una o dos palabras más, mejor si son poco comunes.",
    "Capitalization doesn't help very much": "Las mayúsculas ayudan poco.",
    "All-uppercase is almost as easy to guess as all-lowercase": "Escribir todo en mayúsculas no la hace más segura.",
    "Reversed words aren't much harder to guess": "Las palabras al revés son casi igual de fáciles de adivinar.",
    "Predictable substitutions like '@' instead of 'a' don't help very much": "Cambiar «a» por «@» no la hace mucho más segura.",
}


def normalizar_rol(valor):
    """Devuelve un rol válido; cualquier valor desconocido cae en cliente."""
    return valor if valor in ROLES else ROL_POR_DEFECTO


def _campo(usuario, nombre, defecto=""):
    if isinstance(usuario, dict):
        return usuario.get(nombre, defecto)
    return getattr(usuario, nombre, defecto)


def usuario_publico(usuario):
    creado = _campo(usuario, "creado", "")
    if hasattr(creado, "isoformat"):
        creado = creado.isoformat(timespec="seconds")
    return {
        "usuario": _campo(usuario, "usuario", ""),
        "nombres": _campo(usuario, "nombres", ""),
        "apellidos": _campo(usuario, "apellidos", ""),
        "email": _campo(usuario, "email", ""),
        "creado": creado,
        "rol": normalizar_rol(_campo(usuario, "rol")),
    }


def crear_usuario(
    nombres,
    apellidos,
    usuario,
    email,
    password,
    rol=ROL_POR_DEFECTO,
):
    return Usuario(
        usuario=sin_etiquetas(usuario).strip(),
        nombres=sin_etiquetas(nombres).strip(),
        apellidos=sin_etiquetas(apellidos).strip(),
        email=sin_etiquetas(email).strip(),
        password_hash=generate_password_hash(password),
        creado=datetime.now(timezone.utc),
        rol=normalizar_rol(rol),
    )


def verificar_password(usuario, password):
    if not usuario or not isinstance(password, str) or not password:
        return False
    return check_password_hash(_campo(usuario, "password_hash", ""), password)


def evaluar_password(password, datos_personales=()):
    """Valida la contraseña con zxcvbn (fuerza y datos del usuario)."""
    if not isinstance(password, str) or not password:
        return {
            "valida": False,
            "score": 0,
            "mensaje": "Ingresa una contraseña.",
        }

    if len(password) < PASSWORD_MIN_LENGTH:
        return {
            "valida": False,
            "score": 0,
            "mensaje": f"Usa al menos {PASSWORD_MIN_LENGTH} caracteres.",
        }

    if len(password) > PASSWORD_MAX_LENGTH:
        return {
            "valida": False,
            "score": 0,
            "mensaje": f"Usa como máximo {PASSWORD_MAX_LENGTH} caracteres.",
        }

    contexto = [
        str(dato).strip()
        for dato in datos_personales
        if isinstance(dato, str) and dato.strip()
    ]
    resultado = zxcvbn(password, user_inputs=contexto)
    score = int(resultado.get("score", 0))
    feedback = resultado.get("feedback") or {}
    aviso = feedback.get("warning") or ""
    sugerencias = [
        MENSAJES_ZXCVBN.get(item, "")
        for item in (feedback.get("suggestions") or [])
    ]
    sugerencias = [item for item in sugerencias if item]

    if score >= PASSWORD_MIN_SCORE:
        return {"valida": True, "score": score, "mensaje": ""}

    mensaje = MENSAJES_ZXCVBN.get(aviso, "")
    if not mensaje:
        mensaje = "La contraseña es fácil de adivinar."
    if sugerencias:
        mensaje = f"{mensaje} {sugerencias[0]}"
    return {"valida": False, "score": score, "mensaje": mensaje}


def actualizar_password(cuenta, password):
    cuenta.password_hash = generate_password_hash(password)
