import { HourglassIcon } from "lucide-react"

import { cn } from "@/lib/utils"

// Zgłoszenie bez wyniku potoku AI: zamiast domyślnych wartości (P4, scenariusz 4) jasny stan "czeka".
export function AwaitingAi({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border border-dashed px-2 py-0.5 text-xs whitespace-nowrap text-muted-foreground",
        className,
      )}
      title="Brak etykiet basal-omni i oceny reguł. Operator może ustawić pola ręcznie."
    >
      <HourglassIcon className="size-3" aria-hidden="true" /> czeka na ocenę AI
    </span>
  )
}
