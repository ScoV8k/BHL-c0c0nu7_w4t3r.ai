import * as React from "react"
import { PhoneIncomingIcon, SendIcon, XIcon } from "lucide-react"

import { LiveDot } from "@/components/live-dot"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

// Tryb bazy: nowa rozmowa 112. Zgłoszenie w bazie powstaje dopiero z pierwszym fragmentem rozmowy.
export function NewCallPanel({ onFirst, onClose }: { onFirst: (text: string) => void; onClose: () => void }) {
  const [text, setText] = React.useState("")
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b px-5 pt-4 pb-3">
        <div className="flex flex-col">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <PhoneIncomingIcon className="size-4" aria-hidden="true" /> Nowa rozmowa 112
          </h2>
          <p className="text-sm text-muted-foreground">
            Pierwszy fragment założy zgłoszenie w bazie. Po „Zakończ rozmowę” ocenią ją modele (LLM i basal-omni).
          </p>
        </div>
        <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={onClose} aria-label="Zamknij" title="Zamknij">
          <XIcon />
        </Button>
      </header>
      <div className="flex flex-col gap-2 px-5 py-4">
        <section className="flex flex-col gap-2 rounded-lg border border-red-200 bg-red-50/60 p-3 dark:border-red-900 dark:bg-red-950/30">
          <h3 className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-red-800 uppercase dark:text-red-300">
            <LiveDot /> Rozmowa na żywo · transkrypcja (Whisper)
          </h3>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (text.trim()) onFirst(text)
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
        </section>
      </div>
    </div>
  )
}
