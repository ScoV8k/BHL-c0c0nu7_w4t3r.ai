import * as React from "react"
import {
  AlertTriangleIcon,
  BanIcon,
  CheckIcon,
  ChevronDownIcon,
  CircleCheckIcon,
  PauseIcon,
  PlayIcon,
  PhoneOffIcon,
  SendIcon,
  SirenIcon,
  UserIcon,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  ASSIGNMENT_LABEL,
  CONFIDENCE_REVIEW_THRESHOLD,
  KIND_LABEL,
  LABEL_AXIS,
  PRIORITY_STYLE,
  SCENARIO_LABEL,
  usesServices,
  usesVolunteers,
  type EventKind,
  type Field,
  type Incident,
  type Labels,
  type Priority,
  type Scenario,
  type Unit,
  type ExtraLabel,
  EXTRA_AXIS,
  EXTRA_VALUE,
  UNIT_STATUS_LABEL,
  UNIT_TYPE_LABEL,
} from "@/data/incidents"
import { polishReply } from "@/lib/agent-reply"
import { AUDIT_ACTOR_LABEL, labelText, type AuditEntry } from "@/lib/audit"
import type { IncidentPatch } from "@/lib/overrides"
import { skillsText } from "@/data/volunteers"
import { RESPONSE_TIMEOUT_MS } from "@/sms/handle-sms"
import type { UnitPick } from "@/sim/use-fleet"
import { LiveDot } from "@/components/live-dot"
import { AwaitingAi } from "@/components/awaiting-ai"
import { MicBar, type MicControls } from "@/components/mic-bar"
import { byOperator } from "@/lib/fields"
import { useFlash } from "@/lib/use-flash"
import { cn } from "@/lib/utils"

export type { IncidentPatch }

// Wszystko, co panel zgłoszenia może zrobić (przekazywane z App).
export type DetailsActions = {
  onChange: (patch: IncidentPatch) => void
  units: Unit[] // jednostki przypisane do zgłoszenia
  suggestion: UnitPick[] // propozycja wysyłki (najbliższe wolne)
  onDispatch: () => void
  audit: AuditEntry[]
  onNotifyNext: () => void
  onSay: (text: string) => void // ręczna rozmowa: fragment wypowiedzi dzwoniącego
  onHangUp: () => void
  mic?: MicControls // rozmowa nagrywana z mikrofonu (Whisper na żywo)
  onConfirm?: () => void // operator zatwierdza ocenę AI: priorytet, rodzaj i scenariusz stają się jego decyzją
}


// Skąd jest ocena: autor pola "kind" to aktor zapisu w backendzie (simulation.py: ai:basal, ai:llm, keywords;
// skrypty scen: symulator, dane demo: seed). Panel nie może podpisać heurystyki ani skryptu jako modelu.
function engineOf(i: Incident): { labels: string; warn?: boolean } {
  const who = i.kind.source === "ai" ? i.kind.author : ""
  if (who === "ai:llm") return { labels: "z LLM, bez basal-omni · do sprawdzenia", warn: true }
  if (who === "keywords") return { labels: "plan B: słowa kluczowe, nie model", warn: true }
  if (who === "symulator") return { labels: "skrypt demo, nie model", warn: true }
  return { labels: "basal-omni" }
}

