import type { Incident, IncidentStatus, Unit, UnitStatus } from "@/data/incidents"

type Group = "open" | "active" | "closed"
const GROUP: Record<IncidentStatus, Group> = {
  nowe: "open",
  ocenione: "open",
  przydzielone: "active",
  w_toku: "active",
  zakonczone: "closed",
  anulowane: "closed",
}
const INCIDENT_STATS: Record<Group, string> = { open: "Nowe", active: "W toku", closed: "Zakończone" }
// Liczniki jednostek liczy baza (tu: dane przykładowe), nie model.
const UNIT_STATS: Partial<Record<UnitStatus, string>> = {
  wolna: "Wolne",
  wyslana: "W drodze",
  na_miejscu: "Na miejscu",
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex min-w-24 flex-col gap-0.5 rounded-lg border bg-card px-3 py-1.5 leading-tight">
      <span className="truncate text-[11px] text-muted-foreground">{label}</span>
      <span className="text-lg font-semibold tabular-nums">{value}</span>
    </div>
  )
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <h2 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{title}</h2>
      <div className="flex gap-2">{children}</div>
    </div>
  )
}

// Liczniki w jednym wierszu: zgłoszenia i jednostki obok siebie.
export function StatsBar({ incidents, units }: { incidents: Incident[]; units: Unit[] }) {
  const counts: Record<Group, number> = { open: 0, active: 0, closed: 0 }
  for (const i of incidents) counts[GROUP[i.status]]++
  const unitCount = (s: UnitStatus) => units.filter((u) => u.status === s).length

  return (
    <div className="flex flex-wrap gap-x-8 gap-y-2">
      <Group title="Stan zgłoszeń">
        {(Object.keys(INCIDENT_STATS) as Group[]).map((g) => (
          <Stat key={g} label={INCIDENT_STATS[g]} value={counts[g]} />
        ))}
      </Group>
      <Group title="Jednostki">
        {(Object.keys(UNIT_STATS) as UnitStatus[]).map((u) => (
          <Stat key={u} label={UNIT_STATS[u]!} value={unitCount(u)} />
        ))}
      </Group>
    </div>
  )
}
