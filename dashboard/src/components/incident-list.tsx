import * as React from "react"
import { CircleCheckIcon, CircleDotIcon, TimerIcon } from "lucide-react"

import { IncidentCard, type IncidentPatch } from "@/components/incident-card"
import { IncidentFiltersBar } from "@/components/incident-filters-bar"
import { UNIT_STATUS_LABEL, type Incident, type IncidentStatus, type Unit, type UnitStatus } from "@/data/incidents"
import type { IncidentFilters } from "@/lib/incident-filters"

type Group = "open" | "active" | "closed"
const GROUP: Record<IncidentStatus, Group> = {
  nowe: "open",
  ocenione: "open",
  przydzielone: "active",
  w_toku: "active",
  zakonczone: "closed",
  anulowane: "closed",
}

// Liczniki jednostek liczy baza (tu: dane przykładowe), nie model.
const UNIT_COUNTERS: UnitStatus[] = ["wolna", "wyslana", "na_miejscu"]

const COUNTERS = [
  { key: "open", label: "Nowe i ocenione", icon: CircleDotIcon, tone: "bg-orange-100 text-orange-700 dark:bg-orange-950 dark:text-orange-300" },
  { key: "active", label: "W toku", icon: TimerIcon, tone: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300" },
  { key: "closed", label: "Zakończone", icon: CircleCheckIcon, tone: "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300" },
] as const

export function IncidentList({
  incidents,
  units,
  visible,
  filters,
  onFiltersChange,
  selectedId,
  onSelect,
  onChange,
}: {
  incidents: Incident[] // wszystkie (do liczników)
  units: Unit[]
  visible: Incident[] // po filtrach i sortowaniu (lista i mapa)
  filters: IncidentFilters
  onFiltersChange: (f: IncidentFilters) => void
  selectedId: number | null
  onSelect: (id: number | null) => void
  onChange: (id: number, patch: IncidentPatch) => void
}) {
  const cardRefs = React.useRef(new Map<number, HTMLElement>())

  const counts: Record<Group, number> = { open: 0, active: 0, closed: 0 }
  for (const i of incidents) counts[GROUP[i.status]]++
  const unitCount = (s: UnitStatus) => units.filter((u) => u.status === s).length

  // Po kliknięciu pinezki przewiń listę do rozwiniętej karty.
  React.useEffect(() => {
    if (selectedId == null) return
    cardRefs.current.get(selectedId)?.scrollIntoView({ block: "nearest", behavior: "smooth" })
  }, [selectedId])

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-col gap-4 px-6 pt-5 pb-3">
        <h2 className="text-2xl font-semibold">Zgłoszenia</h2>
        <div className="grid grid-cols-3 gap-3">
          {COUNTERS.map(({ key, label, icon: Icon, tone }) => (
            <div key={key} className="flex items-start gap-2">
              <span className={`mt-0.5 flex size-6 items-center justify-center rounded-md ${tone}`}>
                <Icon className="size-3.5" aria-hidden="true" />
              </span>
              <div className="flex flex-col">
                <span className="text-xs text-muted-foreground">{label}</span>
                <span className="text-2xl font-semibold tabular-nums">{counts[key]}</span>
              </div>
            </div>
          ))}
        </div>
        <p className="-mt-1 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Jednostki:</span>
          {UNIT_COUNTERS.map((s) => (
            <span key={s}>
              {UNIT_STATUS_LABEL[s].toLowerCase()} <b className="text-foreground tabular-nums">{unitCount(s)}</b>
            </span>
          ))}
        </p>
        <IncidentFiltersBar filters={filters} onChange={onFiltersChange} />
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-6 pb-6">
        {visible.map((incident) => (
          <IncidentCard
            key={incident.id}
            incident={incident}
            expanded={incident.id === selectedId}
            onToggle={() => onSelect(incident.id === selectedId ? null : incident.id)}
            onChange={(patch) => onChange(incident.id, patch)}
            cardRef={(el) => {
              if (el) cardRefs.current.set(incident.id, el)
              else cardRefs.current.delete(incident.id)
            }}
          />
        ))}
        {visible.length === 0 && (
          <p className="py-8 text-center text-sm text-muted-foreground">Brak zgłoszeń dla wybranych filtrów</p>
        )}
      </div>
    </div>
  )
}
