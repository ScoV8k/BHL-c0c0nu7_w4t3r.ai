import * as React from "react"
import { XIcon } from "lucide-react"

import { SmsComposer } from "@/components/sms-composer"
import { Button } from "@/components/ui/button"
import type { Sms } from "@/data/volunteers"
import { cn } from "@/lib/utils"

// Telefon z nieznanego numeru: dopiero START zakłada profil (Word: SMS z niezarejestrowanego numeru niczego nie zmienia).
export function NewNumberPanel({
  onSend,
  onRegistered,
  onClose,
}: {
  onSend: (text: string) => { id: number | null; replies: string[] } | Promise<{ id: number | null; replies: string[] }>
  onRegistered: (id: number) => void
  onClose: () => void
}) {
  const [thread, setThread] = React.useState<Sms[]>([])
  const time = () => new Date().toTimeString().slice(0, 8)
  const send = async (text: string) => {
    const r = await onSend(text)
    if (r.id != null) return onRegistered(r.id) // profil powstał: dalej rozmowa w jego panelu
    setThread((t) => [
      ...t,
      { from: "wolontariusz", text, at: time() },
      ...r.replies.map((x) => ({ from: "system" as const, text: x, at: time() })),
    ])
  }
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b px-5 pt-4 pb-3">
        <div className="flex flex-col">
          <h2 className="text-lg font-semibold">Nowy numer</h2>
          <p className="text-sm text-muted-foreground">Symulator SMS: napisz START, aby zarejestrować wolontariusza.</p>
        </div>
        <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={onClose} aria-label="Zamknij" title="Zamknij">
          <XIcon />
        </Button>
      </header>
      <ol className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-5 py-4">
        {thread.length === 0 && <li className="text-sm text-muted-foreground">Brak wiadomości.</li>}
        {thread.map((m, i) => (
          <li key={i} className={cn("flex max-w-[85%] flex-col gap-0.5", m.from === "wolontariusz" ? "items-end self-end" : "self-start")}>
            <span className={cn("rounded-2xl px-3 py-1.5 text-sm", m.from === "wolontariusz" ? "rounded-br-sm bg-primary text-primary-foreground" : "rounded-bl-sm bg-muted")}>
              {m.text}
            </span>
            <span className="text-[10px] text-muted-foreground tabular-nums">{m.from === "wolontariusz" ? "Nowy numer" : "System"} · {m.at}</span>
          </li>
        ))}
      </ol>
      <SmsComposer onSend={send} hint="Napisz SMS, np. START" quick={["START"]} />
    </div>
  )
}
