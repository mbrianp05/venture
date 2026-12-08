import { z } from 'zod'

export const USUARIO_PATTERN = /^[A-Za-z0-9._-]{3,30}$/
export const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/

export const PASSWORD_MIN_LENGTH = 8
export const PASSWORD_MAX_LENGTH = 128
export const MAX_EMAIL = 254

/** Convierte el texto de un input numérico en número (acepta coma decimal). */
export function numeroDesdeTexto(valor) {
  if (typeof valor !== 'string') return valor
  const limpio = valor.trim().replace(',', '.')
  return limpio === '' ? undefined : Number(limpio)
}

/** Número validado con un mensaje en español; acepta strings de formulario. */
export function numero(mensaje) {
  return z.preprocess(
    numeroDesdeTexto,
    z.number({ error: mensaje }),
  )
}

/** Convierte las incidencias de Zod en `{ campo: primer mensaje }`. */
export function erroresDeZod(resultado) {
  if (resultado.success) return {}

  const errores = {}
  for (const incidencia of resultado.error.issues) {
    const campo = incidencia.path.map(String).join('.') || '_formulario'
    if (!errores[campo]) errores[campo] = incidencia.message
  }
  return errores
}

/** Devuelve `{ ok, datos, errores }` para no repetir `safeParse` en las vistas. */
export function validar(esquema, datos) {
  const resultado = esquema.safeParse(datos)
  return {
    ok: resultado.success,
    datos: resultado.success ? resultado.data : datos,
    errores: erroresDeZod(resultado),
  }
}

export function primerError(errores) {
  return Object.values(errores)[0] || ''
}

/** Texto obligatorio, recortado y con un máximo opcional. */
export function textoObligatorio(mensajeVacio, { max, mensajeMax } = {}) {
  let esquema = z
    .string({ error: mensajeVacio })
    .trim()
    .min(1, mensajeVacio)

  if (max) {
    esquema = esquema.max(max, mensajeMax || mensajeVacio)
  }

  return esquema
}

/** Correo opcional: vacío se acepta; con valor debe tener forma válida. */
export function emailOpcional() {
  return z
    .string({ error: 'Ingresa un correo electrónico válido.' })
    .trim()
    .max(MAX_EMAIL, 'Ingresa un correo electrónico válido.')
    .refine(
      (valor) => !valor || EMAIL_PATTERN.test(valor),
      'Ingresa un correo electrónico válido.',
    )
}
