"""Servicios asíncronos de negocio sobre PostgreSQL.

Cada función abre su propia sesión y devuelve datos listos para serializar.
Las vistas de Flask no manejan ORM ni sesiones: solo llaman a estos servicios
mediante ``database.ejecutar()``.
"""

import secrets
import unicodedata
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from sqlalchemy import String, case, delete, func, or_, select

from autenticacion import (
    ROL_ADMIN,
    ROL_POR_DEFECTO,
    ROLES,
    actualizar_password,
    crear_usuario,
    normalizar_rol,
    usuario_publico,
)
from database import sesion_bd
from models import (
    Categoria,
    Configuracion,
    Descuento,
    ESTADOS_FACTURA,
    Envio,
    EnvioFactura,
    Factura,
    FacturaItem,
    Producto,
    ProductoFoto,
    Unidad,
    Usuario,
    estado_inicial,
    normalizar_envio,
)
from slug import posibles_slugs
from texto import normalizar_nombre, sin_etiquetas

CENTAVOS = Decimal("0.01")

MESES_CORTOS = (
    "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
)

TRANSICIONES_PERMITIDAS = {
    "pendiente": {"en_envio", "pagada", "cancelada"},
    "en_envio": {"pagada", "cancelada"},
    "pagada": {"cancelada"},
    "cancelada": {"pendiente"},
}

def _validar_transicion(estado_actual, estado_nuevo):
    """Lanza un error si el cambio de estado no está permitido."""
    # Si el estado no cambia, no hay nada que validar
    if estado_actual == estado_nuevo:
        return
        
    permitidos = TRANSICIONES_PERMITIDAS.get(estado_actual, set())
    if estado_nuevo not in permitidos:
        estados_validos = ", ".join(sorted(permitidos))
        raise ErrorServicio(
            f"No se puede cambiar una factura de «{estado_actual}» a «{estado_nuevo}». "
            f"Estados permitidos desde «{estado_actual}»: {estados_validos}.",
            400
        )

class ErrorServicio(Exception):
    """Error de negocio que la API convierte en una respuesta JSON."""

    def __init__(self, mensaje, estado=400):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.estado = estado


def _dinero(valor):
    return Decimal(str(valor or 0)).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def _normalizar_busqueda(valor):
    """Texto comparable: sin acentos, en minúsculas y con espacios simples."""
    texto = unicodedata.normalize("NFD", str(valor or ""))
    texto = "".join(
        letra for letra in texto if unicodedata.category(letra) != "Mn"
    )
    return " ".join(texto.casefold().split())


def _columna_texto(*columnas):
    """Expresión SQL normalizada para buscar sin distinguir acentos."""
    return func.lower(
        func.translate(
            func.concat_ws(" ", *columnas),
            "áéíóúüñç",
            "aeiouunc",
        )
    )


