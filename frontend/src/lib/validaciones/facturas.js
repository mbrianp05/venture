import { z } from 'zod'

const MENSAJE_DIRECCION = 'Escribe la dirección de entrega.'
export const MAX_DIRECCION = 200
export const MAX_NOTAS_ENVIO = 300

export function esquemaEntrega() {
  return z
    .object({
      a_domicilio: z.boolean({ error: 'La forma de entrega no es válida.' }),
      direccion: z
        .string({ error: MENSAJE_DIRECCION })
        .trim()
        .max(MAX_DIRECCION, 'La dirección es demasiado larga.'),
    })
    .refine((datos) => !datos.a_domicilio || datos.direccion.length > 0, {
      path: ['direccion'],
      message: MENSAJE_DIRECCION,
    })
}

export function esquemaNuevoEnvio() {
  return z.object({
    facturas: z
      .array(
        z.string({ error: 'Hay una factura inválida en la selección.' }),
        { error: 'Selecciona al menos una factura para el envío.' },
      )
      .min(1, 'Selecciona al menos una factura para el envío.'),
    notas: z
      .string({ error: 'Las notas no son válidas.' })
      .trim()
      .max(
        MAX_NOTAS_ENVIO,
        `Las notas no pueden superar los ${MAX_NOTAS_ENVIO} caracteres.`,
      ),
  })
}
