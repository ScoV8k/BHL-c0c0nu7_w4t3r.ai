import * as React from "react"
import { XIcon } from "lucide-react"

import { LiveDot } from "@/components/live-dot"
import { SmsComposer } from "@/components/sms-composer"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ASSIGNMENT_LABEL } from "@/data/incidents"
import { TRUST_LABEL, VOLUNTEER_STATUS_CLASS as STATUS_CLASS, VOLUNTEER_STATUS_LABEL, type Volunteer } from "@/data/volunteers"
import { useFlash } from "@/lib/use-flash"
import type { VolunteerTask } from "@/lib/volunteer-tasks"
import { cn } from "@/lib/utils"

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{children}</h3>
}

// Wiersz profilu; podświetla się, gdy wartość właśnie doszła z rejestracji.
function Row({
  label,
  value,
  source,
  flashKey,
}: {
  label: string
  value: React.ReactNode
  source?: string
  flashKey?: string // dla wartości, które nie są tekstem (np. lista znaczników)
}) {
  const flash = useFlash(flashKey ?? (typeof value === "string" || typeof value === "number" ? value : ""))
  return (
    <div className={cn("-mx-1 grid grid-cols-[120px_1fr] gap-2 px-1 py-1 text-sm", flash && "value-flash")}>
      <span className="text-muted-foreground">{label}</span>
      <span className="flex flex-col">
        {value ?? <span className="text-muted-foreground">—</span>}
        {source && value != null && <span className="text-[10px] text-muted-foreground">{source}</span>}
      </span>
    </div>
  )
}

function SmsThread({ v }: { v: Volunteer }) {
  const ref = React.useRef<HTMLOListElement>(null)
  const n = v.sms.length
  React.useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight, behavior: "smooth" })
  }, [n])
  if (n === 0) return <p className="text-sm text-muted-foreground">Brak SMS-ów. Napisz poniżej jako ten wolontariusz.</p>
  return (
    <ol ref={ref} className="flex max-h-[340px] flex-col gap-2 overflow-y-auto pr-1">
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
        <p className="text-sm text-muted-foreground tabular-nums">{v.phone}</p>
      </header>
      <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-5 py-4">
        <section className="flex flex-col">
          <SectionLabel>Profil</SectionLabel>
          <Row label="Zgoda na kontakt" value={v.consent ? "tak" : null} />
          <Row
            label="Umiejętności"
            value={v.skills.length ? (
              <span className="flex flex-wrap gap-1">
                {v.skills.map((s) => <Badge key={s} variant="outline" className="font-normal">{s}</Badge>)}
              </span>
            ) : null}
            source="z quizu (reguły)"
            flashKey={v.skills.join(",")}
          />
          <Row label="Dostępność" value={v.availability} source="z quizu (reguły)" />
          <Row label="Zasięg" value={v.maxKm != null ? `${v.maxKm} km` : null} source="z quizu (reguły)" />
          <Row label="Ograniczenia" value={v.limits} source="z quizu (reguły)" />
          <Row label="Rejon" value={v.district} source={v.notes ? "z odpowiedzi otwartej (LLM)" : undefined} />
          <Row label="Uwagi" value={v.notes} source="z odpowiedzi otwartej (LLM)" />
          <Row label="Zaufanie" value={TRUST_LABEL[v.trust]} source={`wykonane zadania: ${v.tasksDone}`} />
          <Row
            label="Zadanie"
            value={task ? `#${task.incidentId} · ${ASSIGNMENT_LABEL[task.status]}` : v.status === "aktywny" ? "wolny" : null}
          />
        </section>
        <section className="flex flex-col gap-2">
          <SectionLabel>Historia SMS</SectionLabel>
          <SmsThread v={v} />
        </section>
      </div>
      <SmsComposer
        onSend={onSend}
        hint={v.regStep != null ? "Odpowiedz jako wolontariusz (np. TAK, A, B D)" : `Napisz SMS jako ${v.name}`}
      />
    </div>
  )
}
