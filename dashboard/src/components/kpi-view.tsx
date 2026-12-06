import {
  CONFIDENCE_REVIEW_THRESHOLD,
  PRIORITY_STYLE,
  type Incident,
  type Unit,
  type UnitStatus,
} from "@/data/incidents"
import { ALL_PRIORITIES } from "@/lib/incident-filters"
import { cn } from "@/lib/utils"

const isOpen = (i: Incident) => i.status !== "zakonczone" && i.status !== "anulowane"
const gapMinutes = (i: Incident) =>
  i.gap && i.gap.windowMin != null ? i.gap.etaMin - i.gap.windowMin : null

function Kpi({
  label,
  value,
  hint,
  tone,
}: {
  label: string
  value: React.ReactNode
  hint?: string
  tone?: "alert" | "warn"
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-1 rounded-xl border bg-card p-4",
        tone === "alert" && "border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/40",
        tone === "warn" && "border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/40",
      )}
    >
      <span className="truncate text-sm text-muted-foreground" title={label}>{label}</span>
      <span className="text-3xl font-semibold tabular-nums">{value}</span>
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h2>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{children}</div>
    </section>
  )
}

// Najważniejsze liczby dla dyżurnego. Liczone z danych (docelowo: z bazy), nie przez model.
export function KpiView({ incidents, units }: { incidents: Incident[]; units: Unit[] }) {
  const open = incidents.filter(isOpen)
  const p1 = open.filter((i) => i.priority.value === "P1").length
  const gaps = open.map(gapMinutes).filter((g): g is number => g != null && g > 0)
  const review = open.filter((i) =>
    Object.values(i.labels).some((l) => l.confidence < CONFIDENCE_REVIEW_THRESHOLD),
  ).length
  const awaitingApproval = open.filter(
    (i) => (i.scenario.value === 2 || i.scenario.value === 4) && !i.unitsApproved,
  ).length
  const operatorChanged = incidents.filter((i) =>
    [i.priority, i.kind, i.scenario].some((f) => f.source === "operator"),
  ).length
  const volunteersActive = open
    .flatMap((i) => i.volunteers)
    .filter((a) => a.status === "zgoda" || a.status === "w_toku").length
  const toVolunteers = open.filter((i) => i.scenario.value === 1 || i.scenario.value === 3).length
  const unitCount = (s: UnitStatus) => units.filter((u) => u.status === s).length

  return (
    <div className="flex flex-col gap-6 overflow-y-auto">
      <Section title="Wymaga uwagi">
        <Kpi label="Zagrożenie życia (P1)" value={p1} hint="otwarte zgłoszenia" tone={p1 > 0 ? "alert" : undefined} />
        <Kpi
          label="Luka w pomocy"
          value={gaps.length}
          hint={gaps.length ? `najdłuższa ${Math.max(...gaps)} min` : "służby wszędzie zdążą"}
          tone={gaps.length ? "alert" : undefined}
        />
        <Kpi label="Czeka na zgodę" value={awaitingApproval} hint="wysłanie jednostek przez dyżurnego" tone={awaitingApproval ? "warn" : undefined} />
        <Kpi
          label="Etykiety do sprawdzenia"
          value={review}
          hint={`pewność poniżej ${CONFIDENCE_REVIEW_THRESHOLD * 100}%`}
          tone={review ? "warn" : undefined}
        />
      </Section>

      <Section title="Zgłoszenia">
        <Kpi label="Otwarte" value={open.length} hint={`z ${incidents.length} wszystkich`} />
        <Kpi label="Dla wolontariuszy" value={toVolunteers} hint="scenariusz 1 i 3" />
        <Kpi label="Poprawione ręcznie" value={operatorChanged} hint="operator zmienił pole AI" />
        <Kpi label="Zakończone" value={incidents.length - open.length} hint="lub anulowane" />
      </Section>

      <Section title="Otwarte według priorytetu">
        {ALL_PRIORITIES.map((p) => (
          <Kpi
            key={p}
            label={`${p} · ${PRIORITY_STYLE[p].label}`}
            value={
              <span className="flex items-center gap-2">
                <span aria-hidden="true" className="size-3 rounded-full" style={{ backgroundColor: PRIORITY_STYLE[p].color }} />
                {open.filter((i) => i.priority.value === p).length}
              </span>
            }
          />
        ))}
      </Section>

      <Section title="Zasoby">
        <Kpi label="Jednostki wolne" value={unitCount("wolna")} hint={`z ${units.length}`} />
        <Kpi label="Jednostki w drodze" value={unitCount("wyslana")} hint="do zgłoszenia" />
        <Kpi label="Jednostki na miejscu" value={unitCount("na_miejscu")} hint="w akcji" />
        <Kpi label="Wolontariusze w akcji" value={volunteersActive} hint="zgoda lub w toku" />
      </Section>
    </div>
  )
}
