// Nakładanie decyzji operatora na wersję AI. Poprawione etykiety → reguły liczone od nowa
// (priorytet, scenariusz, luka), ale pól ustawionych ręcznie przez operatora reguły nie ruszają.
import type { Field, Incident, Labels, Unit } from "@/data/incidents"
import { evaluate } from "@/sim/rules"

export type IncidentPatch = Omit<Partial<Incident>, "labels"> & { labels?: Partial<Labels> }

export function mergePatch(prev: IncidentPatch | undefined, patch: IncidentPatch): IncidentPatch {
  // etykiety łączone po kluczu: poprawka jednej nie kasuje wcześniejszych
  return { ...prev, ...patch, ...(patch.labels && { labels: { ...prev?.labels, ...patch.labels } }) }
}

export function applyOverrides(i: Incident, o: IncidentPatch | undefined, units: Unit[]): Incident {
  if (!o) return i
  const { labels: fixed, ...rest } = o
  const merged: Incident = { ...i, ...rest }
  if (!fixed || Object.keys(fixed).length === 0) return merged
  const labels = { ...i.labels, ...fixed } as Labels
  const e = evaluate(labels, units)
  const at = Object.values(fixed).map((l) => l?.at ?? "").sort().pop() ?? ""
  const rules = <T,>(value: T): Field<T> => ({ value, source: "ai", at, author: "Reguły" })
  const keep = <T,>(f: Field<T>, v: T) => (f.source === "operator" || f.value === v ? f : rules(v))
  return {
    ...merged,
    labels,
    priority: keep(merged.priority, e.priority),
    scenario: keep(merged.scenario, e.scenario),
    kind: keep(merged.kind, labels.rodzaj_zdarzenia.value),
    reasons: e.reasons,
    gap: e.gap,
    skillsRequired: e.skillsRequired,
  }
}
