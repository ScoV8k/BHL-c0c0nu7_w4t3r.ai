import * as React from "react"
import {
  AlertTriangleIcon,
  BanIcon,
  CheckIcon,
  CircleCheckIcon,
  PauseIcon,
  PlayIcon,
  SirenIcon,
  UserIcon,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  ASSIGNMENT_LABEL,
  CONFIDENCE_REVIEW_THRESHOLD,
  KIND_LABEL,
  LABEL_AXIS,
  PRIORITY_STYLE,
  SCENARIO_LABEL,
  usesServices,
  usesVolunteers,
  type EventKind,
  type Field,
  type Incident,
  type Labels,
  type Priority,
  type Scenario,
} from "@/data/incidents"
import { cn } from "@/lib/utils"

export type IncidentPatch = Partial<Incident>

const now = () => new Date().toTimeString().slice(0, 5)
// Zmiana przez operatora: źródło "operator" (AI już tego pola nie nadpisze).
const byOperator = <T,>(value: T): Field<T> => ({ value, source: "operator", at: now(), author: "Operator" })

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{children}</h3>
  )
}

function SourceBadge({ field }: { field: Field<unknown> }) {
  const operator = field.source === "operator"
  return (
    <span
      title={`Ustawione przez: ${field.author}, ${field.at}`}
      className={cn(
        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium",
        operator
          ? "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300"
          : "bg-muted text-muted-foreground",
      )}
    >
      {operator && <UserIcon className="size-3" aria-hidden="true" />}
      {operator ? "Operator" : "AI"} · {field.at}
    </span>
  )
}

function labelValue(key: keyof Labels, value: unknown) {
  if (key === "rodzaj_zdarzenia") return KIND_LABEL[value as EventKind]
  if (typeof value === "boolean") return value ? "tak" : "nie"
  return String(value)
}

function GapBox({ incident }: { incident: Incident }) {
  const g = incident.gap
  if (!g) return null
  if (g.windowMin == null) {
    return (
      <p className="rounded-md bg-muted px-3 py-2 text-sm">
        {g.unit} za <b>{g.etaMin} min</b> · brak okna krytycznego
      </p>
    )
  }
  const gap = g.etaMin - g.windowMin
  const late = gap > 0
  return (
    <p
      className={cn(
        "rounded-md px-3 py-2 text-sm",
        late
          ? "bg-red-50 text-red-900 dark:bg-red-950/50 dark:text-red-200"
          : "bg-green-50 text-green-900 dark:bg-green-950/50 dark:text-green-200",
      )}
    >
      {g.unit} za <b>{g.etaMin} min</b> · okno {g.windowMin} min ·{" "}
      {late ? (
        <b>luka w pomocy {gap} min</b>
      ) : (
        <b>służby zdążą</b>
      )}
    </p>
  )
}

