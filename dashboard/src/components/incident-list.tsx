import * as React from "react"
import { CircleCheckIcon, CircleDotIcon, TimerIcon } from "lucide-react"

import { IncidentCard, type IncidentPatch } from "@/components/incident-card"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { statusGroup, type Incident, type StatusFilter } from "@/data/incidents"

const COUNTERS = [
  { key: "pending", label: "Do zatwierdzenia", icon: CircleDotIcon, tone: "bg-orange-100 text-orange-700 dark:bg-orange-950 dark:text-orange-300" },
  { key: "active", label: "W toku", icon: TimerIcon, tone: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300" },
  { key: "closed", label: "Zakończone", icon: CircleCheckIcon, tone: "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300" },
] as const

export function IncidentList({
  incidents,
  selectedId,
  onSelect,
  onChange,
}: {
  incidents: Incident[]
  selectedId: number | null
  onSelect: (id: number | null) => void
  onChange: (id: number, patch: IncidentPatch) => void
}) {
  const [filter, setFilter] = React.useState<StatusFilter>("all")
  const cardRefs = React.useRef(new Map<number, HTMLElement>())

  const counts = { pending: 0, active: 0, closed: 0 }
  for (const i of incidents) counts[statusGroup(i.status)]++

  // Wybrane zgłoszenie zawsze widoczne, nawet jeśli filtr by je ukrył (np. po kliknięciu pinezki).
  const visible = incidents.filter(
    (i) => filter === "all" || statusGroup(i.status) === filter || i.id === selectedId,
  )

  // Po kliknięciu pinezki przewiń listę do rozwiniętej karty.
  React.useEffect(() => {
    if (selectedId == null) return
    cardRefs.current.get(selectedId)?.scrollIntoView({ block: "nearest", behavior: "smooth" })
  }, [selectedId])

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-col gap-5 px-6 pt-6 pb-4">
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
        <Tabs value={filter} onValueChange={(v) => setFilter(v as StatusFilter)}>
          <TabsList className="w-full">
            <TabsTrigger value="all">Wszystkie</TabsTrigger>
            <TabsTrigger value="pending">Nowe</TabsTrigger>
            <TabsTrigger value="active">W toku</TabsTrigger>
            <TabsTrigger value="closed">Zakończone</TabsTrigger>
          </TabsList>
        </Tabs>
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
          <p className="py-8 text-center text-sm text-muted-foreground">Brak zgłoszeń w tym widoku</p>
        )}
      </div>
    </div>
  )
}
