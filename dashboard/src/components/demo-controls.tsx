import { ChevronDownIcon, FileAudioIcon, KeyboardIcon, LoaderIcon, PhoneCallIcon, PhoneIncomingIcon, TrendingUpIcon, Undo2Icon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import type { Scene } from "@/sim/scenes"

// Sterowanie demo: rozmowa ze skryptu sceny i obciążenie floty (scena C).
// Tryb bazy (onRecordedCall): "Nowe zgłoszenie" losuje nagranie z data/audio i puszcza je przez cały workflow
// w backendzie (Whisper -> potok AI -> reguły -> wolontariusze); rozmowa wpisywana ręcznie jest w menu.
export function DemoControls({
  scenes,
  onCall,
  onManualCall,
  overloaded,
  onToggleLoad,
  audioFiles = [],
  onRecordedCall,
  busy = false,
}: {
  scenes: Scene[]
  onCall: (id: Scene["id"]) => void
  onManualCall: () => void
  overloaded: boolean
  onToggleLoad: () => void
  audioFiles?: string[]
  onRecordedCall?: (audio?: string) => void
  busy?: boolean
}) {
  return (
    <div className="flex items-center gap-2">
      {onRecordedCall ? (
        <Button
          size="sm"
          onClick={() => onRecordedCall()}
          disabled={busy || audioFiles.length === 0}
          title={
            audioFiles.length === 0
              ? "Brak nagrań w data/audio (python data/scripts/make_demo_audio.py)"
              : "Losowe nagranie rozmowy 112: Whisper -> LLM czyszczący + basal-omni (Ollama) -> reguły -> wolontariusze. Bez modelu w Ollamie: komunikat o błędzie."
          }
        >
          {busy ? <LoaderIcon className="animate-spin" /> : <PhoneCallIcon />} Nowe zgłoszenie
        </Button>
      ) : (
        <Button size="sm" onClick={onManualCall} title="Rozmowa 112 wpisywana ręcznie: każda linijka to fragment z Whispera. Etykiety ze słów kluczowych, reguły liczy symulator (zastępstwo potoku AI).">
          <PhoneCallIcon /> Nowa rozmowa
        </Button>
      )}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button size="sm" variant="outline">
            <PhoneIncomingIcon /> Symuluj rozmowę <ChevronDownIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-80">
          {onRecordedCall && (
            <>
              <DropdownMenuLabel className="flex flex-col gap-0.5">
                Nagranie rozmowy (Whisper i potok AI)
                <span className="text-xs font-normal text-muted-foreground">Pliki z data/audio, przez cały workflow w backendzie.</span>
              </DropdownMenuLabel>
              {audioFiles.map((f) => (
                <DropdownMenuItem key={f} disabled={busy} onSelect={() => onRecordedCall(f)}>
                  <FileAudioIcon /> {f}
                </DropdownMenuItem>
              ))}
              <DropdownMenuItem onSelect={onManualCall}>
                <KeyboardIcon /> Wpisz rozmowę ręcznie
              </DropdownMenuItem>
              <DropdownMenuSeparator />
            </>
          )}
          <DropdownMenuLabel className="flex flex-col gap-0.5">
            Rozmowa demo (dane symulowane)
            <span className="text-xs font-normal text-muted-foreground">
              Transkrypcja i etykiety ze skryptu, reguły liczy symulator. To zastępstwo Whispera, basal-omni i silnika reguł.
            </span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          {scenes.map((s) => (
            <DropdownMenuItem key={s.id} onSelect={() => onCall(s.id)} className="flex-col items-start gap-0.5">
              <span className="font-medium">{s.label}</span>
              <span className="text-xs text-muted-foreground">{s.hint}</span>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      <Button
        variant="outline"
        size="sm"
        onClick={onToggleLoad}
        title={overloaded ? "Przywróć karetki do stanu wyjściowego" : "Zajmij wszystkie wolne karetki (scena C)"}
      >
        {overloaded ? (
          <>
            <Undo2Icon /> Przywróć flotę
          </>
        ) : (
          <>
            <TrendingUpIcon /> Zwiększ obciążenie
          </>
        )}
      </Button>
    </div>
  )
}
