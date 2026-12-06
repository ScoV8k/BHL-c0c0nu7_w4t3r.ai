import { XIcon } from "lucide-react"

import { LiveDot } from "@/components/live-dot"
import { PhoneSms, SMS_CONTACT, TASK_COMMANDS } from "@/components/phone-sms"
import { QUESTIONS } from "@/sms/quiz"
import { Button } from "@/components/ui/button"
import { VOLUNTEER_STATUS_CLASS as STATUS_CLASS, VOLUNTEER_STATUS_LABEL, type Volunteer } from "@/data/volunteers"
import { cn } from "@/lib/utils"

// Szybkie odpowiedzi pasujące do etapu: zgoda (TAK/NIE), quiz (litery tego pytania),
// pytanie otwarte (bez przycisków), po rejestracji komendy zadania.
function quickReplies(v: Volunteer): string[] {
  if (v.regStep == null) return v.status === "nieaktywny" ? ["START"] : TASK_COMMANDS
  if (v.regStep === 0) return ["TAK", "NIE", "STOP"]
  const q = QUESTIONS[v.regStep - 1]
  return q ? [...Object.keys(q.options), "STOP"] : ["STOP"]
}

export function VolunteerPanel({
  v,
  title,
  onClose,
  onSend,
}: {
  v: Volunteer
  onClose: () => void
  onSend: (text: string) => void
  title?: string // rozmowa zaczęta jako "Nowy numer": ten sam nagłówek po rejestracji, bez przeskoku widoku
}) {
  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-col gap-1.5 border-b px-5 pt-4 pb-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">{title ?? v.name}</h2>
          {!title && (
            <span className={cn("rounded px-1.5 py-0.5 text-xs font-medium", STATUS_CLASS[v.status])}>
              {VOLUNTEER_STATUS_LABEL[v.status]}
            </span>
          )}
          {!title && v.regStep != null && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-red-700 dark:text-red-400">
              <LiveDot /> rejestracja SMS
            </span>
          )}
          <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={onClose} aria-label="Zamknij" title="Zamknij">
            <XIcon />
          </Button>
        </div>
      </header>
      <div className="flex min-h-0 flex-1 justify-center overflow-y-auto px-5 py-4">
        <PhoneSms
          contact={SMS_CONTACT}
          messages={v.sms.map((m) => ({ mine: m.from === "wolontariusz", text: m.text, at: m.at }))}
          onSend={onSend}
          quick={quickReplies(v)}
          placeholder={v.regStep != null ? "odpowiedz, np. TAK, A, B D" : "SMS"}
        />
      </div>
    </div>
  )
}