export function IncidentDetails({
  incident,
  onChange,
}: {
  incident: Incident
  onChange: (patch: IncidentPatch) => void
}) {
  const [cancelling, setCancelling] = React.useState(false)
  const [reason, setReason] = React.useState("")
  const scenario = incident.scenario.value
  const finished = incident.status === "zakonczone" || incident.status === "anulowane"

  return (
    // max-w: czytelne wiersze także w widoku bez mapy, gdy karta zajmuje cały rząd
    <div className="flex max-w-3xl flex-col gap-4">
      <section className="flex flex-col gap-1">
        <SectionLabel>Streszczenie (LLM)</SectionLabel>
        <p className="text-sm leading-relaxed">{incident.summary}</p>
        <details className="mt-1 text-sm">
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
            Transkrypcja ({incident.transcript.length} fragmenty)
          </summary>
          <ol className="mt-2 flex flex-col gap-1 border-l-2 pl-3 text-muted-foreground">
            {incident.transcript.map((t, i) => (
              <li key={i}>„{t}”</li>
            ))}
          </ol>
        </details>
      </section>

      <section className="flex flex-col gap-2">
        <SectionLabel>Uzasadnienie (reguły)</SectionLabel>
        <div className="flex flex-wrap gap-1.5">
          {incident.reasons.map((r) => (
            <Badge key={r} variant="outline" className="h-auto py-0.5 whitespace-normal">
              {r}
            </Badge>
          ))}
        </div>
        <GapBox incident={incident} />
      </section>

      <section className="flex flex-col gap-2">
        <SectionLabel>Etykiety (basal-omni)</SectionLabel>
        {(Object.keys(LABEL_AXIS) as (keyof Labels)[]).map((key) => {
          const l = incident.labels[key]
          const pct = Math.round(l.confidence * 100)
          const review = l.confidence < CONFIDENCE_REVIEW_THRESHOLD
          return (
            <div key={key} className="flex flex-col gap-1">
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="text-muted-foreground">{LABEL_AXIS[key]}</span>
                <span className="flex items-center gap-2">
                  {review && (
                    <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900 dark:bg-amber-950 dark:text-amber-200">
                      <AlertTriangleIcon className="size-3" aria-hidden="true" /> do sprawdzenia
                    </span>
                  )}
                  <b>{labelValue(key, l.value)}</b>
                  <span className="w-9 text-right text-xs text-muted-foreground tabular-nums">{pct}%</span>
                </span>
              </div>
              <Progress
                value={pct}
                aria-label={`${LABEL_AXIS[key]}: pewność ${pct}%`}
                className={cn("h-1", review && "[&>*]:bg-amber-500")}
              />
            </div>
          )
        })}
        {incident.skillsRequired.length > 0 && (
          <p className="pt-1 text-sm">
            <span className="text-muted-foreground">Wymagane umiejętności: </span>
            {incident.skillsRequired.join(", ")}
          </p>
        )}
      </section>

      <section className="flex flex-col gap-3 rounded-lg bg-muted/60 p-3">
        <SectionLabel>Pola zgłoszenia</SectionLabel>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">Priorytet</span>
            <SourceBadge field={incident.priority} />
          </div>
          <ToggleGroup
            type="single"
            variant="outline"
            value={incident.priority.value}
            disabled={finished}
            onValueChange={(v) => v && onChange({ priority: byOperator(v as Priority) })}
            className="w-full bg-background"
          >
            {(["P1", "P2", "P3", "P4"] as Priority[]).map((p) => (
              <ToggleGroupItem
                key={p}
                value={p}
                aria-label={`${p}: ${PRIORITY_STYLE[p].label}`}
                className={cn(
                  "h-9 flex-1 font-bold",
                  incident.priority.value === p && PRIORITY_STYLE[p].className,
                )}
              >
                {p}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">Rodzaj zdarzenia</span>
            <SourceBadge field={incident.kind} />
          </div>
          <Select
            value={incident.kind.value}
            disabled={finished}
            onValueChange={(v) => onChange({ kind: byOperator(v as EventKind) })}
          >
            <SelectTrigger className="w-full bg-background" aria-label="Rodzaj zdarzenia">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(Object.keys(KIND_LABEL) as EventKind[]).map((k) => (
                <SelectItem key={k} value={k}>
                  {KIND_LABEL[k]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">Scenariusz</span>
            <SourceBadge field={incident.scenario} />
          </div>
          <Select
            value={String(scenario)}
            disabled={finished}
            onValueChange={(v) => onChange({ scenario: byOperator(Number(v) as Scenario) })}
          >
            <SelectTrigger className="w-full bg-background" aria-label="Scenariusz">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {([1, 2, 3, 4] as Scenario[]).map((s) => (
                <SelectItem key={s} value={String(s)}>
                  {s}. {SCENARIO_LABEL[s]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </section>

      {usesVolunteers(scenario) && (
        <section className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <SectionLabel>Wolontariusze</SectionLabel>
            {incident.volunteersPaused && (
              <Badge variant="outline" className="text-amber-700 dark:text-amber-300">
                wstrzymane
              </Badge>
            )}
          </div>
          {incident.volunteers.length === 0 ? (
            <p className="text-sm text-muted-foreground">Szukanie kandydatów…</p>
          ) : (
            <ul className="flex flex-col divide-y rounded-md border text-sm">
              {incident.volunteers.map((v) => (
                <li key={v.volunteer} className="flex items-center justify-between gap-2 px-3 py-1.5">
                  <span className="min-w-0">
                    <span className="font-medium">{v.volunteer}</span>
                    <span className="text-muted-foreground"> · {v.skills.join(", ")} · {v.distanceKm} km</span>
                  </span>
                  <Badge variant="secondary" className="shrink-0">
                    {ASSIGNMENT_LABEL[v.status]}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {!finished && (
        <section className="flex flex-col gap-2">
          <SectionLabel>Działania</SectionLabel>
          <div className="flex flex-wrap gap-2">
            {usesServices(scenario) && !incident.unitsApproved && (
              <Button
                className="flex-1"
                onClick={() => onChange({ unitsApproved: true, status: "przydzielone" })}
              >
                <SirenIcon /> Zatwierdź wysłanie jednostek
              </Button>
            )}
            {usesServices(scenario) && incident.unitsApproved && (
              <Button variant="outline" className="flex-1" onClick={() => onChange({ status: "zakonczone" })}>
                <CircleCheckIcon /> Zamknij zgłoszenie
              </Button>
            )}
            {usesVolunteers(scenario) && (
              <Button
                variant="outline"
                className="flex-1"
                onClick={() => onChange({ volunteersPaused: !incident.volunteersPaused })}
              >
                {incident.volunteersPaused ? (
                  <>
                    <PlayIcon /> Wznów wolontariuszy
                  </>
                ) : (
                  <>
                    <PauseIcon /> Wstrzymaj wolontariuszy
                  </>
                )}
              </Button>
            )}
            <Button
              variant="ghost"
              className="text-muted-foreground"
              onClick={() => setCancelling((c) => !c)}
              aria-expanded={cancelling}
            >
              <BanIcon /> Anuluj
            </Button>
          </div>
          {scenario === 1 && (
            <p className="text-xs text-muted-foreground">
              Zgłoszenie tylko dla wolontariuszy zamyka wolontariusz SMS-em „KONIEC”.
            </p>
          )}
          {cancelling && (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                if (!reason.trim()) return
                onChange({ status: "anulowane", cancelReason: reason.trim() })
                setCancelling(false)
              }}
            >
              <Input
                autoFocus
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Powód anulowania (wymagany)"
                aria-label="Powód anulowania"
              />
              <Button type="submit" variant="destructive" disabled={!reason.trim()}>
                <CheckIcon /> Anuluj zgłoszenie
              </Button>
            </form>
          )}
        </section>
      )}

      {incident.status === "anulowane" && incident.cancelReason && (
        <p className="rounded-md bg-muted p-3 text-sm">
          Anulowane. Powód: <b>{incident.cancelReason}</b>
        </p>
      )}
    </div>
  )
}
