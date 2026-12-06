// Flota jednostek. Liczniki wynikają z tej listy (w pełnym systemie liczy je baza, nie model).
// Docelowo: GET /resources, PATCH /units/{id}, POST /incidents/{id}/dispatch.
import * as React from "react"

import { UNITS, type EventKind, type Incident, type Unit, type UnitType } from "@/data/incidents"
import { distanceKm } from "@/sms/handle-sms"

// Jakie służby do jakiego rodzaju zdarzenia (wartości robocze, docs/DECISIONS.md).
const UNITS_FOR_KIND: Record<EventKind, UnitType[]> = {
  medical: ["karetka"],
  accident: ["karetka", "policja"],
  fire: ["straz"],
  missing_person: ["policja"],
  aftermath_of_natural_disaster: ["straz"],
  daily_help: ["policja"],
  other: ["policja"],
}

export type UnitPick = { type: UnitType; unit: Unit | null; km: number | null }

export function useFleet() {
  const [patches, setPatches] = React.useState<Record<string, Partial<Unit>>>({})
  // "Zwiększ obciążenie" (scena C): wszystkie wolne karetki zajęte innymi zdarzeniami.
  const [overloaded, setOverloaded] = React.useState(false)
  const units = React.useMemo(
    () =>
      UNITS.map((u) => {
        const v = { ...u, ...patches[u.id] }
        return overloaded && v.type === "karetka" && v.status === "wolna" ? { ...v, status: "wyslana" as const } : v
      }),
    [patches, overloaded],
  )

  // Propozycja: najbliższa wolna jednostka każdego potrzebnego typu.
  // pool: lista jednostek do wyboru (demo: ta flota, baza: jednostki z /resources)
  const suggest = (i: Incident, pool: Unit[] = units): UnitPick[] =>
    UNITS_FOR_KIND[i.kind.value].map((type) => {
      const best = pool
        .filter((u) => u.type === type && u.status === "wolna")
        .map((u) => ({ u, km: distanceKm(i.lat, i.lon, u.lat, u.lon) }))
        .sort((a, b) => a.km - b.km)[0]
      return { type, unit: best?.u ?? null, km: best ? Math.round(best.km * 10) / 10 : null }
    })

  const dispatch = React.useCallback(
    (ids: string[], incidentId: number) =>
      setPatches((p) => ({
        ...p,
        ...Object.fromEntries(ids.map((id) => [id, { ...p[id], status: "wyslana" as const, incidentId }])),
      })),
    [],
  )
  // Koniec zgłoszenia: jednostki wracają do puli (stabilna funkcja: liczy z bieżących poprawek).
  const release = React.useCallback(
    (incidentId: number) =>
      setPatches((p) => {
        const mine = UNITS.filter((u) => ({ ...u, ...p[u.id] }).incidentId === incidentId)
        return {
          ...p,
          ...Object.fromEntries(mine.map((u) => [u.id, { ...p[u.id], status: "wolna" as const, incidentId: undefined }])),
        }
      }),
    [],
  )

  return { units, overloaded, setOverloaded, suggest, dispatch, release }
}
