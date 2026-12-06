// Symulator rozmowy 112 w trybie bazy: fragmenty idą do POST /ingest/transcript, a wynik "potoku AI"
// (etykiety ze skryptu sceny albo ze słów kluczowych + zastępczy silnik reguł) do POST /evaluate.
// Gdy potok AI zespołu (Whisper, LLM, basal-omni) działa, ten symulator nie jest potrzebny.
import * as React from "react"

import type { Unit } from "@/data/incidents"
import { actions, toResult } from "@/api/actions"
import { stepFromTranscript } from "@/sim/keyword-labels"
import { evaluate } from "@/sim/rules"
import { SCENES, type Scene, type SceneStep } from "@/sim/scenes"

const CHUNK_EVERY_MS = 3000

export function useApiCalls({
  units,
  onStart,
  onError,
}: {
  units: Unit[]
  onStart: (id: number) => void
  onError: (msg: string) => void
}) {
  // Rozmowy w toku (baza nie ma pojęcia "trwającej rozmowy"): id -> czy wpisywana ręcznie.
  const [active, setActive] = React.useState<Record<number, boolean>>({})
  const unitsRef = React.useRef(units)
  React.useEffect(() => {
    unitsRef.current = units
  }, [units])
  const transcripts = React.useRef<Record<number, string[]>>({})
  const scenarios = React.useRef<Record<number, number>>({})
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
    const e = evaluate(step.labels, unitsRef.current)
    let { version } = await actions.evaluate(id, {
      summary: step.summary,
      fields: step.location ? { address: step.location.address } : {},
      labels: step.labels,
      result: toResult(e),
    })
    scenarios.current[id] = e.scenario
    // Geokodowanie i krótki opis: zwykłe pola (PATCH ze źródłem ai).
    if (step.location) {
      version = (await actions.patchAt(id, version, "lat", step.location.lat)).version
      version = (await actions.patchAt(id, version, "lon", step.location.lon)).version
    }
    if (step.short) await actions.patchAt(id, version, "short", step.short)
  }

  const end = (id: number) => {
    setActive((a) => {
      const n = { ...a }
      delete n[id]
      return n
    })
    // Koniec rozmowy: dobór wolontariuszy po stronie backendu (filtr twardy + ranking). Scenariusz 4 odrzuci.
    enqueue(id, async () => {
      if (scenarios.current[id] === 4) return // tylko służby: bez wolontariuszy
      await actions.notify(id, "agent")
    })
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
