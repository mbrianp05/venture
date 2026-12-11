"""Conexión asíncrona a PostgreSQL y puente con Flask.

Flask es WSGI y síncrono, mientras que SQLAlchemy usa ``asyncpg``. Para no
crear y cerrar un bucle de eventos en cada petición, se mantiene un único
bucle dedicado en un hilo de fondo. Las vistas síncronas llaman a
``ejecutar()`` y esperan el resultado de la corrutina.
"""

import asyncio
import os
import threading
from contextlib import asynccontextmanager
from decimal import Decimal

from dotenv import load_dotenv
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from slug import posibles_slugs
from texto import normalizar_nombre

# La configuración de la base vive en ``.env`` (ignorado por git). Las
# variables ya definidas en el entorno real tienen prioridad.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/venture",
)

# Las URLs de SQLAlchemy para psycopg suelen venir como ``postgresql://``;
# normalizamos para que también funcionen con el driver asíncrono.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+asyncpg://", 1)


class Base(DeclarativeBase):
    """Base declarativa común para todos los modelos de ``models/``."""


motor = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SesionLocal = async_sessionmaker(
    motor,
    class_=AsyncSession,
    expire_on_commit=False,
)


def _iniciar_bucle():
    asyncio.set_event_loop(_bucle)
    _bucle.run_forever()


_bucle = asyncio.new_event_loop()
_hilo = threading.Thread(
    target=_iniciar_bucle,
    name="postgres-async",
    daemon=True,
)
_hilo.start()


def ejecutar(corutina):
    """Ejecuta una corrutina en el bucle dedicado y devuelve su resultado."""
    return asyncio.run_coroutine_threadsafe(corutina, _bucle).result()


@asynccontextmanager
async def sesion_bd():
    """Sesión con commit automático y rollback ante cualquier error."""
    async with SesionLocal() as sesion:
        try:
            yield sesion
            await sesion.commit()
        except BaseException:
            await sesion.rollback()
            raise


async def _sincronizar_unidades(conexion):
    """Migra las unidades heredadas a ``unidades`` y elimina la columna vieja."""
    await conexion.execute(text(
        "ALTER TABLE productos ADD COLUMN IF NOT EXISTS unidad_id INTEGER "
        "REFERENCES unidades(id) ON DELETE SET NULL"
    ))

    # Bases anteriores guardaban la unidad como texto en ``productos``. Se
    # registra cada nombre en ``unidades`` y se enlaza antes de borrar la
    # columna, que deja de existir en el modelo normalizado.
    tiene_columna = await conexion.scalar(text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'productos' AND column_name = 'unidad_medida'"
    ))
    if not tiene_columna:
        return

    filas = (await conexion.execute(text(
        "SELECT id, nombre FROM unidades"
    ))).all()
    por_clave = {
        normalizar_nombre(nombre): (unidad_id, nombre)
        for unidad_id, nombre in filas
    }

    pendientes = (await conexion.execute(text(
        "SELECT id, unidad_medida FROM productos WHERE unidad_id IS NULL"
    ))).all()

    for producto_id, unidad_medida in pendientes:
        nombre = str(unidad_medida or "").strip()[:30] or "unidad"
        clave = normalizar_nombre(nombre) or "unidad"
        existente = por_clave.get(clave)
        if existente:
            unidad_id = existente[0]
        else:
            unidad_id = await conexion.scalar(text(
                "INSERT INTO unidades (nombre) VALUES (:nombre) RETURNING id"
            ), {"nombre": nombre})
            por_clave[clave] = (unidad_id, nombre)

        await conexion.execute(
            text(
                "UPDATE productos SET unidad_id = :unidad_id WHERE id = :id"
            ),
            {"unidad_id": unidad_id, "id": producto_id},
        )

    await conexion.execute(text(
        "ALTER TABLE productos DROP COLUMN unidad_medida"
    ))


async def crear_tablas():
    """Crea las tablas declaradas en ``models/`` si aún no existen."""
    # Importar los modelos registra sus tablas en ``Base.metadata``.
    import models  # noqa: F401

    async with motor.begin() as conexion:
        await conexion.run_sync(Base.metadata.create_all)
        # Las facturas de un envío cancelado pueden volver a agruparse en otro
        # envío; el índice único antiguo lo impedía con un error 500.
        await conexion.execute(text(
            "ALTER TABLE envio_facturas "
            "DROP CONSTRAINT IF EXISTS envio_facturas_factura_id_key"
        ))

        # Bases creadas antes de los slugs: agrega la columna, rellena los
        # slugs de los productos existentes y la deja obligatoria y única.
        existe_slug = await conexion.scalar(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'productos' AND column_name = 'slug'"
        ))
        if not existe_slug:
            await conexion.execute(text(
                "ALTER TABLE productos ADD COLUMN slug VARCHAR(140)"
            ))
            filas = (await conexion.execute(text(
                "SELECT id, nombre FROM productos ORDER BY id"
            ))).all()
            usados = set()
            for producto_id, nombre in filas:
                for candidato in posibles_slugs(nombre):
                    if candidato not in usados:
                        usados.add(candidato)
                        await conexion.execute(
                            text(
                                "UPDATE productos SET slug = :slug "
                                "WHERE id = :id"
                            ),
                            {"slug": candidato, "id": producto_id},
                        )
                        break
            await conexion.execute(text(
                "ALTER TABLE productos ALTER COLUMN slug SET NOT NULL"
            ))
            await conexion.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_productos_slug "
                "ON productos (slug)"
            ))

        await _sincronizar_unidades(conexion)


async def inicializar_base(sembrar=True):
    """Prepara el esquema y los datos mínimos (configuración y ejemplos)."""
    from models import Configuracion, Producto, Unidad

    await crear_tablas()

    async with SesionLocal() as sesion:
        try:
            configuracion = await sesion.get(Configuracion, 1)
            if configuracion is None:
                sesion.add(Configuracion(id=1, costo_envio=Decimal("0.00")))

            if sembrar:
                total = await sesion.scalar(
                    select(func.count()).select_from(Producto)
                )
                if not total:
                    ejemplos = (
                        ("Collar de perlas", Decimal("10.00"), "unidad"),
                        ("Hilo de nylon", Decimal("2.00"), "metro"),
                        ("Cuentas de cristal", Decimal("5.00"), "unidad"),
                        ("Alambre de plata", Decimal("3.50"), "metro"),
                    )
                    slugs = set()
                    unidades = {}
                    for unidad_bd in await sesion.scalars(select(Unidad)):
                        unidades[normalizar_nombre(unidad_bd.nombre)] = unidad_bd
                    for nombre, precio, unidad_nombre in ejemplos:
                        slug = next(
                            candidato for candidato in posibles_slugs(nombre)
                            if candidato not in slugs
                        )
                        slugs.add(slug)
                        clave = normalizar_nombre(unidad_nombre)
                        unidad = unidades.get(clave)
                        if unidad is None:
                            unidad = Unidad(nombre=unidad_nombre)
                            sesion.add(unidad)
                            unidades[clave] = unidad
                        sesion.add(
                            Producto(
                                nombre=nombre,
                                slug=slug,
                                precio=precio,
                                unidad=unidad,
                            )
                        )

            await sesion.commit()
        except BaseException:
            await sesion.rollback()
            raise

    async with motor.begin() as conexion:
        await _sincronizar_unidades(conexion)
