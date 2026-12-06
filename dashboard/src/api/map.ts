// Przeliczenie danych z bazy (kształt z backend/app/repo.py) na typy dashboardu.
import {
  KIND_LABEL,
  LABEL_AXIS,
  type Assignment,
  type EventKind,
  type Field,
  type Incident,
  type Labels,
  type Unit,
} from "@/data/incidents"
import type { Sms, TrustLevel, Volunteer } from "@/data/volunteers"
import type { AuditActor, AuditEntry, Briefing } from "@/lib/audit"

/* eslint-disable @typescript-eslint/no-explicit-any */
type Row = Record<string, any>

// SQLite CURRENT_TIMESTAMP jest w UTC ("2026-12-06 02:49:55").
export const utc = (s: string | null | undefined) => (s ? new Date(s.replace(" ", "T") + "Z") : null)
const hhmm = (s: string | null | undefined) => utc(s)?.toTimeString().slice(0, 5) ?? ""
const hhmmss = (s: string | null | undefined) => utc(s)?.toTimeString().slice(0, 8) ?? ""

function field<T>(f: Row | undefined, fallback: T): Field<T> {
  if (!f) return { value: fallback, source: "ai", at: "", author: "AI" }
  return { value: f.value as T, source: f.source === "operator" ? "operator" : "ai", at: hhmm(f.at), author: f.author ?? "" }
}

// Osie, których jeszcze nie ma (np. zgłoszenie dopiero założone): wartość domyślna z pewnością 0.
const DEFAULT_LABELS: Labels = {
  event_type: { value: "other", confidence: 0 },
  life_danger: { value: false, confidence: 0 },
  critical_time: { value: false, confidence: 0 },
  injured_people: { value: "1", confidence: 0 },
  safe_for_volunteers: { value: true, confidence: 0 },
  hands_demand: { value: "low", confidence: 0 },
}

function labels(raw: Row | undefined): Labels {
  const out = { ...DEFAULT_LABELS } as Record<string, unknown>
  for (const k of Object.keys(DEFAULT_LABELS)) {
    const l = raw?.[k]
    if (l) out[k] = { value: l.value, confidence: l.confidence ?? 0, ...(l.source === "operator" && { operator: true }) }
  }
  return out as Labels
}

