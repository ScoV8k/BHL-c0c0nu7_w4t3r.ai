// Zapis przez API (jedna ścieżka zapisu dla dashboardu i agenta). Zgoda człowieka: approved_by = operator.
import type { Incident, Labels } from "@/data/incidents"
import { api } from "@/api/client"
import type { Evaluation } from "@/sim/rules"

const OPERATOR = "operator"

export type EvalResult = {
  priority: string
  scenario: number
  gap: unknown
  reasons: string[]
  skills_required: string[]
  volunteers_needed: number
  units_needed: number
}

// Wynik zastępczego silnika reguł (dashboard/src/sim/rules.ts) w kształcie, jaki przyjmuje POST /evaluate.
// Ilu wolontariuszy i jednostek: wartości robocze wg scenariusza (1 i 2: jeden, 3: trzech, 4: tylko służby).
export function toResult(e: Evaluation): EvalResult {
  return {
    priority: e.priority,
    scenario: e.scenario,
    gap: e.gap ? { unit: e.gap.unit.toLowerCase(), eta_min: e.gap.etaMin, window_min: e.gap.windowMin } : null,
    reasons: e.reasons,
    skills_required: e.skillsRequired,
    volunteers_needed: { 1: 1, 2: 1, 3: 3, 4: 0 }[e.scenario],
    units_needed: e.scenario === 2 || e.scenario === 4 ? 1 : 0,
  }
}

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
      labels?: Partial<Labels>
      result: EvalResult
    },
  ) => api.post<{ version: number }>(`/incidents/${id}/evaluate`, { ...body, actor: "symulator" }),
}
