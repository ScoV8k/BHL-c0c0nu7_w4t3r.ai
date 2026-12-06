import * as React from "react"
import { XIcon } from "lucide-react"

import { LiveDot } from "@/components/live-dot"
import { SmsComposer, TASK_COMMANDS } from "@/components/sms-composer"
import { QUESTIONS } from "@/sms/quiz"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ASSIGNMENT_LABEL } from "@/data/incidents"
import { skillText, TRUST_LABEL, VOLUNTEER_STATUS_CLASS as STATUS_CLASS, VOLUNTEER_STATUS_LABEL, type Volunteer } from "@/data/volunteers"
import { useFlash } from "@/lib/use-flash"
import type { VolunteerTask } from "@/lib/volunteer-tasks"
import { cn } from "@/lib/utils"

// Szybkie odpowiedzi pasujące do etapu: zgoda (TAK/NIE), quiz (litery tego pytania),
// pytanie otwarte (bez przycisków), po rejestracji komendy zadania.
function quickReplies(v: Volunteer): string[] {
  if (v.regStep == null) return v.status === "nieaktywny" ? ["START"] : TASK_COMMANDS
  if (v.regStep === 0) return ["TAK", "NIE", "STOP"]
  const q = QUESTIONS[v.regStep - 1]
  return q ? [...Object.keys(q.options), "STOP"] : ["STOP"]
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{children}</h3>
}

// Pole profilu: opis nad wartością (zwarta siatka). Podświetla się, gdy wartość właśnie doszła z SMS-a.
function Field({
  label,
  value,
  flashKey,
  wide,
}: {
  label: string
  value: React.ReactNode
  flashKey?: string // dla wartości, które nie są tekstem (np. lista znaczników)
  wide?: boolean // na całą szerokość
}) {
  const flash = useFlash(flashKey ?? (typeof value === "string" || typeof value === "number" ? value : ""))
  return (
    <div className={cn("-mx-1 flex min-w-0 flex-col px-1 py-0.5", wide && "col-span-2", flash && "value-flash")}>
      <span className="text-[11px] text-muted-foreground">{label}</span>
      <span className="text-sm">{value ?? <span className="text-muted-foreground">—</span>}</span>
    </div>
  )
}

function SmsThread({ v }: { v: Volunteer }) {
  const ref = React.useRef<HTMLOListElement>(null)
  const n = v.sms.length
  React.useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight, behavior: "smooth" })
  }, [n])
  if (n === 0) return <p className="flex-1 px-5 py-3 text-sm text-muted-foreground">Brak SMS-ów. Napisz poniżej jako ten wolontariusz.</p>
  return (
    // Wygaszenie u góry: przewinięta wiadomość znika łagodnie zamiast wchodzić pod nagłówek.
    <ol
      ref={ref}
      className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-5 py-3 [mask-image:linear-gradient(to_bottom,transparent,black_16px)]"
    >
      {v.sms.map((m, i) => {
        const mine = m.from === "wolontariusz"
        return (
          <li key={i} className={cn("flex max-w-[85%] flex-col gap-0.5", mine ? "self-end items-end" : "self-start")}>
            <span
              className={cn(
                "rounded-2xl px-3 py-1.5 text-sm",
                mine ? "rounded-br-sm bg-primary text-primary-foreground" : "rounded-bl-sm bg-muted",
                i === n - 1 && "value-flash",
              )}
            >
              {m.text}
            </span>
            <span className="text-[10px] text-muted-foreground tabular-nums">
              {mine ? v.name : "System"} · {m.at}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export function VolunteerPanel({
  v,
  task,
  onClose,
  onSend,
}: {
  v: Volunteer
  task?: VolunteerTask
  onClose: () => void
  onSend: (text: string) => void
}) {
  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-col gap-1.5 border-b px-5 pt-4 pb-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">{v.name}</h2>
          <span className={cn("rounded px-1.5 py-0.5 text-xs font-medium", STATUS_CLASS[v.status])}>
            {VOLUNTEER_STATUS_LABEL[v.status]}
          </span>
          {v.regStep != null && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-red-700 dark:text-red-400">
              <LiveDot /> rejestracja SMS
            </span>
          )}
          <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={onClose} aria-label="Zamknij profil" title="Zamknij profil">
            <XIcon />
          </Button>
        </div>
        <p className="text-sm text-muted-foreground tabular-nums">
          {v.phone} · zgoda na kontakt: {v.consent ? "tak" : "brak"}
        </p>
      </header>
      {/* Profil zwarty (bez przewijania), pod nim historia SMS zajmuje resztę wysokości i jako jedyna się przewija. */}
      <section className="flex shrink-0 flex-col gap-1.5 border-b px-5 py-3">
        <SectionLabel>Profil</SectionLabel>
        <div className="grid grid-cols-2 gap-x-4 gap-y-1">
          <Field
            wide
            label="Umiejętności"
            flashKey={v.skills.join(",")}
            value={v.skills.length ? (
              <span className="flex flex-wrap gap-1 pt-0.5">
                {v.skills.map((s) => <Badge key={s} variant="outline" className="font-normal">{skillText(s)}</Badge>)}
              </span>
            ) : null}
          />
          <Field label="Dostępność" value={v.availability} />
          <Field label="Zasięg" value={v.maxKm != null ? `${v.maxKm} km` : null} />
          <Field label="Ograniczenia" value={v.limits} />
          <Field label="Rejon" value={v.district} />
          <Field
            label="Zadanie"
            value={task ? `#${task.incidentId} · ${ASSIGNMENT_LABEL[task.status]}` : v.status === "aktywny" ? "wolny" : null}
          />
          <Field label="Zaufanie" value={`${TRUST_LABEL[v.trustLevel]} · zadania: ${v.tasksDone}`} />
          <Field
            wide
            label="Uwagi"
            value={v.notes ? <span className="line-clamp-2" title={v.notes}>{v.notes}</span> : null}
            flashKey={v.notes ?? ""}
          />
        </div>
        <p className="text-[10px] text-muted-foreground">
          Pola z quizu wynikają z reguł; rejon i uwagi z odpowiedzi otwartej (LLM).
        </p>
      </section>
      <h3 className="shrink-0 px-5 pt-3 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
        Historia SMS
      </h3>
      <SmsThread v={v} />
      <SmsComposer
        onSend={onSend}
        quick={quickReplies(v)}
        hint={v.regStep != null ? "Odpowiedz jako wolontariusz (np. TAK, A, B D)" : `Napisz SMS jako ${v.name}`}
      />
    </div>
  )
}
