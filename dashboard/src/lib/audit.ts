// Dziennik audytowy (Word: każde wywołanie narzędzia trafia do audit_log).
// Docelowo: GET /audit?incident_id=… z backendu; tu zbierany w przeglądarce.
import {
  KIND_LABEL,
  LABEL_AXIS,
  SCENARIO_LABEL,
  type EventKind,
  type Labels,
} from "@/data/incidents"
import type { IncidentPatch } from "@/lib/overrides"

export type AuditActor = "ai" | "operator" | "wolontariusz" | "system"
export type AuditEntry = { at: string; actor: AuditActor; who: string; tool: string; text: string; briefing?: Briefing }
// Odprawa agenta po ocenie zgłoszenia (backend/app/agent_hook.py): odpowiedź, błąd (np. brak modelu) albo "w toku".
export type Briefing = { pending?: boolean; reply?: string; error?: string; proposed?: string[]; tools?: string[] }
export type LogFn = (incidentId: number, actor: AuditActor, who: string, tool: string, text: string) => void

export const AUDIT_ACTOR_LABEL: Record<AuditActor, string> = {
  ai: "Agent",
  operator: "Operator",
  wolontariusz: "Wolontariusz",
  system: "System",
}

export function labelText(key: keyof Labels, value: unknown) {
  if (key === "event_type") return KIND_LABEL[value as EventKind]
  if (typeof value === "boolean") return value ? "tak" : "nie"
  if (key === "hands_demand") return value === "high" ? "dużo" : "mało"
  if (key === "injured_people") return value === "0" ? "brak" : String(value).replace("-", "–")
  return String(value)
}

// Zmiana z panelu operatora → wpisy dziennika (narzędzie + opis).
export function describePatch(p: IncidentPatch): [string, string][] {
  const out: [string, string][] = []
  if (p.priority) out.push(["update_incident", `Priorytet → ${p.priority.value}`])
  if (p.kind) out.push(["update_incident", `Rodzaj → ${KIND_LABEL[p.kind.value]}`])
  if (p.scenario) out.push(["update_incident", `Scenariusz → ${p.scenario.value}. ${SCENARIO_LABEL[p.scenario.value]}`])
  for (const [k, l] of Object.entries(p.labels ?? {})) {
    const key = k as keyof Labels
    out.push(["correct_label", `${LABEL_AXIS[key]} → ${labelText(key, l!.value)} (reguły przeliczone)`])
  }
  if (p.status === "anulowane") out.push(["cancel_incident", `Anulowano. Powód: ${p.cancelReason ?? "—"}`])
  if (p.status === "zakonczone") out.push(["close_incident", "Zamknięto zgłoszenie, jednostki zwolnione"])
  if (p.volunteersPaused !== undefined)
    out.push(["pause_volunteers", p.volunteersPaused ? "Wstrzymano wolontariuszy" : "Wznowiono wolontariuszy"])
  if ("problem" in p && p.problem === undefined) out.push(["ack_problem", "Operator przejął zgłoszenie po PROBLEM"])
  return out
}
