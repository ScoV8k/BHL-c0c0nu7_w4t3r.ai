import { ChevronDownIcon, PhoneCallIcon, PhoneIncomingIcon, TrendingUpIcon, Undo2Icon } from "lucide-react"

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
export function DemoControls({
  scenes,
  onCall,
  onManualCall,
  overloaded,
  onToggleLoad,
}: {
  scenes: Scene[]
  onCall: (id: Scene["id"]) => void
  onManualCall: () => void
  overloaded: boolean
  onToggleLoad: () => void
}) {
  return (
    <div className="flex items-center gap-2">
      <Button size="sm" onClick={onManualCall} title="Rozmowa 112 wpisywana ręcznie: każda linijka to fragment z Whispera">
        <PhoneCallIcon /> Nowa rozmowa
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button size="sm" variant="outline">
            <PhoneIncomingIcon /> Symuluj rozmowę <ChevronDownIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-80">
          <DropdownMenuLabel>Rozmowa demo (dane symulowane)</DropdownMenuLabel>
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
