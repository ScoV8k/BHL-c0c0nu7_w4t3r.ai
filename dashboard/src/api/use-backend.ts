// Dane z bazy przez API. Każda zmiana w systemie zostawia wpis w dzienniku, a /ws wysyła nowe wpisy,
// więc po każdym zdarzeniu pobieramy stan od nowa (przy kilkunastu zgłoszeniach to tanie i zawsze spójne).
// Gdy API nie odpowiada: tryb "demo" (dane przykładowe w przeglądarce), co kilka sekund próba połączenia.
import * as React from "react"

import type { Incident, Unit } from "@/data/incidents"
import type { Volunteer } from "@/data/volunteers"
import type { AuditEntry } from "@/lib/audit"
import { api, wsUrl } from "@/api/client"
import * as map from "@/api/map"

export type DataMode = "connecting" | "api" | "demo"
type Snapshot = {
  incidents: Incident[]
  units: Unit[]
  volunteers: Volunteer[]
  audit: Record<number, AuditEntry[]>
}
const EMPTY: Snapshot = { incidents: [], units: [], volunteers: [], audit: {} }
const RETRY_MS = 5000

/* eslint-disable @typescript-eslint/no-explicit-any */
async function load(): Promise<Snapshot> {
  const [list, res, vols, sms, log] = await Promise.all([
    api.get<any[]>("/incidents"),
    api.get<{ units: any[] }>("/resources"),
    api.get<any[]>("/volunteers"),
    api.get<any[]>("/sms?limit=1000"),
    api.get<any[]>("/audit?limit=1000"),
  ])
  // Lista nie zawiera transkrypcji i przydziałów: szczegóły każdego zgłoszenia.
  const details = await Promise.all(list.map((i) => api.get<any>(`/incidents/${i.id}`)))
  const done = new Map<number, number>()
  for (const d of details)
    for (const a of d.assignments ?? [])
      if (a.status === "zakonczony") done.set(a.volunteer_id, (done.get(a.volunteer_id) ?? 0) + 1)
  const audit: Record<number, AuditEntry[]> = {}
  for (const a of [...log].sort((x, y) => x.id - y.id)) {
    const id = map.auditIncidentId(a)
    if (id != null) (audit[id] ??= []).push(map.audit(a))
  }
  return {
    incidents: details.map(map.incident),
    units: res.units.map(map.unit),
    volunteers: vols.map((v) => map.volunteer(v, sms, done.get(v.id) ?? 0)),
    audit,
  }
}

export function useBackend() {
  const [mode, setMode] = React.useState<DataMode>("connecting")
  const [data, setData] = React.useState<Snapshot>(EMPTY)
  const [error, setError] = React.useState<string | null>(null)

  const refresh = React.useCallback(async (): Promise<Snapshot | null> => {
    try {
      const snap = await load()
      setData(snap)
      setMode("api")
      setError(null)
      return snap
    } catch (e) {
      setMode("demo")
      setError(e instanceof Error ? e.message : String(e))
      return null
    }
  }, [])

  // Połączenie: pierwsze pobranie, potem zdarzenia z /ws (z opóźnieniem, żeby zgrupować serię wpisów).
  React.useEffect(() => {
    let ws: WebSocket | null = null
    let alive = true
    let debounce: number | undefined
    let retry: number | undefined
    const connect = async () => {
      try {
        await api.get("/health")
      } catch {
        if (!alive) return
        setMode("demo")
        retry = window.setTimeout(connect, RETRY_MS)
        return
      }
      await refresh()
      if (!alive) return
      ws = new WebSocket(wsUrl())
      ws.onmessage = () => {
        window.clearTimeout(debounce)
        debounce = window.setTimeout(refresh, 250)
      }
      ws.onclose = () => {
        if (alive) retry = window.setTimeout(connect, RETRY_MS)
      }
    }
    connect()
    return () => {
      alive = false
      window.clearTimeout(debounce)
      window.clearTimeout(retry)
      ws?.close()
    }
  }, [refresh])

  return { mode, error, refresh, ...data }
}
