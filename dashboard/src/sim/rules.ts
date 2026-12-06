// ZASTĘPSTWO silnika reguł (moduł C) na potrzeby symulacji w dashboardzie.
// Wartości przepisane z dokumentacji (plik reguł YAML i tabela scenariuszy).
// Gdy backend działa, wynik przychodzi z POST /incidents/{id}/evaluate przez /ws.
import type { EventKind, HelpGap, Labels, Priority, Scenario, Unit } from "@/data/incidents"
import { CONFIDENCE_REVIEW_THRESHOLD } from "@/data/incidents"

const POINTS = { zagrozenie_zycia: 5, czas_krytyczny: 2, poszkodowani_2_5: 1, poszkodowani_6_plus: 2, rodzaj_medyczne: 1 }
const THRESHOLDS: [Priority, number][] = [["P1", 6], ["P2", 4], ["P3", 2], ["P4", 0]]
export const SKILLS_BY_KIND: Partial<Record<EventKind, string[]>> = {
  medyczne: ["pierwsza pomoc"],
  zaginiecie: ["poszukiwania"],
  skutki_zywiolu: ["sprzątanie", "noszenie"],
  pomoc_codzienna: ["opieka", "transport"],
}
// Okno krytyczne (wartości robocze): zasłabnięcie 10 min, pozostałe bez okna.
const criticalWindow = (l: Labels) =>
  l.rodzaj_zdarzenia.value === "medyczne" && l.czas_krytyczny.value ? 10 : null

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
  if (yes(l.zagrozenie_zycia)) { pts += POINTS.zagrozenie_zycia; reasons.push("zagrożenie życia") }
  if (yes(l.czas_krytyczny)) { pts += POINTS.czas_krytyczny; reasons.push("czas krytyczny") }
  if (l.poszkodowani.value === "2–5") pts += POINTS.poszkodowani_2_5
  if (l.poszkodowani.value === "6+") pts += POINTS.poszkodowani_6_plus
  if (l.rodzaj_zdarzenia.value === "medyczne") pts += POINTS.rodzaj_medyczne
  let priority = THRESHOLDS.find(([, min]) => pts >= min)![0]
  if (yes(l.zagrozenie_zycia)) priority = "P1" // reguła twarda

  const window = criticalWindow(l)
  const eta = servicesEta(units)
  const gap: HelpGap | null = window != null || l.rodzaj_zdarzenia.value === "medyczne"
    ? { unit: "Karetka", etaMin: eta, windowMin: window }
    : null
  if (window != null) reasons.push(`ETA służb ${eta} min ${eta > window ? ">" : "≤"} okno ${window} min`)

  const safe = l.bezpieczne_dla_wolontariusza.value
  const kind = l.rodzaj_zdarzenia.value
  let scenario: Scenario
  if (!safe) scenario = 4
  else if (!yes(l.zagrozenie_zycia) && (kind === "pomoc_codzienna" || kind === "skutki_zywiolu") && l.potrzebne_rece.value === "mało") scenario = 1
  else if (l.potrzebne_rece.value === "dużo") scenario = 3
  else if (yes(l.czas_krytyczny) && window != null && eta > window) scenario = 2
  else scenario = 4
  if (scenario === 1) reasons.push("bezpieczne dla wolontariusza")

  return { priority, scenario, gap, reasons, skillsRequired: SKILLS_BY_KIND[kind] ?? [] }
}
