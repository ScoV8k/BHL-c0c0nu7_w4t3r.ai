// ZASTĘPSTWO silnika reguł (moduł C) na potrzeby symulacji w dashboardzie.
// Wartości przepisane z dokumentacji (plik reguł YAML i tabela scenariuszy).
// Gdy backend działa, wynik przychodzi z POST /incidents/{id}/evaluate przez /ws.
import type { EventKind, HelpGap, Labels, Priority, Scenario, Unit } from "@/data/incidents"
import { CONFIDENCE_REVIEW_THRESHOLD } from "@/data/incidents"

const POINTS = { life_danger: 5, critical_time: 2, poszkodowani_2_5: 1, poszkodowani_6_plus: 2, rodzaj_medyczne: 1 }
const THRESHOLDS: [Priority, number][] = [["P1", 6], ["P2", 4], ["P3", 2], ["P4", 0]]
export const SKILLS_BY_KIND: Partial<Record<EventKind, string[]>> = {
  medical: ["first_aid"],
  missing_person: ["search"],
  aftermath_of_natural_disaster: ["cleanup", "carrying"],
  daily_help: ["care", "transport"],
}
// Okno krytyczne (wartości robocze): zasłabnięcie 10 min, pozostałe bez okna.
const criticalWindow = (l: Labels) =>
  l.event_type.value === "medical" && l.critical_time.value ? 10 : null

// Czas dojazdu jest SYMULACJĄ (tak trzeba to powiedzieć na prezentacji):
// wolna karetka dojedzie w 6 min; gdy wszystkie zajęte: 20 min do zwolnienia + 8 min dojazdu.
const servicesEta = (units: Unit[]) =>
  units.some((u) => u.type === "karetka" && u.status === "wolna") ? 6 : 28

// Pewność < 0,6: etykieta "tak/nie" liczona zachowawczo (jakby było "tak").
const yes = (l: { value: boolean; confidence: number }) =>
  l.value || l.confidence < CONFIDENCE_REVIEW_THRESHOLD

export type Evaluation = {
  priority: Priority
  scenario: Scenario
  gap: HelpGap | null
  reasons: string[]
  skillsRequired: string[]
}

export function evaluate(l: Labels, units: Unit[]): Evaluation {
  const reasons: string[] = []
  let pts = 0
  if (yes(l.life_danger)) { pts += POINTS.life_danger; reasons.push("zagrożenie życia") }
  if (yes(l.critical_time)) { pts += POINTS.critical_time; reasons.push("czas krytyczny") }
  if (l.injured_people.value === "2-5") pts += POINTS.poszkodowani_2_5
  if (l.injured_people.value === "6+") pts += POINTS.poszkodowani_6_plus
  if (l.event_type.value === "medical") pts += POINTS.rodzaj_medyczne
  let priority = THRESHOLDS.find(([, min]) => pts >= min)![0]
  if (yes(l.life_danger)) priority = "P1" // reguła twarda

  const window = criticalWindow(l)
  const eta = servicesEta(units)
  const gap: HelpGap | null = window != null || l.event_type.value === "medical"
    ? { unit: "Karetka", etaMin: eta, windowMin: window }
    : null
  if (window != null) reasons.push(`ETA służb ${eta} min ${eta > window ? ">" : "≤"} okno ${window} min`)

  const safe = l.safe_for_volunteers.value
  const kind = l.event_type.value
  let scenario: Scenario
  if (!safe) scenario = 4
  else if (!yes(l.life_danger) && (kind === "daily_help" || kind === "aftermath_of_natural_disaster") && l.hands_demand.value === "low") scenario = 1
  else if (l.hands_demand.value === "high") scenario = 3
  else if (yes(l.critical_time) && window != null && eta > window) scenario = 2
  else scenario = 4
  if (scenario === 1) reasons.push("bezpieczne dla wolontariusza")

  return { priority, scenario, gap, reasons, skillsRequired: SKILLS_BY_KIND[kind] ?? [] }
}
