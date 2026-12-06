import type { EventKind, Incident, IncidentStatus, Priority, Scenario } from "@/data/incidents"

// Filtry zawężają, KTÓRE zgłoszenia widać (tabela i mapa). Kolejność ustala tabela (klik w nagłówek kolumny).
export type IncidentFilters = {
  query: string
  priorities: Priority[]
  statuses: IncidentStatus[]
  kinds: EventKind[]
  scenarios: Scenario[]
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
export const ALL_KINDS: EventKind[] = [
  "medical",
  "accident",
  "fire",
  "missing_person",
  "aftermath_of_natural_disaster",
  "daily_help",
  "other",
]
export const ALL_SCENARIOS: Scenario[] = [1, 2, 3, 4]

export const DEFAULT_FILTERS: IncidentFilters = {
  query: "",
  priorities: ALL_PRIORITIES,
  statuses: ALL_STATUSES.filter((s) => s !== "zakonczone" && s !== "anulowane"),
  kinds: ALL_KINDS,
  scenarios: ALL_SCENARIOS,
}

const sameSet = <T,>(a: T[], b: T[]) => a.length === b.length && a.every((x) => b.includes(x))

export function isDefaultFilters(f: IncidentFilters) {
  return (
    f.query.trim() === "" &&
    sameSet(f.priorities, DEFAULT_FILTERS.priorities) &&
    sameSet(f.statuses, DEFAULT_FILTERS.statuses) &&
    sameSet(f.kinds, DEFAULT_FILTERS.kinds) &&
    sameSet(f.scenarios, DEFAULT_FILTERS.scenarios)
  )
}

// Wyszukiwanie bez polskich znaków: "walowa" znajdzie "Wałowa".
const normalize = (s: string) =>
  s.toLocaleLowerCase("pl").replace(/ł/g, "l").normalize("NFD").replace(/\p{Diacritic}/gu, "")

/**
 * Jedno miejsce, które decyduje, co widać: tabela i mapa używają tego samego wyniku.
 * Wybrane zgłoszenie zostaje widoczne, nawet jeśli filtr by je ukrył (żeby nie "zniknęło" po edycji).
 */
export function applyFilters(
  incidents: Incident[],
  f: IncidentFilters,
  selectedId: number | null,
): Incident[] {
  const q = normalize(f.query.trim())
  const matchesQuery = (i: Incident) =>
    q === "" || normalize(`#${i.id} ${i.address} ${i.short} ${i.summary}`).includes(q)

  return incidents.filter(
    (i) =>
      i.id === selectedId ||
      (matchesQuery(i) &&
        f.priorities.includes(i.priority.value) &&
        f.statuses.includes(i.status) &&
        f.kinds.includes(i.kind.value) &&
        f.scenarios.includes(i.scenario.value)),
  )
}
