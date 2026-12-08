import { z } from 'zod'
import { numero, textoObligatorio } from './comun'

export const MAX_FOTOS = 8
export const MAX_BYTES_FOTO = 10 * 1024 * 1024
export const MAX_NOMBRE_PRODUCTO = 120
export const MAX_UNIDAD = 30
export const MAX_CATEGORIA = 60

const MENSAJE_PRECIO = 'El precio tiene que ser mayor a cero.'
const MENSAJE_STOCK =
  'El stock tiene que ser un número entero mayor o igual a cero.'
const MENSAJE_PORCENTAJE =
  'El descuento tiene que ser un porcentaje entre 0 y 100.'
const MENSAJE_FECHAS = 'Elige las fechas de inicio y fin del descuento.'

function esquemaDescuento() {
  return z
    .object({
      porcentaje: numero(MENSAJE_PORCENTAJE).refine(
        (valor) => Number.isFinite(valor) && valor > 0 && valor < 100,
        MENSAJE_PORCENTAJE,
      ),
      desde: z
        .string({ error: MENSAJE_FECHAS })
        .min(1, MENSAJE_FECHAS),
      hasta: z
        .string({ error: MENSAJE_FECHAS })
        .min(1, MENSAJE_FECHAS),
    })
    .refine((datos) => datos.desde <= datos.hasta, {
      path: ['hasta'],
      message: 'La fecha de fin del descuento no puede ser anterior al inicio.',
    })
}

export function esquemaProducto() {
  return z.object({
    nombre: textoObligatorio('Escribe un nombre para el producto.', {
      max: MAX_NOMBRE_PRODUCTO,
      mensajeMax: 'El nombre es demasiado largo.',
    }),
    precio: numero(MENSAJE_PRECIO).refine(
      (valor) => Number.isFinite(valor) && valor > 0,
      MENSAJE_PRECIO,
    ),
    stock: numero(MENSAJE_STOCK).refine(
      (valor) => Number.isInteger(valor) && valor >= 0,
      MENSAJE_STOCK,
    ),
    unidad_medida: z
      .string({ error: 'La unidad no es válida.' })
      .trim()
      .max(MAX_UNIDAD, 'La unidad es demasiado larga.')
      .transform((valor) => valor || 'unidad'),
    descripcion: z
      .string({ error: 'La descripción no es válida.' })
      .trim(),
    categoria: z
      .string({ error: 'La categoría no es válida.' })
      .trim()
      .transform((valor) => valor.slice(0, MAX_CATEGORIA)),
    descuento: esquemaDescuento().nullable().optional(),
  })
}

/**
 * Valida las fotos nuevas antes de subirlas.
 * Devuelve el mensaje de error (o "") y las fotos que caben en el límite.
 */
export function validarFotosNuevas(files, cantidadActual) {
  if (files.some((file) => !file.type.startsWith('image/'))) {
    return { error: 'Solo se pueden subir imágenes.', aceptadas: [] }
  }

  if (files.some((file) => file.size > MAX_BYTES_FOTO)) {
    return { error: 'Cada foto puede pesar hasta 10 MB.', aceptadas: [] }
  }

  const espacio = Math.max(0, MAX_FOTOS - cantidadActual)
  if (espacio === 0) {
    return {
      error: `Puedes subir hasta ${MAX_FOTOS} fotos por producto.`,
      aceptadas: [],
    }
  }

  return {
    error:
      files.length > espacio
        ? `Se agregaron las primeras ${MAX_FOTOS} fotos.`
        : '',
    aceptadas: files.slice(0, espacio),
  }
}