// Odprawa agenta (lokalny LLM z narzędziami) po ocenie zgłoszenia. Wpisy dziennika są od najstarszego: bierzemy ostatni.
// Domyślnie zwinięta, operator rozwija. Treść: tylko polska końcówka odpowiedzi (bez rozumowania modelu po angielsku).
function AgentBriefing({ audit }: { audit: AuditEntry[] }) {
  const b = audit.findLast((e) => e.briefing)?.briefing
  if (!b) return null
  const reply = polishReply(b.reply)
  if (!b.pending && !b.error && !reply && !b.proposed?.length) return null // nic po polsku do pokazania
  return (
    <details className="group rounded-lg border border-sky-200 bg-sky-50/60 p-3 dark:border-sky-900 dark:bg-sky-950/30">
      <summary className="flex cursor-pointer list-none items-center gap-2 [&::-webkit-details-marker]:hidden">
        <ChevronDownIcon className="size-3.5 -rotate-90 text-muted-foreground transition-transform group-open:rotate-0" aria-hidden="true" />
        <SectionLabel>Odprawa agenta</SectionLabel>
        <span className="ml-auto text-[11px] text-muted-foreground">
          {b.pending ? "analizuje…" : b.error ? "błąd" : b.tools?.length ? `narzędzia: ${b.tools.length}` : ""}
        </span>
      </summary>
      <div className="mt-1.5 flex flex-col gap-1">
      {b.pending ? (
        <p className="text-sm text-muted-foreground">Agent analizuje zgłoszenie…</p>
      ) : b.error ? (
        <p className="text-sm text-red-700 dark:text-red-400">Agent nie zadziałał: {b.error}</p>
      ) : (
        reply && <p className="text-sm leading-relaxed whitespace-pre-line">{reply}</p>
      )}
      {b.proposed && b.proposed.length > 0 && (
        <p className="text-xs text-amber-800 dark:text-amber-300">
          Proponuje (wymaga Twojej decyzji): {b.proposed.join("; ")}
        </p>
      )}
      </div>
    </details>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{children}</h3>
  )
}

function SourceBadge({ field }: { field: Field<unknown> }) {
  const operator = field.source === "operator"
  return (
    <span
      title={`Ustawione przez: ${field.author}, ${field.at}`}
      className={cn(
        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium",
        operator
          ? "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300"
          : "bg-muted text-muted-foreground",
      )}
    >
      {operator && <UserIcon className="size-3" aria-hidden="true" />}
      {operator ? "Operator" : "AI"} · {field.at}
    </span>
  )
}

// Rozmowa na żywo: fragmenty dopisują się na dole, lista sama przewija się do najnowszego.
function LiveTranscript({
  incident,
  onSay,
  onHangUp,
  mic,
}: {
  incident: Incident
  onSay?: (text: string) => void
  onHangUp: () => void
  mic?: MicControls
}) {
  const [text, setText] = React.useState("")
  const ref = React.useRef<HTMLOListElement>(null)
  const n = incident.transcript.length
  React.useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight, behavior: "smooth" })
  }, [n])
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-red-200 bg-red-50/60 p-3 dark:border-red-900 dark:bg-red-950/30">
      <h3 className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-red-800 uppercase dark:text-red-300">
        <LiveDot /> Rozmowa na żywo
      </h3>
      <ol ref={ref} className="flex max-h-56 flex-col gap-2 overflow-y-auto text-[15px] leading-snug">
        {incident.transcript.map((t, i) => (
          <li key={i} className={cn("flex gap-2", i === n - 1 && "value-flash")}>
            <span className="shrink-0 pt-px text-xs text-muted-foreground tabular-nums">
              {incident.transcriptAt?.[i] ?? ""}
            </span>
            <span>„{t}”</span>
          </li>
        ))}
        {n === 0 && (
          <li className="text-muted-foreground">
            {mic ? "Słucham…" : onSay ? "Wpisz, co mówi dzwoniący." : "Łączenie…"}
          </li>
        )}
      </ol>
      {mic && <MicBar {...mic} />}
      {!mic && onSay && (
        <div className="flex flex-col gap-2 border-t border-red-200 pt-2 dark:border-red-900">
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (!text.trim()) return
              onSay(text)
              setText("")
            }}
          >
            <Input
              autoFocus
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Co mówi dzwoniący, np. „Mąż upadł i nie oddycha”"
              aria-label="Wypowiedź dzwoniącego"
              className="h-9 bg-background"
            />
            <Button type="submit" size="icon" aria-label="Dodaj fragment" title="Dodaj fragment" disabled={!text.trim()}>
              <SendIcon />
            </Button>
          </form>
          <Button variant="outline" size="sm" className="self-start bg-background" onClick={onHangUp} disabled={n === 0}>
            <PhoneOffIcon /> Zakończ rozmowę
          </Button>
        </div>
      )}
    </section>
  )
}

// Możliwe wartości każdej etykiety (do poprawki przez operatora).
const LABEL_OPTIONS: { [K in keyof Labels]: Labels[K]["value"][] } = {
  event_type: Object.keys(KIND_LABEL) as EventKind[],
  life_danger: [true, false],
  critical_time: [true, false],
  injured_people: ["0", "1", "2-5", "6+"],
  safe_for_volunteers: [true, false],
  hands_demand: ["low", "high"],
}
const decode = (s: string) => (s === "true" ? true : s === "false" ? false : s)

