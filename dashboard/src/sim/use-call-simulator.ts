// Symulator rozmowy 112: odtwarza skrypt sceny jak strumień zdarzeń z backendu
// (fragment → po chwili ocena). Po podłączeniu /ws te same zmiany przyjdą z serwera.
import * as React from "react"

import { SCENARIO_LABEL, type Field, type Incident, type Labels, type Priority, type Unit } from "@/data/incidents"
import type { LogFn } from "@/lib/audit"
import { evaluate } from "@/sim/rules"
import { stepFromTranscript } from "@/sim/keyword-labels"
import { SCENES, type Scene, type SceneStep } from "@/sim/scenes"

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

  // Nowe zgłoszenie w chwili rozpoczęcia rozmowy (status NOWE, bez adresu).
  const open = (firstLabels: Labels, manual: boolean) => {
    const id = nextId.current++
    const e = evaluate(firstLabels, unitsRef.current)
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
      manual,
      status: "nowe",
      priority: ai(e.priority),
      kind: ai(firstLabels.rodzaj_zdarzenia.value),
      scenario: ai(e.scenario),
      labels: firstLabels,
      reasons: [],
      gap: null,
      skillsRequired: [],
      volunteers: [],
      volunteersPaused: false,
      unitsApproved: false,
    }
    setCalls((prev) => [incident, ...prev])
    onStart(id)
    log(id, "ai", "Agent", "create_incident", `Nowa rozmowa 112${manual ? " (wpisywana ręcznie)" : ""}, zgłoszenie utworzone (status Nowe)`)
    return id
  }

  // 1. Fragment transkrypcji (POST /ingest/transcript).
  const addChunk = (id: number, chunk: string) =>
    update(id, (i) => ({
      ...i,
      transcript: [...i.transcript, chunk],
      transcriptAt: [...(i.transcriptAt ?? []), new Date().toTimeString().slice(0, 8)],
    }))

  // 2. Ocena po fragmencie: etykiety, potem reguły.
  const applyStep = (id: number, step: SceneStep, n: number) => {
    const e = evaluate(step.labels, unitsRef.current)
    if (step.location) log(id, "ai", "Agent", "geocode", step.location.address)
    log(id, "ai", "Agent", "classify_labels", `Etykiety po fragmencie ${n + 1} (basal-omni)`)
    log(id, "system", "Reguły", "evaluate", `${e.priority} · ${e.scenario}. ${SCENARIO_LABEL[e.scenario]}${e.gap?.windowMin != null && e.gap.etaMin > e.gap.windowMin ? ` · luka ${e.gap.etaMin - e.gap.windowMin} min` : ""}`)
    update(id, (i) => ({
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
    }))
  }

  // 3. Koniec rozmowy: OCENIONE; scenariusze z wolontariuszami startują automatycznie.
  const end = (id: number) => {
    update(id, (i) => ({ ...i, callActive: false, status: "ocenione" }))
    log(id, "system", "System", "call_end", "Rozmowa zakończona → Ocenione")
    later(600, () => onEnd(id))
  }

  // Rozmowa ze skryptu sceny (demo).
  const start = (sceneId: Scene["id"]) => {
    const scene = SCENES.find((s) => s.id === sceneId)!
    const id = open(scene.steps[0].labels, false)
    scene.steps.forEach((step, n) => {
      const t = 800 + n * CHUNK_EVERY_MS
      later(t, () => addChunk(id, step.chunk))
      later(t + EVAL_DELAY_MS, () => applyStep(id, step, n))
    })
    later(800 + scene.steps.length * CHUNK_EVERY_MS, () => end(id))
  }

  // Rozmowa wpisywana ręcznie: każda linijka = fragment z Whispera, etykiety ze słów kluczowych.
  const transcripts = React.useRef<Record<number, string[]>>({})
  const startManual = () => {
    const id = open(stepFromTranscript([]).labels, true)
    transcripts.current[id] = []
  }
  const say = (id: number, text: string) => {
    const t = [...(transcripts.current[id] ?? []), text.trim()]
    transcripts.current[id] = t
    addChunk(id, text.trim())
    later(EVAL_DELAY_MS, () => applyStep(id, stepFromTranscript(t), t.length - 1))
  }

  return { calls, start, startManual, say, hangUp: end, scenes: SCENES }
}
