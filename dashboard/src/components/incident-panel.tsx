import { XIcon } from "lucide-react"

import { IncidentDetails, type DetailsActions } from "@/components/incident-details"
import { PriorityBadge } from "@/components/priority-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { LiveDot } from "@/components/live-dot"
import { AwaitingAi } from "@/components/awaiting-ai"
import { useFlash } from "@/lib/use-flash"
import { SCENARIO_LABEL, STATUS_LABEL, type Incident } from "@/data/incidents"
import { cn } from "@/lib/utils"

// Panel z prawej: pełne szczegóły jednego zgłoszenia (to, co wcześniej było w rozwiniętej karcie).
export function IncidentPanel({
  incident,
  onClose,
  ...actions
}: DetailsActions & {
  incident: Incident
  onClose: () => void
}) {
  const priorityFlash = useFlash(incident.priority.value)
  const scenarioFlash = useFlash(incident.scenario.value)
  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-col gap-1.5 border-b px-5 pt-4 pb-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold tabular-nums">#{incident.id}</h2>
          {incident.awaitingAi && incident.priority.source !== "operator" ? (
            <AwaitingAi />
          ) : (
            <PriorityBadge
              key={incident.priority.value}
              priority={incident.priority.value}
              className={cn(priorityFlash && "ring-2 ring-amber-400 ring-offset-1")}
            />
          )}
          <span className="text-sm whitespace-nowrap text-muted-foreground">
            {STATUS_LABEL[incident.status]} · {incident.time}
          </span>
          {incident.callActive && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap text-red-700 dark:text-red-400">
              <LiveDot /> rozmowa trwa
            </span>
          )}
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
          {!(incident.awaitingAi && incident.scenario.source !== "operator") && (
            <Badge variant="outline" className={cn("shrink-0", scenarioFlash && "ring-2 ring-amber-400")}>
              {SCENARIO_LABEL[incident.scenario.value]}
            </Badge>
          )}
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
        {/* key: przy zmianie zgłoszenia formularz anulowania zaczyna od zera */}
        <IncidentDetails key={incident.id} incident={incident} {...actions} />
      </div>
    </div>
  )
}
