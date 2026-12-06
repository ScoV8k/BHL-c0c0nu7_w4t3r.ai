import * as React from "react"
import { XIcon } from "lucide-react"

import { PhoneSms, SMS_CONTACT } from "@/components/phone-sms"
import { Button } from "@/components/ui/button"
import type { Sms } from "@/data/volunteers"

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
        <h2 className="text-lg font-semibold">Nowy numer</h2>
        <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={onClose} aria-label="Zamknij" title="Zamknij">
          <XIcon />
        </Button>
      </header>
      <div className="flex min-h-0 flex-1 justify-center overflow-y-auto px-5 py-4">
        <PhoneSms
          contact={SMS_CONTACT}
          messages={thread.map((m) => ({ mine: m.from === "wolontariusz", text: m.text, at: m.at }))}
          onSend={(t) => void send(t)}
          quick={["START"]}
          placeholder="napisz START"
        />
      </div>
    </div>
  )
}
