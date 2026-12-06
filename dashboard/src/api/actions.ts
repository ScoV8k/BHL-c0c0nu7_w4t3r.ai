// Zapis przez API (jedna ścieżka zapisu dla dashboardu i agenta). Zgoda człowieka: approved_by = operator.
import type { Incident, Labels } from "@/data/incidents"
import { api } from "@/api/client"

const OPERATOR = "operator"

export const actions = {
  // PATCH z wersją: nieaktualna wersja = 409 (ktoś zmienił zgłoszenie w międzyczasie).
  patchField: (i: Incident, field: string, value: unknown, source: "operator" | "ai" = "operator") =>
    api.patch<{ version: number }>(`/incidents/${i.id}`, {
      pole: field,
      wartosc: value,
      zrodlo: source,
      wersja: i.version,
      author: source === "operator" ? OPERATOR : "symulator",
    }),
  // Kilka pól pod rząd: każdy zapis podbija wersję, więc następny dostaje wersję z poprzedniej odpowiedzi.
  patchOperator: (id: number, version: number, field: string, value: unknown) =>
    api.patch<{ version: number }>(`/incidents/${id}`, { pole: field, wartosc: value, zrodlo: "operator", wersja: version, author: OPERATOR }),
  patchAt: (id: number, version: number, field: string, value: unknown) =>
    api.patch<{ version: number }>(`/incidents/${id}`, { pole: field, wartosc: value, zrodlo: "ai", wersja: version, author: "symulator" }),
  cancel: (id: number, reason: string) => api.post(`/incidents/${id}/cancel`, { reason, actor: OPERATOR }),
  close: (id: number) => api.post(`/incidents/${id}/close`, { actor: OPERATOR, approved_by: OPERATOR }),
  pause: (id: number, paused: boolean) => api.post(`/incidents/${id}/volunteers/pause`, { paused, author: OPERATOR }),
  dispatch: (id: number, unitIds: number[]) =>
    api.post(`/incidents/${id}/dispatch`, { unit_ids: unitIds, approved_by: OPERATOR, actor: OPERATOR }),
  notify: (id: number, actor = OPERATOR) => api.post<{ notified: number[] }>(`/incidents/${id}/volunteers/notify`, { actor }),
  sms: (phone: string, text: string, channel: "wolontariusz" | "obywatel" = "wolontariusz") =>
    api.post<Record<string, unknown>>("/sms/inbound", { od: phone, tekst: text, kanal: channel }),
  ingest: (text: string, incidentId?: number) =>
    api.post<{ incident_id: number; seq: number }>("/ingest/transcript", { text, incident_id: incidentId ?? null, source: "call" }),
  evaluate: (
    id: number,
    body: {
      summary: string
      fields?: Record<string, unknown>
      labels?: Partial<Labels> & Record<string, { value: unknown; confidence: number }>
    },
    // Bez `result`: backend geokoduje adres, liczy ETA i reguły, a w scenariuszach 1-3 sam powiadamia wolontariuszy.
  ) => api.post<{ version: number }>(`/incidents/${id}/evaluate`, { ...body, actor: "symulator" }),
  // Przeliczenie reguł na zapisanych etykietach (po poprawce operatora albo zmianie obciążenia floty).
  reevaluate: (id: number) => api.post(`/incidents/${id}/reevaluate?actor=${OPERATOR}`, {}),
  // "Zwiększ obciążenie" (scena C): backend zajmuje wolne karetki na czas symulacji; reset zwalnia tylko te.
  load: (action: "increase" | "reset") => api.post("/simulation/load", { action, type: "karetka", actor: OPERATOR }),
  // Demo workflow: nagranie z data/audio -> Whisper -> potok AI -> reguły (backend, w tle). Brak nazwy = losowe.
  audioFiles: () => api.get<{ files: string[] }>("/simulation/audio"),
  simCall: (audio?: string) => api.post<SimJob>("/simulation/call", { audio: audio ?? null }),
  // Zmockowana rozmowa SMS z nowym wolontariuszem: rejestracja, quiz, zadanie (TAK, KONIEC).
  simVolunteer: (task = true) => api.post<SimJob>("/simulation/volunteer", { task }),
  simJob: (id: string) => api.get<SimJob>(`/simulation/jobs/${id}`),
  // Potok AI na całej rozmowie (LLM + basal / etykiety z LLM), potem reguły. Brak modelu w Ollamie = 503 z komunikatem.
  analyze: (id: number) => api.post<SimJob>(`/incidents/${id}/analyze`),
}

export type SimJob = {
  id: string
  kind: "call" | "volunteer" | "analyze"
  state: "running" | "done" | "error"
  step: string
  incident_id: number | null
  volunteer_id: number | null
  error: string | null
  engine: string | null // ai:basal | ai:llm | keywords (plan B, tylko BHL_SIM_AI=fallback)
  audio?: string
}
