import { Loader2Icon, PhoneOffIcon } from "lucide-react"

import { Button } from "@/components/ui/button"

export type MicControls = { level: number; pending: number; onStop: () => void }

// Pasek trwającego nagrania: głośność (widać, że mikrofon słyszy), praca Whispera i koniec rozmowy.
export function MicBar({ level, pending, onStop }: MicControls) {
  return (
    <div className="flex flex-col gap-2 border-t border-red-200 pt-2 dark:border-red-900">
      <div className="flex items-center gap-3">
        <span className="relative flex size-2.5 shrink-0" aria-hidden="true">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-red-500 opacity-60" />
          <span className="relative inline-flex size-2.5 rounded-full bg-red-600" />
        </span>
        <span className="text-sm font-medium text-red-800 dark:text-red-300">Nagrywanie</span>
        <div
          className="h-1.5 flex-1 overflow-hidden rounded-full bg-red-100 dark:bg-red-950"
          role="meter"
          aria-label="Głośność mikrofonu"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(level * 100)}
        >
          <div className="h-full rounded-full bg-red-600 transition-[width] duration-100" style={{ width: `${level * 100}%` }} />
        </div>
      </div>
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground" aria-live="polite">
          {pending > 0 ? (
            <>
              <Loader2Icon className="size-3 animate-spin" aria-hidden="true" /> Whisper przepisuje fragment…
            </>
          ) : (
            "Fragment idzie do Whispera po każdej pauzie w mowie."
          )}
        </span>
        <Button variant="outline" size="sm" className="shrink-0 bg-background" onClick={onStop}>
          <PhoneOffIcon /> Zakończ rozmowę
        </Button>
      </div>
    </div>
  )
}
