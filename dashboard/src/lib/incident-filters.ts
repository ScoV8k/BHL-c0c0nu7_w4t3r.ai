import type { Incident, IncidentStatus, Priority } from "@/data/incidents"

export type SortOrder = "newest" | "priority"

export type IncidentFilters = {
  sort: SortOrder
  priorities: Priority[]
  statuses: IncidentStatus[]
}

export const ALL_PRIORITIES: Priority[] = ["P1", "P2", "P3", "P4"]
export const ALL_STATUSES: IncidentStatus[] = [
  "nowe",
  "ocenione",
  "przydzielone",
  "w_toku",
  "zakonczone",
  "anulowane",
]

export const DEFAULT_FILTERS: IncidentFilters = {
  sort: "newest",
  priorities: ALL_PRIORITIES,
  statuses: ALL_STATUSES.filter((s) => s !== "zakonczone" && s !== "anulowane"),
}

export function isDefaultFilters(f: IncidentFilters) {
  const same = <T,>(a: T[], b: T[]) => a.length === b.length && a.every((x) => b.includes(x))
  return (
    f.sort === DEFAULT_FILTERS.sort &&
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
    const byPriority = PRIORITY_RANK[a.priority.value] - PRIORITY_RANK[b.priority.value] // ważniejsze wyżej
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
  return incidents
    .filter(
      (i) =>
        i.id === selectedId ||
        (f.priorities.includes(i.priority.value) && f.statuses.includes(i.status)),
    )
    .sort(compare(f.sort))
}