def _paginar(total, pagina, por_pagina):
    """Devuelve la página efectiva, el total de páginas y el desplazamiento."""
    total_paginas = max(1, (total + por_pagina - 1) // por_pagina)
    pagina = min(max(1, pagina), total_paginas)
    return pagina, total_paginas, (pagina - 1) * por_pagina


def _rango(pagina, por_pagina, total, cantidad):
    """Rango 1-based que se muestra para la página actual."""
    if total <= 0 or cantidad <= 0:
        return 0, 0
    desde = (pagina - 1) * por_pagina + 1
    return desde, desde + cantidad - 1


def _fotos_limpias(valores):
    """URLs de fotos como texto plano, sin entradas vacías ni no textuales."""
    fotos = []
    for valor in valores or ():
        if not isinstance(valor, str):
            continue
        url = sin_etiquetas(valor).strip()
        if url:
            fotos.append(url)
    return fotos


def _producto_desde_filas(producto):
    return producto.to_dict()


# ===== USUARIOS =====
async def contar_usuarios():
    async with sesion_bd() as sesion:
        return int(await sesion.scalar(select(func.count()).select_from(Usuario)))


async def nombres_usuarios():
    async with sesion_bd() as sesion:
        return list(await sesion.scalars(select(Usuario.usuario)))


async def obtener_cuenta(nombre):
    """Cuenta completa, incluido el hash, para validar credenciales."""
    buscado = str(nombre or "").strip().casefold()
    if not buscado:
        return None

    async with sesion_bd() as sesion:
        usuario = await sesion.scalar(
            select(Usuario).where(func.lower(Usuario.usuario) == buscado)
        )
        if not usuario:
            return None
        return {
            "id": usuario.id,
            "usuario": usuario.usuario,
            "nombres": usuario.nombres,
            "apellidos": usuario.apellidos,
            "email": usuario.email,
            "creado": usuario.creado,
            "rol": normalizar_rol(usuario.rol),
            "password_hash": usuario.password_hash,
        }


async def obtener_usuario(nombre):
    """Datos de la cuenta sin credenciales, para la sesión y la API."""
    cuenta = await obtener_cuenta(nombre)
    if cuenta is None:
        return None
    cuenta.pop("password_hash", None)
    return cuenta


async def crear_cuenta(valores):
    async with sesion_bd() as sesion:
        total = int(
            await sesion.scalar(select(func.count()).select_from(Usuario))
        )
        cuenta = crear_usuario(
            nombres=valores["nombres"],
            apellidos=valores["apellidos"],
            usuario=valores["usuario"],
            email=valores["email"],
            password=valores["password"],
            rol=ROL_ADMIN if total == 0 else ROL_POR_DEFECTO,
        )
        sesion.add(cuenta)
        await sesion.flush()
        return usuario_publico(cuenta)


async def listar_usuarios_admin(pagina=1, por_pagina=8, busqueda=""):
    async with sesion_bd() as sesion:
        filtros = []
        termino = _normalizar_busqueda(busqueda)
        if termino:
            filtros.append(
                _columna_texto(
                    Usuario.nombres,
                    Usuario.apellidos,
                    Usuario.usuario,
                    Usuario.email,
                ).contains(termino)
            )

        total = int(
            await sesion.scalar(
                select(func.count()).select_from(Usuario).where(*filtros)
            )
            or 0
        )
        pagina, total_paginas, desplazamiento = _paginar(
            total, pagina, por_pagina
        )

        filas = await sesion.execute(
            select(Usuario, func.count(Factura.id))
            .outerjoin(Factura, Factura.usuario_id == Usuario.id)
            .where(*filtros)
            .group_by(Usuario.id)
            .order_by(Usuario.id)
            .offset(desplazamiento)
            .limit(por_pagina)
        )
        fundador_id = await sesion.scalar(select(func.min(Usuario.id)))

        conteo = {rol: 0 for rol in ROLES}
        conteo_filas = await sesion.execute(
            select(Usuario.rol, func.count())
            .select_from(Usuario)
            .group_by(Usuario.rol)
        )
        for rol, cantidad in conteo_filas:
            conteo[normalizar_rol(rol)] += int(cantidad)

        usuarios = [
            {
                **usuario_publico(usuario),
                "fundador": usuario.id == fundador_id,
                "facturas": int(facturas),
            }
            for usuario, facturas in filas.all()
        ]

        desde, hasta = _rango(pagina, por_pagina, total, len(usuarios))
        return {
            "usuarios": usuarios,
            "total": total,
            "pagina": pagina,
            "por_pagina": por_pagina,
            "total_paginas": total_paginas,
            "desde": desde,
            "hasta": hasta,
            "conteo": conteo,
            "total_cuentas": sum(conteo.values()),
        }


async def actualizar_perfil(usuario_id, valores):
    async with sesion_bd() as sesion:
        usuario = await sesion.get(Usuario, usuario_id)
        if not usuario:
            raise ErrorServicio("No hay una sesión activa.", 401)

        duplicado = await sesion.scalar(
            select(Usuario.id).where(
                func.lower(Usuario.usuario) == valores["usuario"].casefold(),
                Usuario.id != usuario_id,
            )
        )
        if duplicado:
            raise ErrorServicio("Ese usuario ya está en uso.", 400)

        usuario.usuario = valores["usuario"]
        usuario.email = valores["email"]
        await sesion.flush()
        return usuario_publico(usuario)


async def guardar_password(usuario_id, password):
    async with sesion_bd() as sesion:
        usuario = await sesion.get(Usuario, usuario_id)
        if not usuario:
            raise ErrorServicio("No hay una sesión activa.", 401)
        actualizar_password(usuario, password)
        await sesion.flush()


async def cambiar_rol(nombre, rol):
    async with sesion_bd() as sesion:
        usuario = await sesion.scalar(
            select(Usuario)
            .where(func.lower(Usuario.usuario) == str(nombre).casefold())
            .with_for_update(of=Usuario)
        )
        if not usuario:
            raise ErrorServicio("Usuario no encontrado.", 404)

        rol_actual = normalizar_rol(usuario.rol)
        if rol == rol_actual:
            return usuario_publico(usuario)

        if rol_actual == ROL_ADMIN and rol != ROL_ADMIN:
            admins = int(
                await sesion.scalar(
                    select(func.count())
                    .select_from(Usuario)
                    .where(Usuario.rol == ROL_ADMIN)
                )
            )
            if admins <= 1:
                raise ErrorServicio(
                    "Debe quedar al menos un administrador en Venture.", 409
                )

        usuario.rol = rol
        await sesion.flush()
        return usuario_publico(usuario)


# ===== CONFIGURACIÓN =====
async def obtener_config():
    async with sesion_bd() as sesion:
        configuracion = await sesion.get(Configuracion, 1)
        return {
            "costo_envio": (
                float(configuracion.costo_envio) if configuracion else 0.0
            )
        }


async def actualizar_config(costo):
    async with sesion_bd() as sesion:
        configuracion = await sesion.get(Configuracion, 1)
        if not configuracion:
            configuracion = Configuracion(id=1)
            sesion.add(configuracion)
        configuracion.costo_envio = _dinero(costo)
        await sesion.flush()
        return {"costo_envio": float(configuracion.costo_envio)}


# ===== PRODUCTOS =====
async def listar_productos():
    async with sesion_bd() as sesion:
        productos = await sesion.scalars(
            select(Producto).order_by(Producto.id)
        )
        return [_producto_desde_filas(producto) for producto in productos]


async def listar_catalogos():
    """Categorías y unidades registradas, para los autocompletados."""
    async with sesion_bd() as sesion:
        categorias = list(await sesion.scalars(
            select(Categoria.nombre).order_by(func.lower(Categoria.nombre))
        ))
        unidades = list(await sesion.scalars(
            select(Unidad.nombre).order_by(func.lower(Unidad.nombre))
        ))
        return {"categorias": categorias, "unidades": unidades}


async def _obtener_catalogo(sesion, modelo, nombre, maximo):
    """Reutiliza el registro con el mismo nombre normalizado o lo crea."""
    nombre = sin_etiquetas(nombre).strip()[:maximo]
    if not nombre:
        return None

    clave = normalizar_nombre(nombre)
    for registro in await sesion.scalars(select(modelo)):
        if normalizar_nombre(registro.nombre) == clave:
            return registro

    registro = modelo(nombre=nombre)
    sesion.add(registro)
    await sesion.flush()
    return registro


async def obtener_categoria(sesion, nombre):
    return await _obtener_catalogo(sesion, Categoria, nombre, 60)


async def obtener_unidad(sesion, nombre):
    limpio = sin_etiquetas(nombre).strip() or "unidad"
    return await _obtener_catalogo(sesion, Unidad, limpio, 30)


async def _slug_libre(sesion, nombre, producto_id=None):
    """Primer slug derivado de ``nombre`` que no usa otro producto."""
    for candidato in posibles_slugs(nombre):
        consulta = select(Producto.id).where(Producto.slug == candidato)
        if producto_id is not None:
            consulta = consulta.where(Producto.id != producto_id)
        if not await sesion.scalar(consulta):
            return candidato


async def crear_producto(datos):
    nombre = sin_etiquetas(datos["nombre"]).strip()
    async with sesion_bd() as sesion:
        duplicado = await sesion.scalar(
            select(Producto.id).where(
                func.lower(Producto.nombre) == nombre.casefold()
            )
        )
        if duplicado:
            raise ErrorServicio("Ya existe un producto con ese nombre.", 409)

        stock = int(datos.get("stock") or 0)
        unidad = await obtener_unidad(sesion, datos.get("unidad_medida"))
        producto = Producto(
            nombre=nombre,
            slug=await _slug_libre(sesion, nombre),
            precio=_dinero(datos["precio"]),
            descripcion=sin_etiquetas(datos.get("descripcion")).strip(),
            stock=stock,
            reposicion_pendiente=bool(datos.get("reposicion_pendiente"))
            and stock <= 0,
        )
        producto.unidad = unidad
        producto.categoria = await obtener_categoria(
            sesion, datos.get("categoria")
        )
        producto.fotos = [
            ProductoFoto(url=url, orden=indice)
            for indice, url in enumerate(_fotos_limpias(datos.get("fotos")))
        ]
        descuento = datos.get("descuento")
        if descuento:
            producto.descuento = Descuento(
                porcentaje=Decimal(str(descuento["porcentaje"])),
                desde=date.fromisoformat(descuento["desde"]),
                hasta=date.fromisoformat(descuento["hasta"]),
            )
        else:
            # Marca la relación como cargada: así `to_dict()` no intenta una
            # carga diferida (fallaría con MissingGreenlet tras el flush).
            producto.descuento = None

        sesion.add(producto)
        await sesion.flush()
        return producto.to_dict()


async def actualizar_producto(slug_original, cambios):
    async with sesion_bd() as sesion:
        producto = await sesion.scalar(
            select(Producto)
            .where(Producto.slug == str(slug_original).strip())
            .with_for_update(of=Producto)
        )
        if not producto:
            raise ErrorServicio("Producto no encontrado.", 404)

        nuevo_nombre = sin_etiquetas(
            cambios.get("nombre", producto.nombre)
        ).strip()
        if not nuevo_nombre:
            raise ErrorServicio("El nombre no puede estar vacío.", 400)

        duplicado = await sesion.scalar(
            select(Producto.id).where(
                func.lower(Producto.nombre) == nuevo_nombre.casefold(),
                Producto.id != producto.id,
            )
        )
        if duplicado:
            raise ErrorServicio("Ya existe un producto con ese nombre.", 409)

        producto.nombre = nuevo_nombre
        producto.slug = await _slug_libre(sesion, nuevo_nombre, producto.id)
        if "precio" in cambios:
            producto.precio = _dinero(cambios["precio"])
        if "stock" in cambios:
            producto.stock = int(cambios["stock"])
        if "unidad_medida" in cambios:
            producto.unidad = await obtener_unidad(
                sesion, cambios["unidad_medida"]
            )
        if "descripcion" in cambios:
            producto.descripcion = sin_etiquetas(
                cambios["descripcion"]
            ).strip()
        if "categoria" in cambios:
            producto.categoria = await obtener_categoria(
                sesion, cambios.get("categoria")
            )
        if "descuento" in cambios:
            descuento = cambios.get("descuento")
            if not descuento:
                producto.descuento = None
            elif producto.descuento:
                producto.descuento.porcentaje = Decimal(
                    str(descuento["porcentaje"])
                )
                producto.descuento.desde = date.fromisoformat(descuento["desde"])
                producto.descuento.hasta = date.fromisoformat(descuento["hasta"])
            else:
                producto.descuento = Descuento(
                    porcentaje=Decimal(str(descuento["porcentaje"])),
                    desde=date.fromisoformat(descuento["desde"]),
                    hasta=date.fromisoformat(descuento["hasta"]),
                )
        if "reposicion_pendiente" in cambios:
            producto.reposicion_pendiente = bool(
                cambios["reposicion_pendiente"]
            )
        # Al volver a tener stock, el aviso de reposición deja de tener sentido.
        if int(producto.stock) > 0:
            producto.reposicion_pendiente = False
        if "fotos" in cambios:
            producto.fotos.clear()
            producto.fotos.extend(
                ProductoFoto(url=url, orden=indice)
                for indice, url in enumerate(
                    _fotos_limpias(cambios.get("fotos"))
                )
            )

        await sesion.flush()
        return producto.to_dict()


async def eliminar_producto(slug):
    async with sesion_bd() as sesion:
        producto = await sesion.scalar(
            select(Producto).where(Producto.slug == str(slug).strip())
        )
        if not producto:
            raise ErrorServicio("Producto no encontrado.", 404)

        await sesion.delete(producto)
        await sesion.flush()

        # Limpia las categorías y unidades que quedaron sin productos.
        await sesion.execute(
            delete(Categoria).where(
                Categoria.id.not_in(
                    select(Producto.categoria_id).where(
                        Producto.categoria_id.is_not(None)
                    )
                )
            )
        )
        await sesion.execute(
            delete(Unidad).where(
                Unidad.id.not_in(
                    select(Producto.unidad_id).where(
                        Producto.unidad_id.is_not(None)
                    )
                )
            )
        )


# ===== FACTURAS =====
async def listar_facturas(
    usuario_id=None,
    todas=False,
    pagina=1,
    por_pagina=9,
    busqueda="",
    desde=None,
    hasta=None,
    subtotal_min=None,
    alcance="todas",
    codigo="",
):
    async with sesion_bd() as sesion:
        if not todas and usuario_id is None:
            return {
                "facturas": [],
                "total": 0,
                "pagina": 1,
                "por_pagina": por_pagina,
                "total_paginas": 1,
                "desde": 0,
                "hasta": 0,
                "conteos": {"todas": 0, "mias": 0},
                "resumen": {"total": 0.0, "canceladas": 0},
            }

        filtros = []
        if not todas:
            filtros.append(Factura.usuario_id == usuario_id)
        elif alcance == "mias":
            filtros.append(Factura.usuario_id == usuario_id)

        termino = _normalizar_busqueda(busqueda)
        if termino:
            filtros.append(
                Factura.items.any(
                    _columna_texto(
                        FacturaItem.producto_nombre
                    ).contains(termino)
                )
            )
        if codigo:
            filtros.append(Factura.codigo == str(codigo).strip().upper())
        if desde:
            filtros.append(Factura.fecha >= desde)
        if hasta:
            filtros.append(Factura.fecha <= hasta)
        if subtotal_min is not None:
            filtros.append(Factura.subtotal >= _dinero(subtotal_min))

        total = int(
            await sesion.scalar(
                select(func.count()).select_from(Factura).where(*filtros)
            )
            or 0
        )
        pagina, total_paginas, desplazamiento = _paginar(
            total, pagina, por_pagina
        )

        consulta = (
            select(Factura)
            .where(*filtros)
            .order_by(
                Factura.fecha.desc(),
                Factura.creado_en.desc(),
                Factura.id.desc(),
            )
            .offset(desplazamiento)
            .limit(por_pagina)
        )
        facturas = list(await sesion.scalars(consulta))

        no_canceladas = int(
            await sesion.scalar(
                select(func.count())
                .select_from(Factura)
                .where(*filtros, Factura.estado != "cancelada")
            )
            or 0
        )
        importe = await sesion.scalar(
            select(func.coalesce(func.sum(Factura.total), 0)).where(
                *filtros, Factura.estado != "cancelada"
            )
        )

        propias = int(
            await sesion.scalar(
                select(func.count())
                .select_from(Factura)
                .where(Factura.usuario_id == usuario_id)
            )
            or 0
        )
        conteos = {
            "todas": propias,
            "mias": propias,
        }
        if todas:
            conteos["todas"] = int(
                await sesion.scalar(
                    select(func.count()).select_from(Factura)
                )
                or 0
            )

        desde_rango, hasta_rango = _rango(
            pagina, por_pagina, total, len(facturas)
        )
        return {
            "facturas": [factura.to_dict() for factura in facturas],
            "total": total,
            "pagina": pagina,
            "por_pagina": por_pagina,
            "total_paginas": total_paginas,
            "desde": desde_rango,
            "hasta": hasta_rango,
            "conteos": conteos,
            "resumen": {
                "total": float(importe or 0),
                "canceladas": total - no_canceladas,
            },
        }


async def _codigo_factura(sesion):
    for _ in range(10):
        codigo = secrets.token_hex(4).upper()
        existe = await sesion.scalar(
            select(Factura.id).where(Factura.codigo == codigo)
        )
        if not existe:
            return codigo
    raise ErrorServicio("No se pudo generar el código de la factura.", 500)


async def crear_factura(usuario_id, pedidos, envio):
    """Emite una factura, valida stock y lo descuenta en una transacción."""
    envio_normalizado = normalizar_envio(envio)
    hoy = date.today()

    agrupados = {}
    for pedido in pedidos:
        nombre = str(pedido["nombre"]).strip()
        cantidad = int(pedido["cantidad"])
        clave = nombre.casefold()
        if clave in agrupados:
            agrupados[clave]["cantidad"] += cantidad
        else:
            agrupados[clave] = {"nombre": nombre, "cantidad": cantidad}

    async with sesion_bd() as sesion:
        # El bloqueo de la cuenta serializa la numeración por usuario incluso
        # si la API se ejecuta con varios procesos.
        usuario = await sesion.get(Usuario, usuario_id, with_for_update=True)
        if not usuario:
            raise ErrorServicio("No hay una sesión activa.", 401)

        consulta = (
            select(Producto)
            .where(
                func.lower(Producto.nombre).in_(list(agrupados.keys()))
            )
            .with_for_update(of=Producto)
        )
        productos = {
            producto.nombre.casefold(): producto
            for producto in await sesion.scalars(consulta)
        }

        for clave, pedido in agrupados.items():
            producto = productos.get(clave)
            if not producto:
                raise ErrorServicio(
                    f'El producto "{pedido["nombre"]}" ya no está en el '
                    "inventario.",
                    400,
                )
            if pedido["cantidad"] > int(producto.stock):
                raise ErrorServicio(
                    f'No hay stock suficiente de "{producto.nombre}". '
                    f"Disponible: {producto.stock}.",
                    409,
                )

        configuracion = await sesion.get(Configuracion, 1)
        costo = (
            _dinero(configuracion.costo_envio)
            if envio_normalizado["a_domicilio"] and configuracion
            else Decimal("0.00")
        )

        subtotal = Decimal("0.00")
        items = []
        for clave, pedido in agrupados.items():
            producto = productos[clave]
            precio = _dinero(producto.precio_vigente(hoy))
            subtotal += precio * pedido["cantidad"]
            items.append((producto, precio, pedido["cantidad"]))

        subtotal = _dinero(subtotal)
        total = _dinero(subtotal + costo)

        siguiente = await sesion.scalar(
            select(func.coalesce(func.max(Factura.numero), 0) + 1).where(
                Factura.usuario_id == usuario_id
            )
        )

        factura = Factura(
            codigo=await _codigo_factura(sesion),
            numero=int(siguiente),
            usuario_id=usuario_id,
            usuario=usuario,
            fecha=hoy,
            subtotal=subtotal,
            costo_envio=costo,
            total=total,
            estado=estado_inicial(envio_normalizado),
            a_domicilio=envio_normalizado["a_domicilio"],
            ubicacion=envio_normalizado["ubicacion"],
            direccion=envio_normalizado["direccion"],
        )
        factura.items = [
            FacturaItem(
                producto=producto,
                producto_nombre=producto.nombre,
                unidad_medida=(
                    producto.unidad.nombre if producto.unidad else "unidad"
                ),
                precio_unitario=precio,
                cantidad=cantidad,
            )
            for producto, precio, cantidad in items
        ]

        for producto, _precio, cantidad in items:
            producto.stock = int(producto.stock) - cantidad
            if int(producto.stock) > 0:
                producto.reposicion_pendiente = False

        sesion.add(factura)
        await sesion.flush()
        return factura.to_dict()


async def cambiar_estado_factura(numero, estado, motivo, usuario_nombre=""):
    async with sesion_bd() as sesion:
        consulta = (
            select(Factura)
            .where(Factura.numero == numero)
            .with_for_update(of=Factura)
        )
        if usuario_nombre:
            consulta = consulta.join(
                Usuario, Factura.usuario_id == Usuario.id
            ).where(
                func.lower(Usuario.usuario) == usuario_nombre.casefold()
            )

        coincidencias = list(await sesion.scalars(consulta))
        if not coincidencias:
            raise ErrorServicio("Factura no encontrada.", 404)
        if len(coincidencias) > 1:
            raise ErrorServicio(
                "Hay varias facturas con ese número. Indica el usuario de la "
                "factura.",
                409,
            )

        factura = coincidencias[0]

        _validar_transicion(factura.estado, estado)

        if estado == "en_envio" and not factura.a_domicilio:
            raise ErrorServicio(
                "Solo las facturas con envío a domicilio pueden marcarse "
                "como «En envío».",
                400,
            )

        if estado == "cancelada" and factura.estado != "cancelada":
            # Cancelar devuelve al inventario lo que la factura había descontado.
            for item in factura.items:
                if item.producto_id is None:
                    continue
                producto = await sesion.get(
                    Producto, item.producto_id, with_for_update=True
                )
                if producto:
                    producto.stock = int(producto.stock) + int(item.cantidad)
                    if int(producto.stock) > 0:
                        producto.reposicion_pendiente = False
        elif factura.estado == "cancelada" and estado != "cancelada":
            # Reactivar una factura cancelada vuelve a descontar el stock.
            faltantes = []
            preparados = []
            for item in factura.items:
                if item.producto_id is None:
                    faltantes.append(
                        f'"{item.producto_nombre}" ya no está en el inventario'
                    )
                    continue
                producto = await sesion.get(
                    Producto, item.producto_id, with_for_update=True
                )
                if not producto:
                    faltantes.append(
                        f'"{item.producto_nombre}" ya no está en el inventario'
                    )
                elif int(producto.stock) < int(item.cantidad):
                    faltantes.append(
                        f'"{producto.nombre}" solo tiene '
                        f"{producto.stock} disponibles"
                    )
                else:
                    preparados.append((producto, item))

            if faltantes:
                raise ErrorServicio(
                    "No hay stock suficiente para reactivar la factura: "
                    + "; ".join(faltantes)
                    + ".",
                    409,
                )

            for producto, item in preparados:
                producto.stock = max(
                    0, int(producto.stock) - int(item.cantidad)
                )
                if int(producto.stock) > 0:
                    producto.reposicion_pendiente = False

        factura.estado = estado
        factura.motivo_cancelacion = (
            sin_etiquetas(motivo).strip()[:300]
            if estado == "cancelada"
            else ""
        )
        await sesion.flush()
        return factura.to_dict()


def _claves_meses_recientes(cantidad=8):
    hoy = date.today()
    anio, mes = hoy.year, hoy.month
    claves = []
    for _ in range(cantidad):
        claves.append((anio, mes))
        mes -= 1
        if mes == 0:
            mes = 12
            anio -= 1
    return list(reversed(claves))


SEMANAS_ACTIVIDAD_ENVIOS = 52


def _actividad_envios(filas, semanas=SEMANAS_ACTIVIDAD_ENVIOS):
    """Cuenta los envíos no cancelados de cada día para el mapa de calor.

    Devuelve una serie continua de días que empieza en lunes, para que el
    frontend solo tenga que agrupar las columnas por semana.
    """
    hoy = date.today()
    inicio = hoy - timedelta(days=hoy.weekday()) - timedelta(weeks=semanas - 1)

    conteo = {}
    total = 0
    for fecha, estado in filas:
        if estado == "cancelado":
            continue
        dia = fecha.date()
        if not inicio <= dia <= hoy:
            continue
        clave = dia.isoformat()
        conteo[clave] = conteo.get(clave, 0) + 1
        total += 1

    dias = []
    cursor = inicio
    while cursor <= hoy:
        clave = cursor.isoformat()
        dias.append({"fecha": clave, "cantidad": conteo.get(clave, 0)})
        cursor += timedelta(days=1)

    return {
        "semanas": semanas,
        "inicio": inicio.isoformat(),
        "fin": hoy.isoformat(),
        "total": total,
        "maximo": max((dia["cantidad"] for dia in dias), default=0),
        "dias": dias,
    }


async def datos_contabilidad():
    async with sesion_bd() as sesion:
        facturas = list(
            await sesion.scalars(
                select(Factura).order_by(Factura.fecha, Factura.id)
            )
        )
        envios = (
            await sesion.execute(select(Envio.fecha, Envio.estado))
        ).all()

    validas = [factura for factura in facturas if factura.estado != "cancelada"]

    total_facturado = round(sum(float(f.total) for f in validas), 2)
    total_cobrado = round(
        sum(float(f.total) for f in validas if f.estado == "pagada"), 2
    )
    total_pendiente = round(
        sum(
            float(f.total)
            for f in validas
            if f.estado in ("pendiente", "en_envio")
        ),
        2,
    )

    facturas_pendientes = sum(
        1 for f in validas if f.estado in ("pendiente", "en_envio")
    )
    clientes_unicos = {
        f.usuario_nombre.casefold() for f in validas if f.usuario_nombre
    }
    productos_vendidos = sum(
        int(item.cantidad) for f in validas for item in f.items
    )

    por_estado = []
    for estado in ESTADOS_FACTURA:
        grupo = [f for f in facturas if f.estado == estado]
        por_estado.append({
            "estado": estado,
            "cantidad": len(grupo),
            "total": round(sum(float(f.total) for f in grupo), 2),
        })

    por_mes = []
    for anio, mes in _claves_meses_recientes():
        clave = f"{anio:04d}-{mes:02d}"
        grupo = [f for f in validas if str(f.fecha)[:7] == clave]
        por_mes.append({
            "clave": clave,
            "etiqueta": f"{MESES_CORTOS[mes - 1]} {str(anio)[2:]}",
            "total": round(sum(float(f.total) for f in grupo), 2),
            "facturas": len(grupo),
        })

    productos = {}
    for factura in validas:
        for item in factura.items:
            precio = float(item.precio_unitario)
            fila = productos.setdefault(item.producto_nombre, {
                "nombre": item.producto_nombre,
                "cantidad": 0,
                "total": 0.0,
            })
            fila["cantidad"] += int(item.cantidad)
            fila["total"] = round(
                fila["total"] + precio * int(item.cantidad), 2
            )

    top_productos = sorted(
        productos.values(),
        key=lambda fila: (fila["total"], fila["cantidad"]),
        reverse=True,
    )[:8]

    for fila in top_productos:
        fila["participacion"] = (
            round(fila["total"] / total_facturado * 100, 1)
            if total_facturado
            else 0
        )

    clientes = {}
    for factura in validas:
        usuario = factura.usuario_nombre
        if not usuario:
            continue
        clave = usuario.casefold()
        fila = clientes.setdefault(clave, {
            "usuario": usuario,
            "nombre": "",
            "facturas": 0,
            "total": 0.0,
        })
        if factura.usuario:
            fila["nombre"] = (
                f"{factura.usuario.nombres} {factura.usuario.apellidos}"
            ).strip()
        fila["facturas"] += 1
        fila["total"] = round(fila["total"] + float(factura.total), 2)

    top_clientes = sorted(
        clientes.values(),
        key=lambda fila: (fila["total"], fila["facturas"]),
        reverse=True,
    )[:5]

    ultimas = sorted(
        facturas,
        key=lambda f: (str(f.fecha), f.numero),
        reverse=True,
    )[:6]

    porcentaje_cobrado = (
        round(total_cobrado / total_facturado * 100, 1)
        if total_facturado
        else 0
    )

    return {
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "resumen": {
            "total_facturado": total_facturado,
            "total_cobrado": total_cobrado,
            "total_pendiente": total_pendiente,
            "porcentaje_cobrado": porcentaje_cobrado,
            "ticket_promedio": (
                round(total_facturado / len(validas), 2) if validas else 0
            ),
            "facturas_total": len(facturas),
            "facturas_validas": len(validas),
            "facturas_canceladas": len(facturas) - len(validas),
            "facturas_pendientes": facturas_pendientes,
            "clientes": len(clientes_unicos),
            "productos_vendidos": productos_vendidos,
        },
        "por_estado": por_estado,
        "por_mes": por_mes,
        "actividad_envios": _actividad_envios(envios),
        "top_productos": top_productos,
        "top_clientes": top_clientes,
        "ultimas_facturas": [
            {
                "numero": f.numero,
                "fecha": str(f.fecha),
                "usuario": f.usuario_nombre,
                "total": float(f.total),
                "estado": f.estado,
            }
            for f in ultimas
        ],
    }


# ===== ENVÍOS =====
def _filtros_disponibles():
    """Facturas a domicilio pendientes y sin envío activo asignado."""
    ocupadas = (
        select(EnvioFactura.factura_id)
        .join(Envio, Envio.id == EnvioFactura.envio_id)
        .where(Envio.estado != "cancelado")
    )
    return [
        Factura.a_domicilio.is_(True),
        Factura.estado.in_(("pendiente", "en_envio")),
        ~Factura.id.in_(ocupadas),
    ]


def _filtro_busqueda_disponibles(termino):
    """Búsqueda por factura, cliente, dirección o producto."""
    return or_(
        func.cast(Factura.numero, String).contains(termino),
        _columna_texto(
            Factura.usuario_legado,
            Usuario.nombres,
            Usuario.apellidos,
            Usuario.usuario,
            Factura.direccion,
            Factura.ubicacion,
        ).contains(termino),
        Factura.items.any(
            _columna_texto(FacturaItem.producto_nombre).contains(termino)
        ),
    )


async def listar_envios(
    pagina=1,
    por_pagina=8,
    disponibles_pagina=1,
    disponibles_por_pagina=8,
    busqueda="",
):
    async with sesion_bd() as sesion:
        total = int(
            await sesion.scalar(select(func.count()).select_from(Envio)) or 0
        )
        pagina, total_paginas, desplazamiento = _paginar(
            total, pagina, por_pagina
        )
        envios = list(
            await sesion.scalars(
                select(Envio)
                .order_by(Envio.fecha.desc(), Envio.id.desc())
                .offset(desplazamiento)
                .limit(por_pagina)
            )
        )

        filtros = _filtros_disponibles()
        termino = _normalizar_busqueda(busqueda)
        consulta_disponibles = (
            select(Factura)
            .outerjoin(Usuario, Usuario.id == Factura.usuario_id)
            .where(*filtros)
        )
        if termino:
            consulta_disponibles = consulta_disponibles.where(
                _filtro_busqueda_disponibles(termino)
            )

        disponibles_total = int(
            await sesion.scalar(
                select(func.count())
                .select_from(Factura)
                .outerjoin(Usuario, Usuario.id == Factura.usuario_id)
                .where(
                    *filtros,
                    *(
                        [_filtro_busqueda_disponibles(termino)]
                        if termino
                        else []
                    ),
                )
            )
            or 0
        )
        (
            disponibles_pagina,
            disponibles_total_paginas,
            disponibles_desplazamiento,
        ) = _paginar(
            disponibles_total, disponibles_pagina, disponibles_por_pagina
        )
        disponibles = list(
            await sesion.scalars(
                consulta_disponibles.order_by(
                    Factura.numero.desc(),
                    Factura.fecha.desc(),
                    Factura.id.desc(),
                )
                .offset(disponibles_desplazamiento)
                .limit(disponibles_por_pagina)
            )
        )

        # Resumen global (independiente de la búsqueda y de la página).
        por_agrupar = int(
            await sesion.scalar(
                select(func.count())
                .select_from(Factura)
                .where(*filtros)
            )
            or 0
        )
        total_por_enviar = await sesion.scalar(
            select(func.coalesce(func.sum(Factura.total), 0)).where(*filtros)
        )

        resumen_filas = await sesion.execute(
            select(
                Envio.estado,
                func.count(EnvioFactura.factura_id),
                func.count(
                    case(
                        (
                            Factura.estado.notin_(("pagada", "cancelada")),
                            EnvioFactura.factura_id,
                        )
                    )
                ),
            )
            .outerjoin(
                EnvioFactura, EnvioFactura.envio_id == Envio.id
            )
            .outerjoin(Factura, Factura.id == EnvioFactura.factura_id)
            .group_by(Envio.id, Envio.estado)
        )

        activos = 0
        completados = 0
        facturas_en_envio = 0
        for estado, cantidad_facturas, abiertas in resumen_filas:
            if estado == "cancelado":
                continue
            if cantidad_facturas and not abiertas:
                completados += 1
            else:
                activos += 1
                facturas_en_envio += int(cantidad_facturas)

        desde, hasta = _rango(pagina, por_pagina, total, len(envios))
        disponibles_desde, disponibles_hasta = _rango(
            disponibles_pagina,
            disponibles_por_pagina,
            disponibles_total,
            len(disponibles),
        )

        return {
            "envios": [envio.to_publico() for envio in envios],
            "total": total,
            "pagina": pagina,
            "por_pagina": por_pagina,
            "total_paginas": total_paginas,
            "desde": desde,
            "hasta": hasta,
            "facturas_disponibles": [
                factura.to_dict() for factura in disponibles
            ],
            "disponibles_total": disponibles_total,
            "disponibles_pagina": disponibles_pagina,
            "disponibles_por_pagina": disponibles_por_pagina,
            "disponibles_total_paginas": disponibles_total_paginas,
            "disponibles_desde": disponibles_desde,
            "disponibles_hasta": disponibles_hasta,
            "resumen": {
                "activos": activos,
                "completados": completados,
                "facturas_en_envio": facturas_en_envio,
                "por_agrupar": por_agrupar,
                "total_por_enviar": float(total_por_enviar or 0),
            },
        }


async def _codigo_envio(sesion):
    for _ in range(10):
        codigo = f"ENV-{secrets.token_hex(3).upper()}"
        existe = await sesion.scalar(
            select(Envio.id).where(Envio.codigo == codigo)
        )
        if not existe:
            return codigo
    raise ErrorServicio("No se pudo generar el código del envío.", 500)


async def crear_envio(usuario_id, codigos, notas=""):
    async with sesion_bd() as sesion:
        facturas = []
        vistos = set()

        for entrada in codigos:
            codigo = str(entrada or "").strip()
            if not codigo:
                raise ErrorServicio(
                    "Hay una factura inválida en la selección.", 400
                )
            if codigo in vistos:
                raise ErrorServicio(
                    "Una factura está repetida en la selección.", 400
                )
            vistos.add(codigo)

            factura = await sesion.scalar(
                select(Factura)
                .where(Factura.codigo == codigo)
                .with_for_update(of=Factura)
            )
            if not factura:
                raise ErrorServicio(
                    "Alguna de las facturas ya no existe.", 404
                )
            if not factura.a_domicilio:
                raise ErrorServicio(
                    f"La factura #{factura.numero} no es un envío a domicilio.",
                    400,
                )
            if factura.estado in ("cancelada", "pagada"):
                raise ErrorServicio(
                    f"La factura #{factura.numero} está {factura.estado} "
                    "y no se puede agrupar.",
                    409,
                )

            ocupada = await sesion.scalar(
                select(EnvioFactura.envio_id)
                .join(Envio, Envio.id == EnvioFactura.envio_id)
                .where(
                    EnvioFactura.factura_id == factura.id,
                    Envio.estado != "cancelado",
                )
            )
            if ocupada:
                raise ErrorServicio(
                    f"La factura #{factura.numero} ya pertenece a otro envío.",
                    409,
                )

            facturas.append(factura)

        envio = Envio(
            id=uuid4().hex,
            codigo=await _codigo_envio(sesion),
            fecha=datetime.now(timezone.utc),
            estado="en_envio",
            creado_por_id=usuario_id,
            creado_por=await sesion.get(Usuario, usuario_id),
            notas=sin_etiquetas(notas).strip()[:300],
        )

        for orden, factura in enumerate(facturas):
            factura.estado = "en_envio"
            factura.motivo_cancelacion = ""
            envio.lineas.append(
                EnvioFactura(factura=factura, orden=orden)
            )

        sesion.add(envio)
        await sesion.flush()
        return envio.to_publico()


async def actualizar_envio(envio_id, estado):
    async with sesion_bd() as sesion:
        envio = await sesion.get(Envio, envio_id, with_for_update=True)
        if not envio:
            raise ErrorServicio("Envío no encontrado.", 404)
        if envio.estado == "cancelado":
            raise ErrorServicio("Este envío ya está cancelado.", 409)

        for linea in envio.lineas:
            factura = linea.factura
            if not factura or factura.estado == "cancelada":
                continue
            if estado == "entregado":
                # El envío se completó: las facturas quedan cobradas.
                factura.estado = "pagada"
                factura.motivo_cancelacion = ""
            elif factura.estado == "en_envio":
                # Al cancelar el envío, las facturas vuelven a estar pendientes.
                factura.estado = "pendiente"
                factura.motivo_cancelacion = ""

        envio.estado = estado
        await sesion.flush()
        return envio.to_publico()
