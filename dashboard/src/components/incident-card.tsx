import { CheckIcon, ChevronDownIcon, ClockIcon, HandIcon, MapPinIcon } from "lucide-react"

import { PriorityBadge } from "@/components/priority-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { Separator } from "@/components/ui/separator"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  CRITERIA_LABEL,
  OPTION_LABEL,
  PRIORITY_STYLE,
  STATUS_LABEL,
  type HandlingOption,
  type Incident,
  type Priority,
} from "@/data/incidents"
import { cn } from "@/lib/utils"

export type IncidentPatch = Partial<Pick<Incident, "priority" | "option" | "status">>

const FACT_LABEL: Record<keyof Incident["facts"], string> = {
  hazard: "Rodzaj",
  people: "Liczba osób",
  need: "Potrzeba",
  worsening: "Pogarsza się",
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
      {children}
    </h3>
  )
}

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
  const style = PRIORITY_STYLE[incident.priority]
  const pending = incident.status === "pending"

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
          <PriorityBadge priority={incident.priority} className="h-4 px-1.5 text-[10px]" />
        </span>
        <span className="text-sm tabular-nums">{incident.time}</span>
        <span className="truncate text-sm">{incident.address}</span>
        <span className="col-span-3 mt-1 line-clamp-1 text-sm text-muted-foreground">
          {incident.short}
        </span>
      </button>

      {expanded && (
        <div className="flex flex-col gap-4 px-4 pb-4">
          <Separator />
          <div className="flex flex-wrap gap-1.5">
            <Badge variant="secondary">Obsługa: {OPTION_LABEL[incident.option]}</Badge>
            <Badge variant="outline">{style.label}</Badge>
          </div>

          <section className="flex flex-col gap-1">
            <SectionLabel>Podsumowanie (LLM)</SectionLabel>
            <p className="text-sm leading-relaxed">{incident.summary}</p>
          </section>

          <section className="flex flex-col gap-1">
            <SectionLabel>Uzasadnienie priorytetu (AI)</SectionLabel>
            <p className="text-sm leading-relaxed text-muted-foreground">{incident.why}</p>
          </section>

          <section className="flex flex-col gap-2.5">
            <SectionLabel>Kryteria (basal-omni)</SectionLabel>
            {(Object.keys(CRITERIA_LABEL) as (keyof Incident["criteria"])[]).map((key) => {
              const pct = Math.round(incident.criteria[key] * 100)
              return (
                <div key={key} className="flex flex-col gap-1">
                  <div className="flex justify-between text-sm">
                    <span>{CRITERIA_LABEL[key]}</span>
                    <span className="font-semibold tabular-nums">{pct}%</span>
                  </div>
                  <Progress value={pct} className="h-1.5" aria-label={CRITERIA_LABEL[key]} />
                </div>
              )
            })}
            <div className="grid grid-cols-2 gap-1.5 pt-1">
              {(Object.keys(FACT_LABEL) as (keyof Incident["facts"])[]).map((key) => (
                <div key={key} className="rounded-md bg-muted px-2.5 py-1.5 text-xs">
                  <span className="text-muted-foreground">{FACT_LABEL[key]}: </span>
                  <span className="font-medium">{incident.facts[key]}</span>
                </div>
              ))}
            </div>
          </section>

          {pending ? (
            <section className="flex flex-col gap-3 rounded-lg bg-muted/60 p-3">
              <div className="flex flex-col gap-1.5">
                <SectionLabel>Priorytet</SectionLabel>
                <ToggleGroup
                  type="single"
                  variant="outline"
                  value={incident.priority}
                  onValueChange={(v) => v && onChange({ priority: v as Priority })}
                  className="w-full bg-background"
                >
                  {(["P1", "P2", "P3", "P4"] as Priority[]).map((p) => (
                    <ToggleGroupItem
                      key={p}
                      value={p}
                      aria-label={`${p}: ${PRIORITY_STYLE[p].label}`}
                      className={cn(
                        "h-10 flex-1 font-bold",
                        incident.priority === p && PRIORITY_STYLE[p].className,
                      )}
                    >
                      {p}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
              </div>
              <div className="flex flex-col gap-1.5">
                <SectionLabel>Sposób obsługi</SectionLabel>
                <ToggleGroup
                  type="single"
                  variant="outline"
                  value={String(incident.option)}
                  onValueChange={(v) => v && onChange({ option: Number(v) as HandlingOption })}
                  className="w-full bg-background"
                >
                  {([1, 2, 3] as HandlingOption[]).map((o) => (
                    <ToggleGroupItem key={o} value={String(o)} className="h-10 flex-1 text-xs">
                      {OPTION_LABEL[o]}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
              </div>
              <div className="flex gap-2">
                <Button size="lg" className="flex-2" onClick={() => onChange({ status: "approved" })}>
                  <CheckIcon /> Zatwierdź
                </Button>
                <Button
                  size="lg"
                  variant="outline"
                  className="flex-1 bg-background"
                  onClick={() => onChange({ status: "manual" })}
                >
                  <HandIcon /> Ręcznie
                </Button>
              </div>
            </section>
          ) : (
            <p className="rounded-md bg-muted p-3 text-sm">
              Decyzja podjęta: <b>{STATUS_LABEL[incident.status]}</b>
            </p>
          )}
        </div>
      )}
    </article>
  )
}
