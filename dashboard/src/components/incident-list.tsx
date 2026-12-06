import * as React from "react"
import {
  CircleCheckIcon,
  CircleDotIcon,
  MapIcon,
  MapPinIcon,
  NavigationIcon,
  PanelLeftOpenIcon,
  TimerIcon,
} from "lucide-react"

import { IncidentCard, type IncidentPatch } from "@/components/incident-card"
import { IncidentFiltersBar } from "@/components/incident-filters-bar"
import { Button } from "@/components/ui/button"
import type { Incident, IncidentStatus, Unit, UnitStatus } from "@/data/incidents"
import type { IncidentFilters } from "@/lib/incident-filters"
import { cn } from "@/lib/utils"

type Group = "open" | "active" | "closed"
const GROUP: Record<IncidentStatus, Group> = {
  nowe: "open",
  ocenione: "open",
  przydzielone: "active",
  w_toku: "active",
  zakonczone: "closed",
  anulowane: "closed",
}

type StatDef = {
  label: string
  icon: React.ComponentType<{ className?: string }>
  tone: string
}

const INCIDENT_STATS: Record<Group, StatDef> = {
  open: { label: "Nowe", icon: CircleDotIcon, tone: "bg-orange-100 text-orange-700 dark:bg-orange-950 dark:text-orange-300" },
  active: { label: "W toku", icon: TimerIcon, tone: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300" },
  closed: { label: "Zakończone", icon: CircleCheckIcon, tone: "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300" },
}

// Liczniki jednostek liczy baza (tu: dane przykładowe), nie model. Kolory jak kwadraty jednostek na mapie.
const UNIT_STATS: Partial<Record<UnitStatus, StatDef>> = {
  wolna: { label: "Wolne", icon: CircleCheckIcon, tone: "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300" },
  wyslana: { label: "W drodze", icon: NavigationIcon, tone: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300" },
  na_miejscu: { label: "Na miejscu", icon: MapPinIcon, tone: "bg-violet-100 text-violet-700 dark:bg-violet-950 dark:text-violet-300" },
}

// Jeden wygląd dla wszystkich liczników: ikona, opis, liczba.
function Stat({ def, value }: { def: StatDef; value: number }) {
  const Icon = def.icon
  return (
    <div className="flex items-center gap-2">
      <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-md", def.tone)}>
        <Icon className="size-3.5" aria-hidden="true" />
      </span>
      <div className="flex flex-col leading-tight">
        <span className="text-[11px] text-muted-foreground">{def.label}</span>
        <span className="text-base font-semibold tabular-nums">{value}</span>
      </div>
    </div>
  )
}

function StatRow({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{title}</h3>
      <div className="grid grid-cols-3 gap-3">{children}</div>
    </div>
  )
}

export function IncidentList({
  incidents,
  units,
  visible,
  filters,
  onFiltersChange,
  selectedId,
  onSelect,
  onChange,
  expanded,
  onToggleExpanded,
}: {
  incidents: Incident[] // wszystkie (do liczników)
  units: Unit[]
  visible: Incident[] // po filtrach i sortowaniu (lista i mapa)
  filters: IncidentFilters
  onFiltersChange: (f: IncidentFilters) => void
  selectedId: number | null
  onSelect: (id: number | null) => void
  onChange: (id: number, patch: IncidentPatch) => void
  expanded: boolean // lista na całą szerokość, bez mapy
  onToggleExpanded: () => void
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
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-2xl font-semibold">Zgłoszenia</h2>
          <Button variant="outline" size="sm" onClick={onToggleExpanded}>
            {expanded ? (
              <>
                <MapIcon /> Pokaż mapę
              </>
            ) : (
              <>
                <PanelLeftOpenIcon /> Ukryj mapę
              </>
            )}
          </Button>
        </div>
        <div className={cn("grid gap-4", expanded ? "max-w-4xl grid-cols-2" : "grid-cols-1")}>
          <StatRow title="Zgłoszenia">
            {(Object.keys(INCIDENT_STATS) as Group[]).map((g) => (
              <Stat key={g} def={INCIDENT_STATS[g]} value={counts[g]} />
            ))}
          </StatRow>
          <StatRow title="Jednostki">
            {(Object.keys(UNIT_STATS) as UnitStatus[]).map((u) => (
              <Stat key={u} def={UNIT_STATS[u]!} value={unitCount(u)} />
            ))}
          </StatRow>
        </div>
        <div className={cn(expanded && "max-w-md")}>
          <IncidentFiltersBar filters={filters} onChange={onFiltersChange} />
        </div>
      </div>
      <div
        className={cn(
          "min-h-0 flex-1 overflow-y-auto px-6 pb-6",
          // Bez mapy: karty zawijane w rzędy; rząd ma wysokość najwyższej karty, więc nic nie nachodzi.
          expanded ? "flex flex-wrap content-start items-start gap-3" : "flex flex-col gap-3",
        )}
      >
        {visible.map((incident) => (
          <IncidentCard
            key={incident.id}
            incident={incident}
            expanded={incident.id === selectedId}
            onToggle={() => onSelect(incident.id === selectedId ? null : incident.id)}
            onChange={(patch) => onChange(incident.id, patch)}
            // Bez mapy: zwinięte karty po ok. 400 px, rozwinięta na cały rząd.
            className={
              expanded ? (incident.id === selectedId ? "basis-full" : "min-w-0 grow basis-[400px]") : undefined
            }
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
