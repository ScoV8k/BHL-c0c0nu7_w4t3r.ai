import * as React from "react"
import { SendIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

// Pole do pisania SMS-a jako ten wolontariusz (symulator telefonu). Szybkie komendy z Worda pod spodem.
const QUICK = ["TAK", "NIE", "KONIEC", "PROBLEM", "STOP"]
export function SmsComposer({ onSend, hint }: { onSend: (text: string) => void; hint: string }) {
  const [text, setText] = React.useState("")
  const send = (t: string) => {
    if (!t.trim()) return
    onSend(t)
    setText("")
  }
  return (
    <div className="flex flex-col gap-2 border-t px-5 py-3">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          send(text)
        }}
      >
        <Input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={hint}
          aria-label="Treść SMS-a"
          className="h-9"
        />
        <Button type="submit" size="icon" aria-label="Wyślij SMS" title="Wyślij SMS" disabled={!text.trim()}>
          <SendIcon />
        </Button>
      </form>
      <div className="flex flex-wrap gap-1.5">
        {QUICK.map((q) => (
          <Button key={q} type="button" variant="outline" size="xs" onClick={() => send(q)}>
            {q}
          </Button>
        ))}
      </div>
    </div>
  )
}

