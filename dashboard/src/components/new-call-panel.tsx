import * as React from "react"
import { MicIcon, PhoneIncomingIcon, SendIcon, XIcon } from "lucide-react"

import type { MicState, WhisperHealth } from "@/audio/use-mic-call"
import { LiveDot } from "@/components/live-dot"
import { MicBar, type MicControls } from "@/components/mic-bar"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

// Nowa rozmowa 112: operator nagrywa rozmowę. Zgłoszenie powstaje z pierwszym zdaniem i wtedy panel
// przełącza się na zgłoszenie (transkrypcja, streszczenie, kategorie). Bez mikrofonu: tekst wpisany ręcznie.
export function NewCallPanel({
  onFirst,
  onClose,
  mic,
  micState,
  onRecord,
  whisper,
}: {
  onFirst: (text: string) => void
  onClose: () => void
  mic: MicControls
  micState: MicState
  onRecord: () => void
  whisper: WhisperHealth | null
}) {
  const [text, setText] = React.useState("")
  const recording = micState !== "idle"
  const micOk = !!whisper?.ok
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b px-5 pt-4 pb-3">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <PhoneIncomingIcon className="size-4" aria-hidden="true" /> Nowa rozmowa 112
        </h2>
        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto"
          onClick={onClose}
          disabled={recording}
          aria-label="Zamknij"
          title={recording ? "Najpierw zakończ rozmowę" : "Zamknij"}
        >
          <XIcon />
        </Button>
      </header>
      <div className="flex flex-col gap-4 px-5 py-4">
        {recording ? (
          <section className="flex flex-col gap-2 rounded-lg border border-red-200 bg-red-50/60 p-3 dark:border-red-900 dark:bg-red-950/30">
            <h3 className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-red-800 uppercase dark:text-red-300">
              <LiveDot /> Rozmowa na żywo
            </h3>
            <p className="text-[15px] text-muted-foreground">{micState === "starting" ? "Włączanie mikrofonu…" : "Słucham…"}</p>
            {micState === "recording" && <MicBar {...mic} />}
          </section>
        ) : (
          <>
            <Button
              size="lg"
              className="h-12 text-base"
              onClick={onRecord}
              disabled={!micOk}
              title={micOk ? undefined : whisper?.error ? `Whisper nie wstał: ${whisper.error}` : "Serwer Whisper nie działa: python start_demo.py"}
            >
              <MicIcon /> {whisper == null ? "Łączenie…" : micOk ? "Odbierz i nagrywaj" : "Mikrofon niedostępny"}
            </Button>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                if (text.trim()) onFirst(text)
              }}
            >
              <Input
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="albo wpisz, co mówi dzwoniący"
                aria-label="Wypowiedź dzwoniącego"
                className="h-9"
              />
              <Button type="submit" size="icon" variant="outline" aria-label="Dodaj fragment" title="Dodaj fragment" disabled={!text.trim()}>
                <SendIcon />
              </Button>
            </form>
          </>
        )}
      </div>
    </div>
  )
}
