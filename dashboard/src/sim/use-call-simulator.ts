// Symulator rozmowy 112: odtwarza skrypt sceny jak strumień zdarzeń z backendu
// (fragment → po chwili ocena). Po podłączeniu /ws te same zmiany przyjdą z serwera.
import * as React from "react"

import type { Assignment, Field, Incident, Priority, Scenario, Unit } from "@/data/incidents"
import { evaluate } from "@/sim/rules"
import { SCENES, type Scene } from "@/sim/scenes"

const CHUNK_EVERY_MS = 3000 // nowy fragment rozmowy
const EVAL_DELAY_MS = 1000 // czas "modeli" po fragmencie
const RANK: Record<Priority, number> = { P1: 0, P2: 1, P3: 2, P4: 3 }
const now = () => new Date().toTimeString().slice(0, 5)
const ai = <T,>(value: T): Field<T> => ({ value, source: "ai", at: now(), author: "AI" })

// Wolontariusz dobrany przez system (w prawdziwym systemie: ranking po odległości i umiejętnościach).
const VOLUNTEER_FOR: Partial<Record<Scenario, Assignment>> = {
  1: { volunteer: "Marta G.", skills: ["sprzątanie", "noszenie"], distanceKm: 0.8, status: "powiadomiony" },
  2: { volunteer: "Anna K.", skills: ["pierwsza pomoc"], distanceKm: 0.5, status: "powiadomiony" },
}

export function useCallSimulator({
  units,
  firstId,
  onStart,
}: {
  units: Unit[]
  firstId: number
  onStart: (id: number) => void
}) {
  const [calls, setCalls] = React.useState<Incident[]>([])
  const unitsRef = React.useRef(units)
  const nextId = React.useRef(firstId)
  const timers = React.useRef<number[]>([])

  React.useEffect(() => {
    unitsRef.current = units
  }, [units])
  React.useEffect(() => () => timers.current.forEach(clearTimeout), [])

  const update = (id: number, fn: (i: Incident) => Incident) =>
    setCalls((prev) => prev.map((i) => (i.id === id ? fn(i) : i)))
  const later = (ms: number, fn: () => void) => timers.current.push(window.setTimeout(fn, ms))

  const start = (sceneId: Scene["id"]) => {
    const scene = SCENES.find((s) => s.id === sceneId)!
    const id = nextId.current++
    const first = scene.steps[0]
    const firstEval = evaluate(first.labels, unitsRef.current)

    // Zgłoszenie powstaje od razu, gdy rozmowa się zaczyna (status NOWE, bez adresu).
    const incident: Incident = {
      id,
      time: now(),
      lat: 52.2297,
      lon: 21.0122,
      located: false,
      address: "Ustalanie adresu…",
      short: "Trwa rozmowa…",
      summary: "Czekam na pierwszy fragment rozmowy.",
      transcript: [],
      transcriptAt: [],
      callActive: true,
      status: "nowe",
      priority: ai(firstEval.priority),
      kind: ai(first.labels.rodzaj_zdarzenia.value),
      scenario: ai(firstEval.scenario),
      labels: first.labels,
      reasons: [],
      gap: null,
      skillsRequired: [],
      volunteers: [],
      volunteersPaused: false,
      unitsApproved: false,
    }
    setCalls((prev) => [incident, ...prev])
    onStart(id)

    scene.steps.forEach((step, n) => {
      const t = 800 + n * CHUNK_EVERY_MS
      // 1. Fragment transkrypcji (POST /ingest/transcript).
      later(t, () =>
        update(id, (i) => ({
          ...i,
          transcript: [...i.transcript, step.chunk],
          transcriptAt: [...(i.transcriptAt ?? []), new Date().toTimeString().slice(0, 8)],
        })),
      )
      // 2. Ocena po fragmencie: etykiety przeliczane przy każdym fragmencie, potem reguły.
      later(t + EVAL_DELAY_MS, () =>
        update(id, (i) => {
          const e = evaluate(step.labels, unitsRef.current)
          return {
            ...i,
            summary: step.summary,
            short: step.short ?? i.short,
            labels: step.labels,
            ...(step.location && { ...step.location, located: true }),
            // Priorytet AI może tylko rosnąć; obniżyć go może operator (jego pole i tak wygrywa w App).
            priority: RANK[e.priority] < RANK[i.priority.value] ? ai(e.priority) : i.priority,
            kind: i.kind.value === step.labels.rodzaj_zdarzenia.value ? i.kind : ai(step.labels.rodzaj_zdarzenia.value),
            scenario: i.scenario.value === e.scenario ? i.scenario : ai(e.scenario),
            reasons: e.reasons,
            gap: e.gap,
            skillsRequired: e.skillsRequired,
          }
        }),
      )
    })

    // 3. Koniec rozmowy: zgłoszenie OCENIONE; scenariusze z wolontariuszami startują automatycznie.
    const end = 800 + scene.steps.length * CHUNK_EVERY_MS
    later(end, () =>
      update(id, (i) => {
        const v = VOLUNTEER_FOR[i.scenario.value]
        return { ...i, callActive: false, status: "ocenione", volunteers: v ? [v] : [] }
      }),
    )
    later(end + 4000, () =>
      update(id, (i) => ({
        ...i,
        volunteers: i.volunteers.map((a) => (a.status === "powiadomiony" ? { ...a, status: "zgoda" } : a)),
      })),
    )
  }

  return { calls, start, scenes: SCENES }
}
