// Symulator rozmowy 112 w trybie bazy: fragmenty idą do POST /ingest/transcript, a "wynik potoku AI"
// (streszczenie, adres i etykiety ze skryptu sceny albo ze słów kluczowych) do POST /evaluate.
// Resztę robi backend: geokoder, ETA, silnik reguł i powiadomienie wolontariuszy.
// Gdy potok AI zespołu (Whisper, LLM, basal-omni) działa, ten symulator nie jest potrzebny.
import * as React from "react"

import { actions } from "@/api/actions"
import { stepFromTranscript } from "@/sim/keyword-labels"
import { SCENES, type Scene, type SceneStep } from "@/sim/scenes"

const CHUNK_EVERY_MS = 3000

// Oś critical_condition (backend/config/labels.yaml) wyznacza okno krytyczne, od którego backend liczy lukę w pomocy
// (scenariusz 2). Basal-omni da ją sam; symulator wyprowadza ją z tekstu rozmowy i etykiet.
function criticalCondition(step: SceneStep, text: string) {
  const t = text.toLowerCase()
  const value = !step.labels.critical_time.value
    ? "none"
    : /nie oddycha|zatrzyman|reanim/.test(t)
      ? "cardiac_arrest"
      : /topi|tonie|tonął/.test(t)
        ? "drowning"
        : step.labels.event_type.value === "medical"
          ? "heart_attack_or_collapse"
          : "none"
  return { value, confidence: step.labels.critical_time.confidence }
}

export function useApiCalls({
  onStart,
  onError,
}: {
  onStart: (id: number) => void
  onError: (msg: string) => void
}) {
  // Rozmowy w toku (baza nie ma pojęcia "trwającej rozmowy"): id -> czy wpisywana ręcznie.
  const [active, setActive] = React.useState<Record<number, boolean>>({})
  const transcripts = React.useRef<Record<number, string[]>>({})
  const queue = React.useRef<Record<number, Promise<unknown>>>({})
  const timers = React.useRef<number[]>([])
  React.useEffect(() => () => timers.current.forEach(clearTimeout), [])

  const fail = (e: unknown) => onError(e instanceof Error ? e.message : String(e))

  // Kroki jednego zgłoszenia wykonują się po kolei (każdy zapis podbija wersję).
  const enqueue = (id: number, fn: () => Promise<unknown>) => {
    queue.current[id] = (queue.current[id] ?? Promise.resolve()).then(fn).catch(fail)
  }

  // chunkSent: pierwszy fragment poszedł już przy zakładaniu zgłoszenia.
  const applyStep = async (id: number, step: SceneStep, chunkSent = false) => {
    if (!chunkSent) await actions.ingest(step.chunk, id)
    const { version } = await actions.evaluate(id, {
      summary: step.summary,
      fields: step.location ? { address: step.location.address } : {},
      labels: { ...step.labels, critical_condition: criticalCondition(step, `${step.summary} ${step.chunk}`) },
    })
    // Krótki opis do tabeli: zwykłe pole (PATCH ze źródłem ai).
    if (step.short) await actions.patchAt(id, version, "short", step.short)
  }

  const end = (id: number) => {
    setActive((a) => {
      const n = { ...a }
      delete n[id]
      return n
    })
    // Wolontariuszy backend powiadamia sam po ocenie (scenariusze 1-3); kolejnego operator wzywa z panelu.
  }

  const start = async (sceneId: Scene["id"]) => {
    const scene = SCENES.find((s) => s.id === sceneId)!
    try {
      // Zgłoszenie powstaje z pierwszym fragmentem rozmowy (POST /ingest/transcript bez incident_id).
      const { incident_id: id } = await actions.ingest(scene.steps[0].chunk)
      setActive((a) => ({ ...a, [id]: false }))
      onStart(id)
      scene.steps.forEach((step, n) =>
        timers.current.push(window.setTimeout(() => enqueue(id, () => applyStep(id, step, n === 0)), 800 + n * CHUNK_EVERY_MS)),
      )
      timers.current.push(window.setTimeout(() => end(id), 800 + scene.steps.length * CHUNK_EVERY_MS))
    } catch (e) {
      fail(e)
    }
  }

  // Rozmowa wpisywana ręcznie: zgłoszenie powstaje przy pierwszym fragmencie (panel "Nowa rozmowa").
  const startManual = async (firstText: string) => {
    try {
      const t = [firstText.trim()]
      const { incident_id: id } = await actions.ingest(t[0])
      transcripts.current[id] = t
      setActive((a) => ({ ...a, [id]: true }))
      onStart(id)
      enqueue(id, () => applyStep(id, stepFromTranscript(t), true))
    } catch (e) {
      fail(e)
    }
  }
  const say = (id: number, text: string) => {
    const t = [...(transcripts.current[id] ?? []), text.trim()]
    transcripts.current[id] = t
    enqueue(id, () => applyStep(id, stepFromTranscript(t)))
  }

  return { active, start, startManual, say, hangUp: end, scenes: SCENES }
}
