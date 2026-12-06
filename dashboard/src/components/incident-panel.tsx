import { XIcon } from "lucide-react"

import { IncidentDetails, type IncidentPatch } from "@/components/incident-details"
import { PriorityBadge } from "@/components/priority-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { SCENARIO_LABEL, STATUS_LABEL, type Incident } from "@/data/incidents"

// Panel z prawej: pełne szczegóły jednego zgłoszenia (to, co wcześniej było w rozwiniętej karcie).
export function IncidentPanel({
  incident,
  onChange,
  onClose,
}: {
  incident: Incident
  onChange: (patch: IncidentPatch) => void
  onClose: () => void
}) {
  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-col gap-1.5 border-b px-5 pt-4 pb-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold tabular-nums">#{incident.id}</h2>
          <PriorityBadge priority={incident.priority.value} />
          <span className="text-sm text-muted-foreground">
            {STATUS_LABEL[incident.status]} · {incident.time}
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            className="ml-auto"
            onClick={onClose}
            aria-label="Zamknij szczegóły"
            title="Zamknij szczegóły"
          >
            <XIcon />
          </Button>
        </div>
        <p className="font-medium">{incident.short}</p>
        <div className="flex items-center justify-between gap-2">
          <p className="truncate text-sm text-muted-foreground">{incident.address}</p>
          <Badge variant="outline" className="shrink-0">
            {SCENARIO_LABEL[incident.scenario.value]}
          </Badge>
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
        {/* key: przy zmianie zgłoszenia formularz anulowania zaczyna od zera */}
        <IncidentDetails key={incident.id} incident={incident} onChange={onChange} />
      </div>
    </div>
  )
}
