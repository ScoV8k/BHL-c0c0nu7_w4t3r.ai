import { ChevronDownIcon, ClockIcon, MapPinIcon } from "lucide-react"

import { IncidentDetails, type IncidentPatch } from "@/components/incident-details"
import { PriorityBadge } from "@/components/priority-badge"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import { PRIORITY_STYLE, SCENARIO_LABEL, STATUS_LABEL, type Incident } from "@/data/incidents"
import { cn } from "@/lib/utils"

export type { IncidentPatch }


function MetaLabel({ icon, children }: { icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <span className="flex items-center gap-1 text-[11px] tracking-wide whitespace-nowrap text-muted-foreground uppercase [&>svg]:size-3">
      {icon}
      {children}
    </span>
  )
}

export function IncidentCard({
  incident,
  expanded,
  onToggle,
  onChange,
  cardRef,
}: {
  incident: Incident
  expanded: boolean
  onToggle: () => void
  onChange: (patch: IncidentPatch) => void
  cardRef?: (el: HTMLElement | null) => void
}) {
  const style = PRIORITY_STYLE[incident.priority.value]

  return (
    <article
      ref={cardRef}
      className={cn(
        "relative shrink-0 overflow-hidden rounded-lg border bg-card transition-shadow",
        expanded ? "shadow-lg ring-1 ring-foreground/10" : "hover:shadow-md",
      )}
    >
      {/* Pasek priorytetu: osobny element, prosty i przycięty przez zaokrąglenie karty */}
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-0 w-1"
        style={{ backgroundColor: style.color }}
      />
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="grid w-full grid-cols-[128px_64px_minmax(0,1fr)_16px] items-start gap-x-3 gap-y-1 px-4 py-3 text-left focus-visible:outline-2 focus-visible:outline-ring"
      >
        <span className="truncate text-[11px] tracking-wide whitespace-nowrap text-muted-foreground uppercase">
          {STATUS_LABEL[incident.status]}
        </span>
        <MetaLabel icon={<ClockIcon />}>Czas</MetaLabel>
        <MetaLabel icon={<MapPinIcon />}>Lokalizacja</MetaLabel>
        <ChevronDownIcon
          className={cn(
            "row-span-2 size-4 self-center text-muted-foreground transition-transform",
            expanded && "rotate-180",
          )}
        />
        <span className="flex items-center gap-1.5 font-semibold">
          #{incident.id}
          <PriorityBadge priority={incident.priority.value} className="h-4 px-1.5 text-[10px]" />
        </span>
        <span className="text-sm tabular-nums">{incident.time}</span>
        <span className="truncate text-sm">{incident.address}</span>
        <span className="col-span-3 mt-1 flex items-center gap-2 text-sm text-muted-foreground">
          <span className="line-clamp-1">{incident.short}</span>
          <Badge variant="outline" className="ml-auto shrink-0 text-[10px]">
            {SCENARIO_LABEL[incident.scenario.value]}
          </Badge>
        </span>
      </button>

      {expanded && (
        <div className="flex flex-col gap-4 px-4 pb-4">
          <Separator />
          <IncidentDetails incident={incident} onChange={onChange} />
        </div>
      )}
    </article>
  )
}
