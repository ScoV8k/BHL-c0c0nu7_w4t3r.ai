import type { Incident, IncidentStatus, Priority } from "@/data/incidents"

export type SortOrder = "newest" | "priority"
export type TimeRange = "hour" | "today" | "all"

export type IncidentFilters = {
  sort: SortOrder
  priorities: Priority[]
  statuses: IncidentStatus[]
  time: TimeRange
}

export const ALL_PRIORITIES: Priority[] = ["P1", "P2", "P3", "P4"]
export const ALL_STATUSES: IncidentStatus[] = [
  "pending",
  "approved",
  "dispatched",
  "progress",
  "manual",
  "closed",
]

export const DEFAULT_FILTERS: IncidentFilters = {
  sort: "newest",
  priorities: ALL_PRIORITIES,
  statuses: ALL_STATUSES.filter((s) => s !== "closed"),
  time: "all",
}

export function isDefaultFilters(f: IncidentFilters) {
  const same = <T,>(a: T[], b: T[]) => a.length === b.length && a.every((x) => b.includes(x))
  return (
    f.sort === DEFAULT_FILTERS.sort &&
    f.time === DEFAULT_FILTERS.time &&
    same(f.priorities, DEFAULT_FILTERS.priorities) &&
    same(f.statuses, DEFAULT_FILTERS.statuses)
  )
}

// Dane przykładowe mają tylko godzinę "HH:MM". Po podłączeniu backendu: prawdziwy znacznik czasu.
const minutes = (time: string) => {
  const [h, m] = time.split(":").map(Number)
  return h * 60 + m
}

const PRIORITY_RANK: Record<Priority, number> = { P1: 0, P2: 1, P3: 2, P4: 3 }

function compare(sort: SortOrder) {
  return (a: Incident, b: Incident) => {
    const byTime = minutes(b.time) - minutes(a.time) // nowsze wyżej
    const byPriority = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] // ważniejsze wyżej
    // Remis: przy "Najważniejsze" wyżej nowsze, przy "Najnowsze" wyżej ważniejsze.
    return sort === "priority" ? byPriority || byTime : byTime || byPriority
  }
}

/**
 * Jedno miejsce, które decyduje, co widać i w jakiej kolejności: lista i mapa używają tego samego wyniku.
 * Wybrane zgłoszenie zostaje widoczne, nawet jeśli filtr by je ukrył (żeby nie "zniknęło" po kliknięciu).
 */
export function applyFilters(
  incidents: Incident[],
  f: IncidentFilters,
  selectedId: number | null,
): Incident[] {
  const newest = Math.max(...incidents.map((i) => minutes(i.time)))
  const inTime = (i: Incident) => f.time !== "hour" || newest - minutes(i.time) <= 60

  return incidents
    .filter(
      (i) =>
        i.id === selectedId ||
        (f.priorities.includes(i.priority) && f.statuses.includes(i.status) && inTime(i)),
    )
    .sort(compare(f.sort))
}
