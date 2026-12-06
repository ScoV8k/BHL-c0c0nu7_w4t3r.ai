// Symulator rozmowy 112: odtwarza skrypt sceny jak strumień zdarzeń z backendu
// (fragment → po chwili ocena). Po podłączeniu /ws te same zmiany przyjdą z serwera.
import * as React from "react"

import { SCENARIO_LABEL, type Field, type Incident, type Priority, type Unit } from "@/data/incidents"
import type { LogFn } from "@/lib/audit"
import { evaluate } from "@/sim/rules"
import { SCENES, type Scene } from "@/sim/scenes"

const CHUNK_EVERY_MS = 3000 // nowy fragment rozmowy
const EVAL_DELAY_MS = 1000 // czas "modeli" po fragmencie
const RANK: Record<Priority, number> = { P1: 0, P2: 1, P3: 2, P4: 3 }
const now = () => new Date().toTimeString().slice(0, 5)
const ai = <T,>(value: T): Field<T> => ({ value, source: "ai", at: now(), author: "AI" })


export function useCallSimulator({
  units,
  firstId,
  onStart,
  onEnd,
  log,
}: {
  units: Unit[]
  firstId: number
  onStart: (id: number) => void
  onEnd: (id: number) => void // koniec rozmowy: tu startuje dobór wolontariusza (notify_volunteers)
  log: LogFn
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
    log(id, "ai", "Agent", "create_incident", "Nowa rozmowa 112, zgłoszenie utworzone (status Nowe)")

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
      later(t + EVAL_DELAY_MS, () => {
        const e = evaluate(step.labels, unitsRef.current)
        if (step.location) log(id, "ai", "Agent", "geocode", step.location.address)
        log(id, "ai", "Agent", "classify_labels", `Etykiety po fragmencie ${n + 1} (basal-omni)`)
        log(id, "system", "Reguły", "evaluate", `${e.priority} · ${e.scenario}. ${SCENARIO_LABEL[e.scenario]}${e.gap?.windowMin != null && e.gap.etaMin > e.gap.windowMin ? ` · luka ${e.gap.etaMin - e.gap.windowMin} min` : ""}`)
        update(id, (i) => {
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
        })
      })
    })

    // 3. Koniec rozmowy: zgłoszenie OCENIONE; scenariusze z wolontariuszami startują automatycznie.
    const end = 800 + scene.steps.length * CHUNK_EVERY_MS
    later(end, () => {
      update(id, (i) => ({ ...i, callActive: false, status: "ocenione" }))
      log(id, "system", "System", "call_end", "Rozmowa zakończona → Ocenione")
    })
    later(end + 600, () => onEnd(id))
  }

  return { calls, start, scenes: SCENES }
}