// Etykieta z pewnością. Wartość to lista rozwijana: operator może ją poprawić, reguły liczą się od nowa.
function LabelRow({
  k,
  label,
  disabled,
  onFix,
}: {
  k: keyof Labels
  label: Labels[keyof Labels]
  disabled: boolean
  onFix: (value: unknown) => void
}) {
  const pct = Math.round(label.confidence * 100)
  const review = !label.operator && label.confidence < CONFIDENCE_REVIEW_THRESHOLD
  const flash = useFlash(`${String(label.value)}|${pct}`)
  return (
    <div className={cn("-mx-1 flex flex-col gap-0.5 px-1", flash && "value-flash")}>
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="text-muted-foreground">{LABEL_AXIS[k]}</span>
        <span className="flex items-center gap-1.5">
          {review && (
            <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900 dark:bg-amber-950 dark:text-amber-200">
              <AlertTriangleIcon className="size-3" aria-hidden="true" /> do sprawdzenia
            </span>
          )}
          <Select value={String(label.value)} disabled={disabled} onValueChange={(v) => onFix(decode(v))}>
            <SelectTrigger
              size="sm"
              aria-label={`Popraw: ${LABEL_AXIS[k]}`}
              title="Popraw etykietę"
              className="h-6 border-transparent px-1.5 font-bold shadow-none hover:border-input"
            >
              <SelectValue>{labelText(k, label.value)}</SelectValue>
            </SelectTrigger>
            <SelectContent align="end">
              {(LABEL_OPTIONS[k] as unknown[]).map((o) => (
                <SelectItem key={String(o)} value={String(o)}>
                  {labelText(k, o)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {label.operator ? (
            <span
              className="inline-flex w-9 justify-end text-blue-700 dark:text-blue-300"
              title={`Poprawione przez operatora ${label.at ?? ""}`}
            >
              <UserIcon className="size-3.5" aria-label="Operator" />
            </span>
          ) : (
            <span className="w-9 text-right text-xs text-muted-foreground tabular-nums">{pct}%</span>
          )}
        </span>
      </div>
      <Progress
        value={label.operator ? 100 : pct}
        aria-label={`${LABEL_AXIS[k]}: pewność ${pct}%`}
        className={cn("h-1", review && "[&>*]:bg-amber-500", label.operator && "[&>*]:bg-blue-600")}
      />
    </div>
  )
}

// Odliczanie limitu na odpowiedź wolontariusza (Word: 3 min, potem kolejny kandydat).
function Countdown({ since }: { since: number }) {
  const [now, setNow] = React.useState(() => Date.now())
  React.useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [])
  const left = Math.max(0, Math.ceil((since + RESPONSE_TIMEOUT_MS - now) / 1000))
  return (
    <span className="text-xs text-muted-foreground tabular-nums" title="Czas na odpowiedź; potem kolejny kandydat">
      {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
    </span>
  )
}

function AuditLog({ entries }: { entries: AuditEntry[] }) {
  return (
    <details open className="text-sm">
      <summary className="cursor-pointer text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
        Dziennik audytowy ({entries.length})
      </summary>
      {entries.length === 0 ? (
        <p className="mt-2 text-muted-foreground">Brak wpisów od uruchomienia (dane przykładowe).</p>
      ) : (
        <ol className="mt-2 flex flex-col divide-y rounded-md border">
          {[...entries].reverse().map((e, i) => (
            <li key={i} className="grid grid-cols-[56px_1fr] gap-x-2 px-3 py-1.5">
              <span className="pt-px text-xs text-muted-foreground tabular-nums">{e.at}</span>
              <span className="flex min-w-0 flex-col">
                <span className="flex items-center gap-1.5 text-xs">
                  <span
                    className={cn(
                      "font-medium",
                      e.actor === "operator" && "text-blue-700 dark:text-blue-300",
                      e.actor === "wolontariusz" && "text-teal-700 dark:text-teal-300",
                    )}
                  >
                    {e.actor === "wolontariusz" || AUDIT_ACTOR_LABEL[e.actor] === e.who
                      ? e.who
                      : `${AUDIT_ACTOR_LABEL[e.actor]} · ${e.who}`}
                  </span>
                  <code className="rounded bg-muted px-1 text-[10px]">{e.tool}</code>
                </span>
                <span className="break-words">{e.text}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </details>
  )
}

// Dodatkowe osie (backend/config/labels.yaml): tylko do odczytu. Alarm = wartość gorsza niż "brak" / "nie".
function ExtraLabels({ labels }: { labels: ExtraLabel[] }) {
  const alarm = (l: ExtraLabel) => (typeof l.value === "boolean" ? l.value : l.value !== "none")
  const alarms = labels.filter(alarm)
  const text = (l: ExtraLabel) =>
    typeof l.value === "boolean" ? (l.value ? "tak" : "nie") : (EXTRA_VALUE[l.value] ?? l.value)
  return (
    <details className="mt-1 rounded-md border text-sm" open={alarms.length > 0}>
      <summary className="cursor-pointer px-3 py-1.5 text-xs text-muted-foreground">
        Dodatkowe etykiety ({labels.length})
        {alarms.length > 0 && (
          <span className="ml-2 font-medium text-amber-800 dark:text-amber-300">
            {alarms.map((l) => `${EXTRA_AXIS[l.key] ?? l.key}: ${text(l)}`).join(" · ")}
          </span>
        )}
      </summary>
      <ul className="flex flex-col gap-1 border-t px-3 py-2">
        {labels.map((l) => (
          <li key={l.key} className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground">
              {EXTRA_AXIS[l.key] ?? l.key}
            </span>
            <span className={cn("shrink-0", alarm(l) && "font-semibold text-amber-800 dark:text-amber-300")}>
              {text(l)} <span className="text-[10px] font-normal text-muted-foreground">{Math.round(l.confidence * 100)}%</span>
            </span>
          </li>
        ))}
      </ul>
    </details>
  )
}

function GapBox({ incident }: { incident: Incident }) {
  const g = incident.gap
  const flash = useFlash(g ? `${g.etaMin}|${g.windowMin}` : "")
  if (!g) return null
  if (g.windowMin == null) {
    return (
      <p className="rounded-md bg-muted px-3 py-2 text-sm">
        {g.unit} za <b>{g.etaMin} min</b> · brak okna krytycznego
      </p>
    )
  }
  const gap = g.etaMin - g.windowMin
  const late = gap > 0
  return (
    <p
      className={cn(
        "rounded-md px-3 py-2 text-sm",
        flash && "ring-2 ring-amber-400",
        late
          ? "bg-red-50 text-red-900 dark:bg-red-950/50 dark:text-red-200"
          : "bg-green-50 text-green-900 dark:bg-green-950/50 dark:text-green-200",
      )}
    >
      {g.unit} za <b>{g.etaMin} min</b> · okno {g.windowMin} min ·{" "}
      {late ? (
        <b>luka w pomocy {gap} min</b>
      ) : (
        <b>służby zdążą</b>
      )}
    </p>
  )
}

export function IncidentDetails({
  incident,
  onChange,
  units,
  suggestion,
  onDispatch,
  audit,
  onNotifyNext,
  onSay,
  onHangUp,
  mic,
  onConfirm,
}: DetailsActions & { incident: Incident }) {
  const [cancelling, setCancelling] = React.useState(false)
  const [reason, setReason] = React.useState("")
  const scenario = incident.scenario.value
  const finished = incident.status === "zakonczone" || incident.status === "anulowane"
  const summaryFlash = useFlash(incident.summary)
  const engine = engineOf(incident)
  // Bez oceny AI pole ze źródłem "ai" ma tylko wartość domyślną: nie pokazujemy jej jako wybranej.
  const pending = (f: Field<unknown>) => !!incident.awaitingAi && f.source !== "operator"

  return (
    <div className="flex flex-col gap-4">
      {incident.problem && (
        // SMS PROBLEM: zgłoszenie wraca do operatora (Word), wolontariusze wstrzymani.
        <div className="flex flex-col gap-2 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-900 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          <p className="flex items-center gap-2 font-semibold">
            <AlertTriangleIcon className="size-4" aria-hidden="true" /> Wolontariusz zgłosił PROBLEM
          </p>
          <p>{incident.problem}. Wolontariusze wstrzymani, decyzja należy do operatora.</p>
          <Button size="sm" variant="outline" className="self-start" onClick={() => onChange({ problem: undefined })}>
            <CheckIcon /> Przyjąłem, zajmuję się
          </Button>
        </div>
      )}
      {incident.callActive && (
        <LiveTranscript incident={incident} onSay={incident.manual ? onSay : undefined} onHangUp={onHangUp} mic={mic} />
      )}
      <section className="flex flex-col gap-1">
        <div className="flex items-center justify-between gap-2">
          <SectionLabel>Streszczenie</SectionLabel>
          {incident.awaitingAi && <AwaitingAi />}
        </div>
        {(!incident.awaitingAi || incident.hasSummary) && (
          <p className={cn("-mx-1 px-1 text-sm leading-relaxed", summaryFlash && "value-flash")}>{incident.summary}</p>
        )}
        {!incident.callActive && incident.transcript.length > 0 && (
          // Po rozmowie transkrypcja zostaje jako zapis (transcript_chunks).
          <details className="mt-1 text-sm">
            <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
              Transkrypcja ({incident.transcript.length} {incident.transcript.length === 1 ? "fragment" : incident.transcript.length < 5 ? "fragmenty" : "fragmentów"})
            </summary>
            <ol className="mt-2 flex flex-col gap-1 border-l-2 pl-3 text-muted-foreground">
              {incident.transcript.map((t, i) => (
                <li key={i}>
                  {incident.transcriptAt?.[i] && <span className="mr-2 text-xs tabular-nums">{incident.transcriptAt[i]}</span>}
                  „{t}”
                </li>
              ))}
            </ol>
          </details>
        )}
      </section>

      <AgentBriefing audit={audit} />

      {/* Bez wyniku potoku AI nie pokazujemy domyślnych etykiet z pewnością 0%: wyglądałyby jak ocena. */}
      {incident.awaitingAi ? null : (
        <>

      <section className="flex flex-col gap-2">
        <div className="flex items-baseline justify-between gap-2">
          <SectionLabel>Kategorie</SectionLabel>
          {engine.warn ? (
            // ocena nie z modelu (plan B albo skrypt demo): operator musi to widzieć
            <span className="text-[10px] font-medium text-amber-700 dark:text-amber-400">{engine.labels}</span>
          ) : (
            <span className="text-[10px] text-muted-foreground">kliknij, by poprawić</span>
          )}
        </div>
        {(Object.keys(LABEL_AXIS) as (keyof Labels)[]).map((key) => (
          <LabelRow
            key={key}
            k={key}
            label={incident.labels[key]}
            disabled={finished}
            onFix={(value) =>
              onChange({
                labels: {
                  [key]: { value, confidence: 1, operator: true, at: new Date().toTimeString().slice(0, 5) },
                } as Partial<Labels>,
              })
            }
          />
        ))}
        {incident.skillsRequired.length > 0 && (
          <p className="pt-1 text-sm">
            <span className="text-muted-foreground">Wymagane umiejętności: </span>
            {skillsText(incident.skillsRequired)}
          </p>
        )}
        {incident.extraLabels && incident.extraLabels.length > 0 && <ExtraLabels labels={incident.extraLabels} />}
      </section>

      <section className="flex flex-col gap-2">
        <SectionLabel>Uzasadnienie</SectionLabel>
        {incident.reasons.length > 0 && <div className="flex flex-wrap gap-1.5">
          {incident.reasons.map((r) => (
            <Badge key={r} variant="outline" className="h-auto py-0.5 whitespace-normal">
              {r}
            </Badge>
          ))}
        </div>}
        <GapBox incident={incident} />
      </section>

        </>
      )}

      <section className="flex flex-col gap-3 rounded-lg bg-muted/60 p-3">
        <div className="flex items-center justify-between gap-2">
          <SectionLabel>Ocena</SectionLabel>
          {onConfirm && !finished && !incident.awaitingAi &&
            [incident.priority, incident.kind, incident.scenario].some((f) => f.source !== "operator") && (
              <Button size="sm" variant="outline" className="h-7 bg-background" onClick={onConfirm}>
                <CheckIcon /> Zatwierdź
              </Button>
            )}
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">Priorytet</span>
            <SourceBadge field={incident.priority} />
          </div>
          <ToggleGroup
            type="single"
            variant="outline"
            value={pending(incident.priority) ? "" : incident.priority.value}
            disabled={finished}
            onValueChange={(v) => v && onChange({ priority: byOperator(v as Priority) })}
            className="w-full bg-background"
          >
            {(["P1", "P2", "P3", "P4"] as Priority[]).map((p) => (
              <ToggleGroupItem
                key={p}
                value={p}
                aria-label={`${p}: ${PRIORITY_STYLE[p].label}`}
                className={cn("h-9 flex-1 font-bold", PRIORITY_STYLE[p].activeClassName)}
              >
                {p}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">Rodzaj zdarzenia</span>
            <SourceBadge field={incident.kind} />
          </div>
          <Select
            value={pending(incident.kind) ? "" : incident.kind.value}
            disabled={finished}
            onValueChange={(v) => onChange({ kind: byOperator(v as EventKind) })}
          >
            <SelectTrigger className="w-full bg-background" aria-label="Rodzaj zdarzenia">
              <SelectValue placeholder="czeka na ocenę AI" />
            </SelectTrigger>
            <SelectContent>
              {(Object.keys(KIND_LABEL) as EventKind[]).map((k) => (
                <SelectItem key={k} value={k}>
                  {KIND_LABEL[k]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">Scenariusz</span>
            <SourceBadge field={incident.scenario} />
          </div>
          <Select
            value={pending(incident.scenario) ? "" : String(scenario)}
            disabled={finished}
            onValueChange={(v) => onChange({ scenario: byOperator(Number(v) as Scenario) })}
          >
            <SelectTrigger className="w-full bg-background" aria-label="Scenariusz">
              <SelectValue placeholder="czeka na ocenę AI" />
            </SelectTrigger>
            <SelectContent>
              {([1, 2, 3, 4] as Scenario[]).map((s) => (
                <SelectItem key={s} value={String(s)}>
                  {s}. {SCENARIO_LABEL[s]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </section>

      {usesVolunteers(scenario) && (
        <section className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <SectionLabel>Wolontariusze</SectionLabel>
            {incident.volunteersPaused && (
              <Badge variant="outline" className="text-amber-700 dark:text-amber-300">
                wstrzymane
              </Badge>
            )}
          </div>
          {incident.noCandidates && (
            <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
              Brak wolnego wolontariusza w zasięgu. Decyzja należy do operatora.
            </p>
          )}
          {incident.volunteers.length === 0 ? (
            !incident.noCandidates && <p className="text-sm text-muted-foreground">Szukanie kandydatów…</p>
          ) : (
            <ul className="flex flex-col divide-y rounded-md border text-sm">
              {incident.volunteers.map((v) => (
                <li key={v.volunteer} className="flex items-center justify-between gap-2 px-3 py-1.5">
                  <span className="min-w-0">
                    <span className="font-medium">{v.volunteer}</span>
                    <span className="text-muted-foreground"> · {skillsText(v.skills)} · {v.distanceKm} km</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-1.5">
                    {v.status === "powiadomiony" && v.notifiedAt && <Countdown since={v.notifiedAt} />}
                    <Badge
                      variant="secondary"
                      className={cn((v.status === "odmowa" || v.status === "brak_odpowiedzi") && "text-muted-foreground line-through")}
                    >
                      {ASSIGNMENT_LABEL[v.status]}
                    </Badge>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {((usesServices(scenario) && !incident.awaitingAi) || units.length > 0) && (
        <section className="flex flex-col gap-2">
          <SectionLabel>Jednostki</SectionLabel>
          {units.length > 0 ? (
            <ul className="flex flex-col divide-y rounded-md border text-sm">
              {units.map((u) => (
                <li key={u.id} className="flex items-center justify-between gap-2 px-3 py-1.5">
                  <span>
                    <b>{u.id}</b> <span className="text-muted-foreground">· {UNIT_TYPE_LABEL[u.type]}</span>
                  </span>
                  <Badge variant="secondary">{UNIT_STATUS_LABEL[u.status]}</Badge>
                </li>
              ))}
            </ul>
          ) : (
            !finished && (
              <p className="text-sm text-muted-foreground">
                Propozycja:{" "}
                {suggestion.map((p, n) => (
                  <span key={p.type}>
                    {n > 0 && ", "}
                    {p.unit ? (
                      <b className="text-foreground">
                        {p.unit.id} ({UNIT_TYPE_LABEL[p.type].toLowerCase()}, {p.km} km)
                      </b>
                    ) : (
                      <b className="text-red-700 dark:text-red-400">brak wolnej: {UNIT_TYPE_LABEL[p.type].toLowerCase()}</b>
                    )}
                  </span>
                ))}
              </p>
            )
          )}
        </section>
      )}

      {!finished && (
        <section className="flex flex-col gap-2">
          <SectionLabel>Działania</SectionLabel>
          <div className="flex flex-wrap gap-2">
            {usesServices(scenario) && !incident.unitsApproved && !pending(incident.scenario) && (
              <Button
                className="flex-1"
                disabled={!suggestion.some((p) => p.unit)}
                onClick={onDispatch}
                title="Akcja wymaga zgody operatora: jednostki zmienią stan na W drodze"
              >
                <SirenIcon /> Zatwierdź wysłanie{" "}
                {suggestion.filter((p) => p.unit).map((p) => p.unit!.id).join(", ") || "(brak wolnych)"}
              </Button>
            )}
            {usesServices(scenario) && incident.unitsApproved && (
              <Button variant="outline" className="flex-1" onClick={() => onChange({ status: "zakonczone" })}>
                <CircleCheckIcon /> Zamknij zgłoszenie
              </Button>
            )}
            {usesVolunteers(scenario) && !incident.volunteersPaused && !incident.callActive && (
              <Button variant="outline" className="flex-1" onClick={onNotifyNext}>
                <SendIcon /> Powiadom kolejnego
              </Button>
            )}
            {usesVolunteers(scenario) && (
              <Button
                variant="outline"
                className="flex-1"
                onClick={() => onChange({ volunteersPaused: !incident.volunteersPaused })}
              >
                {incident.volunteersPaused ? (
                  <>
                    <PlayIcon /> Wznów wolontariuszy
                  </>
                ) : (
                  <>
                    <PauseIcon /> Wstrzymaj wolontariuszy
                  </>
                )}
              </Button>
            )}
            {/* Samo „Anuluj” myli się z „zamknij bez zmian”, więc pełna nazwa akcji. */}
            {!cancelling && (
              <Button
                variant="ghost"
                className="text-muted-foreground"
                onClick={() => setCancelling(true)}
                aria-expanded={false}
              >
                <BanIcon /> Anuluj zgłoszenie…
              </Button>
            )}
          </div>
          {scenario === 1 && (
            <p className="text-xs text-muted-foreground">
              Zgłoszenie tylko dla wolontariuszy zamyka wolontariusz SMS-em „KONIEC”.
            </p>
          )}
          {cancelling && (
            <form
              className="flex flex-wrap gap-2"
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault() // Esc zamyka tylko formularz, nie cały panel
                  setCancelling(false)
                }
              }}
              onSubmit={(e) => {
                e.preventDefault()
                if (!reason.trim()) return
                onChange({ status: "anulowane", cancelReason: reason.trim() })
                setCancelling(false)
              }}
            >
              <Input
                autoFocus
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Powód anulowania (wymagany)"
                aria-label="Powód anulowania"
                className="min-w-0 flex-1 basis-full"
              />
              <Button type="submit" variant="destructive" disabled={!reason.trim()}>
                <CheckIcon /> Potwierdź anulowanie
              </Button>
              <Button type="button" variant="ghost" onClick={() => setCancelling(false)}>
                Wróć
              </Button>
            </form>
          )}
        </section>
      )}

      {incident.status === "anulowane" && incident.cancelReason && (
        <p className="rounded-md bg-muted p-3 text-sm">
          Anulowane. Powód: <b>{incident.cancelReason}</b>
        </p>
      )}

      <AuditLog entries={audit} />
    </div>
  )
}
