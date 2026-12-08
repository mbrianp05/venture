import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearch } from '@tanstack/react-router'
import InvoicesView from '../components/InvoicesView'
import { useAppState } from '../app-context'
import { useAuth } from '../auth-context'
import { getInvoices } from '../api'
import {
  puedeCambiarEstadoFactura,
  puedeVerTodasLasFacturas,
} from '../lib/roles'

const DATOS_VACIOS = {
  facturas: [],
  total: 0,
  pagina: 1,
  por_pagina: 9,
  total_paginas: 1,
  desde: 0,
  hasta: 0,
  conteos: { todas: 0, mias: 0 },
  resumen: { total: 0, canceladas: 0 },
}

export default function InvoicesPage() {
  const { user } = useAuth()
  const {
    invoicesVersion,
    selectedInvoice,
    onSelectInvoice,
    onClearInvoiceSelection,
    onUpdateInvoiceState,
  } = useAppState()
  const search = useSearch({ strict: false })
  const navigate = useNavigate()

  const [datos, setDatos] = useState(DATOS_VACIOS)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const consultaRef = useRef(null)
  const solicitudRef = useRef(0)
  const versionRef = useRef(invoicesVersion)

  const cargar = useCallback(async (consulta) => {
    consultaRef.current = consulta
    const solicitud = solicitudRef.current + 1
    solicitudRef.current = solicitud
    setLoading(true)
    try {
      const data = await getInvoices(consulta)
      if (solicitud !== solicitudRef.current) return
      setDatos(data)
      setError('')
    } catch (loadError) {
      if (solicitud !== solicitudRef.current) return
      setError(loadError.message)
    } finally {
      if (solicitud === solicitudRef.current) setLoading(false)
    }
  }, [])

  // Recargar la página actual cuando otra vista cambia facturas.
  useEffect(() => {
    if (versionRef.current === invoicesVersion) return
    versionRef.current = invoicesVersion
    if (consultaRef.current) cargar(consultaRef.current)
  }, [cargar, invoicesVersion])

  // Abrir una factura desde un envío: /facturas?factura=<codigo>.
  const codigoSolicitado = search?.factura
  useEffect(() => {
    if (!codigoSolicitado) return undefined
    let activo = true
    getInvoices({ codigo: codigoSolicitado, pagina: 1, por_pagina: 1 })
      .then((data) => {
        if (!activo) return
        const factura = data.facturas?.[0]
        if (factura) onSelectInvoice(factura)
      })
      .catch(() => {})
      .finally(() => {
        if (activo) navigate({ to: '/facturas', replace: true })
      })
    return () => {
      activo = false
    }
  }, [codigoSolicitado, navigate, onSelectInvoice])

  const reintentar = useCallback(() => {
    cargar(consultaRef.current || { pagina: 1, por_pagina: 9 })
  }, [cargar])

  return (
    <InvoicesView
      datos={datos}
      loading={loading}
      error={error}
      onConsultar={cargar}
      onRetry={reintentar}
      selectedInvoice={selectedInvoice}
      onSelect={onSelectInvoice}
      onClearSelection={onClearInvoiceSelection}
      onUpdateState={onUpdateInvoiceState}
      canUpdateState={puedeCambiarEstadoFactura(user)}
      showOwner={puedeVerTodasLasFacturas(user)}
      usuarioActual={user?.usuario || ''}
    />
  )
}
