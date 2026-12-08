import { z } from 'zod'
import { numero } from './comun'

export const MAX_COSTO_ENVIO = 1_000_000
const MENSAJE_COSTO = 'Ingresa un monto válido, mayor o igual a cero.'

export function esquemaCostoEnvio() {
  return z.object({
    costo_envio: numero(MENSAJE_COSTO)
      .refine((valor) => valor >= 0, MENSAJE_COSTO)
      .refine(
        (valor) => valor <= MAX_COSTO_ENVIO,
        'El costo de envío es demasiado alto.',
      ),
  })
}
