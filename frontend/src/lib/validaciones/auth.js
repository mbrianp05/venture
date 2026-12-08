import { z } from 'zod'
import { SCORE_MINIMO } from '../password'
import {
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  USUARIO_PATTERN,
  emailOpcional,
  textoObligatorio,
} from './comun'

const MENSAJE_USUARIO =
  'Entre 3 y 30 caracteres: letras, números, puntos, guiones o guiones bajos.'

function usuarioObligatorio() {
  return textoObligatorio('Elige un nombre de usuario.').regex(
    USUARIO_PATTERN,
    MENSAJE_USUARIO,
  )
}

function esquemaPassword(score = 0) {
  return z
    .string({ error: 'Elige una contraseña.' })
    .min(1, 'Elige una contraseña.')
    .min(PASSWORD_MIN_LENGTH, `Usa al menos ${PASSWORD_MIN_LENGTH} caracteres.`)
    .max(
      PASSWORD_MAX_LENGTH,
      `Usa como máximo ${PASSWORD_MAX_LENGTH} caracteres.`,
    )
    .refine(
      () => score >= SCORE_MINIMO,
      'La contraseña es fácil de adivinar: suma palabras.',
    )
}

export function esquemaLogin() {
  return z.object({
    usuario: textoObligatorio('Ingresa tu usuario.'),
    password: z
      .string({ error: 'Ingresa tu contraseña.' })
      .min(1, 'Ingresa tu contraseña.'),
  })
}

export function esquemaRegistro(scorePassword = 0) {
  return z
    .object({
      nombres: textoObligatorio('Ingresa tus nombres.', {
        max: 80,
        mensajeMax: 'Los nombres son demasiado largos.',
      }),
      apellidos: textoObligatorio('Ingresa tus apellidos.', {
        max: 80,
        mensajeMax: 'Los apellidos son demasiado largos.',
      }),
      usuario: usuarioObligatorio(),
      email: emailOpcional(),
      password: esquemaPassword(scorePassword),
      repetir: z
        .string({ error: 'Repite la contraseña.' })
        .min(1, 'Repite la contraseña.'),
    })
    .refine((datos) => datos.password === datos.repetir, {
      path: ['repetir'],
      message: 'Las contraseñas no coinciden.',
    })
}

export function esquemaPerfil() {
  return z.object({
    usuario: usuarioObligatorio(),
    email: emailOpcional(),
  })
}

export function esquemaCambioPassword(scorePassword = 0) {
  return z
    .object({
      password_actual: z
        .string({ error: 'Ingresa tu contraseña actual.' })
        .min(1, 'Ingresa tu contraseña actual.'),
      password_nueva: esquemaPassword(scorePassword),
      password_repetir: z
        .string({ error: 'Repite la nueva contraseña.' })
        .min(1, 'Repite la nueva contraseña.'),
    })
    .refine((datos) => datos.password_nueva === datos.password_repetir, {
      path: ['password_repetir'],
      message: 'Las contraseñas no coinciden.',
    })
    .refine((datos) => datos.password_nueva !== datos.password_actual, {
      path: ['password_nueva'],
      message: 'Usa una contraseña distinta a la actual.',
    })
}