// Uzasadnienie z silnika reguł (backend/app/rules.py): identyfikatory reguł z rules.yaml tłumaczymy na krótkie
// polskie powody dla operatora. Pomijamy to, co panel pokazuje gdzie indziej: punkty, scenariusz (znaczek),
// ETA i okno (ramka luki) oraz etykiety do sprawdzenia (oznaczone przy etykiecie).
const RULE: Record<string, string> = {
  life_danger: "zagrożenie życia",
  critical_time: "czas krytyczny",
  injured_people_2_5: "2–5 poszkodowanych",
  injured_people_6_plus: "6+ poszkodowanych",
  event_medical: "zdarzenie medyczne",
  rodzaj_skutki_zywiolu: "skutki żywiołu",
  trapped: "osoby odcięte",
  escalating: "zagrożenie narasta",
  vulnerable_child: "dziecko",
  vulnerable_senior: "senior lub osoba chora",
  extra_hazard: "dodatkowe zagrożenie",
  zycie: "zagrożenie życia",
  zatrzymanie: "zatrzymanie krążenia",
  drowning: "tonięcie",
  odciety_narasta: "odcięci, zagrożenie narasta",
  dziecko_uwiezione: "dziecko uwięzione",
  dziecko_odciete_narasta: "dziecko odcięte, zagrożenie narasta",
  address_uncertain: "adres niepewny",
  fire: "pożar",
  niebezpieczne: "niebezpiecznie dla wolontariusza",
  sprzet_tylko_sluzby: "sprzęt tylko dla służb",
}
const SKIP = [/^scenariusz \d \(/, /^ETA służb /, /^etykieta do sprawdzenia:/]
export function reason(r: string): string | null {
  if (SKIP.some((re) => re.test(r))) return null
  const pts = r.match(/^(\w+) \(\+\d+\)$/)
  if (pts) return RULE[pts[1]] ?? pts[1]
  const hard = r.match(/^reguła twarda (\w+): min (P\d)$/)
  if (hard) return `min. ${hard[2]}: ${RULE[hard[1]] ?? hard[1]}`
  const blocked = r.match(/^wolontariusze zablokowani: (.+)$/)
  if (blocked) return `bez wolontariuszy: ${blocked[1].split(", ").map((b) => RULE[b] ?? b).join(", ")}`
  if (r.startsWith("scenariusz 2 odpada:")) return r.replace("scenariusz 2 odpada:", "most do służb odpada:")
  return (LABEL_AXIS as Record<string, string>)[r]?.toLowerCase() ?? (KIND_LABEL as Record<string, string>)[r]?.toLowerCase() ?? r
}

export function assignment(a: Row): Assignment {
  return {
    volunteer: a.name ?? a.phone ?? `#${a.volunteer_id}`,
    skills: a.skills ?? [],
    distanceKm: a.distance_km != null ? Math.round(a.distance_km * 10) / 10 : 0,
    status: a.status,
    notifiedAt: a.status === "powiadomiony" ? utc(a.notified_at)?.getTime() : undefined,
    assignmentId: a.id,
    volunteerId: a.volunteer_id,
  }
}

const CORE = new Set(Object.keys(DEFAULT_LABELS))

export function incident(r: Row): Incident {
  const f = r.fields ?? {}
  const ev = r.evaluation ?? {}
  const l = labels(r.labels)
  const raw: Row = r.labels ?? {}
  return {
    awaitingAi: Object.keys(raw).length === 0,
    hasSummary: !!r.summary,
    extraLabels: Object.entries(raw)
      .filter(([k]) => !CORE.has(k))
      .map(([key, x]) => ({ key, value: x.value, confidence: x.confidence ?? 0, operator: x.source === "operator" })),
    id: r.id,
    time: hhmm(r.created_at),
    lat: r.lat ?? 52.2297,
    lon: r.lon ?? 21.0122,
    located: r.lat != null && r.lon != null,
    address: r.address ?? "Adres nieustalony",
    short: r.short ?? r.summary?.slice(0, 48) ?? "Nowe zgłoszenie",
    summary: r.summary ?? "Brak streszczenia.",
    transcript: r.transcript ?? [],
    status: r.status,
    priority: field(f.priority, "P4"),
    kind: field<EventKind>(f.kind, l.event_type.value),
    scenario: field(f.scenario, 4),
    labels: l,
    reasons: (ev.reasons ?? []).map(reason).filter((x: string | null): x is string => x != null),
    gap: ev.gap ? { unit: cap(ev.gap.unit ?? "karetka"), etaMin: ev.gap.eta_min, windowMin: ev.gap.window_min ?? null } : null,
    skillsRequired: ev.skills_required ?? [],
    volunteers: (r.assignments ?? []).map(assignment),
    volunteersPaused: !!r.volunteers_paused,
    unitsApproved: !!r.units_approved,
    cancelReason: r.cancel_reason ?? undefined,
    version: r.version,
  }
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

export function unit(u: Row): Unit {
  return { id: u.callsign ?? String(u.id), dbId: u.id, type: u.type, status: u.status, lat: u.lat, lon: u.lon, incidentId: u.incident_id ?? undefined }
}

export function volunteer(v: Row, sms: Row[], done: number): Volunteer {
  const p = v.profile ?? {}
  return {
    id: v.id,
    name: v.name ?? v.phone,
    phone: v.phone,
    status: v.status,
    consent: !!v.consent_at,
    skills: v.labels ?? [],
    availability: p.dostepnosc ?? p.availability ?? null,
    maxKm: v.max_distance_km ?? null,
    limits: p.ograniczenia ?? p.limits ?? null,
    district: p.rejon ?? p.dzielnica ?? p.district ?? null,
    notes: p.uwagi ?? p.notes ?? null,
    trustLevel: (v.trust_level ?? 1) as TrustLevel,
    tasksDone: done,
    lat: v.lat ?? null,
    lon: v.lon ?? null,
    sms: sms
      .filter((s) => s.phone === v.phone)
      .sort((a, b) => a.id - b.id)
      .map((s): Sms => ({ from: s.direction === "in" ? "wolontariusz" : "system", text: s.body, at: hhmmss(s.created_at) })),
    regStep: typeof p.reg_step === "number" ? p.reg_step : null, // krok rejestracji prowadzonej przez backend
  }
}

// Wpis dziennika audytowego -> wpis w panelu zgłoszenia.
const BY_ARGS_ID = new Set(["evaluate_incident", "cancel_incident", "close_incident", "set_volunteers_paused", "update_incident_field"])
export function auditIncidentId(a: Row): number | undefined {
  const args = a.args ?? {}
  return args.incident_id ?? args.incident ?? (BY_ARGS_ID.has(a.action) ? args.id : undefined) ?? (a.action === "create_incident" ? a.result?.id : undefined)
}

export function audit(a: Row): AuditEntry {
  const who: string = a.actor ?? "system"
  const actor: AuditActor = who.startsWith("volunteer:")
    ? "wolontariusz"
    : who.startsWith("operator") || who === "dyzurny"
      ? "operator"
      : who === "system"
        ? "system"
        : "ai"
  const args = { ...(a.args ?? {}) }
  delete args.incident
  delete args.incident_id
  // Agent (lokalny LLM) pisze po angielsku: w panelu operatora tylko krótki polski wpis, pełna treść zostaje w bazie.
  const agentText = AGENT_TEXT[a.action]?.(a, args)
  if (agentText) return { at: hhmmss(a.created_at), actor, who, tool: a.action, text: agentText, briefing: briefing(a) }
  const parts = [
    Object.entries(args).length ? JSON.stringify(args) : "",
    a.result ? `→ ${JSON.stringify(a.result)}` : "",
    a.reason ? `(${a.reason})` : "",
  ].filter(Boolean)
  return { at: hhmmss(a.created_at), actor, who, tool: a.action, text: parts.join(" ") || "—", briefing: briefing(a) }
}

const AGENT_TEXT: Record<string, (a: Row, args: Row) => string> = {
  agent_briefing_start: () => "Agent analizuje zgłoszenie",
  agent_tool: (_a, args) => `Agent użył narzędzia ${args.tool ?? ""}`.trim(),
  agent_briefing: (a) => (a.result?.error ? "Agent nie zadziałał (szczegóły w logu backendu)" : "Agent zakończył analizę"),
}

const UNIT_PL: Record<string, string> = { karetka: "karetka", straz: "straż", policja: "policja" }
const TOOL_PL: Record<string, string> = {
  dispatch_units: "wysłanie jednostek",
  edit_dispatch: "zmiana jednostek",
  close_incident: "zamknięcie zgłoszenia",
  cancel_incident: "anulowanie zgłoszenia",
}
function briefing(a: Row): Briefing | undefined {
  if (a.action === "agent_briefing_start") return { pending: true }
  if (a.action !== "agent_briefing") return undefined
  const r = a.result ?? {}
  const proposed = (r.proposed ?? []).map(
    (p: { tool: string; arguments: Record<string, unknown> }) =>
      `${TOOL_PL[p.tool] ?? p.tool}${p.arguments.unit_type ? `: ${p.arguments.count ?? 1} × ${UNIT_PL[String(p.arguments.unit_type)] ?? p.arguments.unit_type}` : ""}`,
  )
  return { reply: r.reply, error: r.error, proposed, tools: r.tools }
}
