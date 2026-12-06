// Zadania symulacji w backendzie (rozmowa z nagrania, rozmowa z wolontariuszem): co sekundę stan zadania
// i odświeżenie danych. Odświeżamy sami, bo SMS-y quizu nie zostawiają wpisów w dzienniku, więc /ws o nich nie mówi.
import * as React from "react"

import { actions, type SimJob } from "@/api/actions"
import { ApiError } from "@/api/client"

const POLL_MS = 1000
export const ENGINE: Record<string, string> = {
  "ai:basal": "LLM + basal-omni",
  "ai:llm": "LLM (etykiety też z LLM, do sprawdzenia)",
  keywords: "PLAN B: słowa kluczowe, nie model",
}

export function describeJob(j: SimJob) {
  const what =
    j.kind === "call" ? `Nagranie ${j.audio ?? ""}` : j.kind === "analyze" ? `Analiza #${j.incident_id}` : "Rozmowa z wolontariuszem"
  if (j.state === "error") return `${what}: ${j.error}`
  const engine = j.engine ? ` · ${ENGINE[j.engine] ?? j.engine}` : ""
  return `${what}: ${j.step}${engine}`
}

export function useSimJobs({
  refresh,
  onIncident,
  onVolunteer,
  onError,
}: {
  refresh: () => Promise<unknown>
  onIncident: (id: number) => void // pierwszy fragment w bazie: pokaż zgłoszenie
  onVolunteer: (id: number) => void // profil powstał (START): pokaż rozmowę SMS
  onError: (msg: string) => void
}) {
  const [job, setJob] = React.useState<SimJob | null>(null)
  const timer = React.useRef<number | undefined>(undefined)
  const seen = React.useRef<{ incident: number | null; volunteer: number | null }>({ incident: null, volunteer: null })
  const cb = React.useRef({ refresh, onIncident, onVolunteer, onError })
  React.useEffect(() => {
    cb.current = { refresh, onIncident, onVolunteer, onError }
  })
  React.useEffect(() => () => window.clearTimeout(timer.current), [])

  const follow = React.useCallback((id: string) => {
    const tick = async () => {
      try {
        const j = await actions.simJob(id)
        setJob(j)
        await cb.current.refresh()
        // Zgłoszenie pokazujemy tylko przy rozmowie; wolontariusz może dostać zadanie, ale zostajemy przy jego SMS-ach.
        if (j.kind !== "volunteer" && j.incident_id != null && seen.current.incident !== j.incident_id) {
          seen.current.incident = j.incident_id
          cb.current.onIncident(j.incident_id)
        }
        if (j.volunteer_id != null && seen.current.volunteer !== j.volunteer_id) {
          seen.current.volunteer = j.volunteer_id
          cb.current.onVolunteer(j.volunteer_id)
        }
        if (j.state === "error") cb.current.onError(describeJob(j))
        if (j.state === "running") timer.current = window.setTimeout(tick, POLL_MS)
        else timer.current = window.setTimeout(() => setJob((cur) => (cur?.id === id ? null : cur)), 8000)
      } catch (e) {
        cb.current.onError(`Symulacja: ${e instanceof Error ? e.message : String(e)}`)
        setJob(null)
      }
    }
    window.clearTimeout(timer.current)
    seen.current = { incident: null, volunteer: null }
    void tick()
  }, [])

  const start = React.useCallback(
    async (run: () => Promise<SimJob>) => {
      try {
        const j = await run()
        setJob(j)
        follow(j.id)
      } catch (e) {
        // 503 = brak modelu w Ollamie: komunikat z backendu mówi, co uruchomić
        if (e instanceof ApiError && e.status === 503) return cb.current.onError(`Brak modelu: ${e.message}`)
        cb.current.onError(`Symulacja: ${e instanceof Error ? e.message : String(e)}`)
      }
    },
    [follow],
  )

  return {
    job,
    running: job?.state === "running",
    startCall: (audio?: string) => start(() => actions.simCall(audio)),
    startVolunteer: () => start(() => actions.simVolunteer(true)),
    startAnalyze: (id: number) => start(() => actions.analyze(id)),
  }
}
