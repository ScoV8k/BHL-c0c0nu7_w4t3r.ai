import * as React from "react"
import { Loader2Icon, MicIcon, PhoneIncomingIcon, SendIcon, XIcon } from "lucide-react"

import type { MicState } from "@/audio/use-mic-call"
import { LiveDot } from "@/components/live-dot"
import { MicBar, type MicControls } from "@/components/mic-bar"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

// Tryb bazy: nowa rozmowa 112. Zgłoszenie w bazie powstaje dopiero z pierwszym fragmentem rozmowy.
// Główna droga: mikrofon -> Whisper -> potok AI (LLM + basal-omni). Zapasowa: tekst wpisany ręcznie (symulator).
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
  whisper: { ok: boolean; ready: boolean } | null
}) {
  const [text, setText] = React.useState("")
  const recording = micState !== "idle"
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b px-5 pt-4 pb-3">
        <div className="flex flex-col">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <PhoneIncomingIcon className="size-4" aria-hidden="true" /> Nowa rozmowa 112
          </h2>
          <p className="text-sm text-muted-foreground">Zgłoszenie powstanie w bazie po pierwszym zdaniu dzwoniącego.</p>
        </div>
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
        <section className="flex flex-col gap-2 rounded-lg border border-red-200 bg-red-50/60 p-3 dark:border-red-900 dark:bg-red-950/30">
          <h3 className="flex items-center gap-2 text-[11px] font-medium tracking-wide text-red-800 uppercase dark:text-red-300">
            <LiveDot /> Rozmowa na żywo · Whisper → LLM → basal-omni
          </h3>
          {recording ? (
            <>
              <p className="text-sm text-muted-foreground">
                {micState === "starting" ? "Włączanie mikrofonu…" : "Słucham. Mów do mikrofonu jak dzwoniący."}
              </p>
              {micState === "recording" && <MicBar {...mic} />}
            </>
          ) : (
            <>
              <Button size="lg" className="self-start" onClick={onRecord} disabled={!whisper?.ok}>
                <MicIcon /> Nagrywaj z mikrofonu
              </Button>
              <WhisperStatus whisper={whisper} />
            </>
          )}
        </section>

        {!recording && (
          <section className="flex flex-col gap-2">
            <h3 className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
              Bez mikrofonu (zapas)
            </h3>
            <p className="text-xs text-muted-foreground">
              Wpisany tekst omija Whispera i model: etykiety liczy symulator ze słów kluczowych.
            </p>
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
                placeholder="Co mówi dzwoniący, np. „Mąż upadł i nie oddycha”"
                aria-label="Wypowiedź dzwoniącego"
                className="h-9"
              />
              <Button type="submit" size="icon" aria-label="Dodaj fragment" title="Dodaj fragment" disabled={!text.trim()}>
                <SendIcon />
              </Button>
            </form>
          </section>
        )}
      </div>
    </div>
  )
}

function WhisperStatus({ whisper }: { whisper: { ok: boolean; ready: boolean } | null }) {
  if (whisper == null)
    return (
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Loader2Icon className="size-3 animate-spin" aria-hidden="true" /> Sprawdzanie serwera Whisper…
      </p>
    )
  if (!whisper.ok)
    return (
      <p className="text-xs text-muted-foreground">
        Serwer Whisper nie działa. Uruchom w katalogu projektu:{" "}
        <code className="rounded bg-muted px-1 py-0.5 text-[11px]">python -m whisper.live_server</code>
      </p>
    )
  return (
    <p className="text-xs text-muted-foreground">
      {whisper.ready
        ? "Whisper gotowy. Etykiety pojawią się, gdy potok AI (ai.worker) przeliczy rozmowę."
        : "Whisper ładuje model: pierwsze zdanie może potrwać dłużej."}
    </p>
  )
}
