import type { DataMode } from "@/api/use-backend"
import { cn } from "@/lib/utils"

// Skąd są dane: baza (API) czy demo w przeglądarce. Ważne na prezentacji, żeby nie mylić symulacji z bazą.
export function DataModeBadge({ mode, error }: { mode: DataMode; error: string | null }) {
  const label = mode === "api" ? "Baza" : mode === "demo" ? "Demo" : "Łączenie…"
  const title =
    mode === "api"
      ? "Dane z bazy przez API (backend na :8000), zmiany na żywo przez /ws"
      : mode === "demo"
        ? `API niedostępne${error ? ` (${error})` : ""}: dane przykładowe w przeglądarce. Ponowna próba co 5 s.`
        : "Łączenie z API…"
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs whitespace-nowrap",
        mode === "api" && "border-green-300 bg-green-50 text-green-800 dark:border-green-900 dark:bg-green-950/40 dark:text-green-300",
        mode !== "api" && "text-muted-foreground",
      )}
    >
      <span
        aria-hidden="true"
        className={cn("size-1.5 rounded-full", mode === "api" ? "bg-green-600" : mode === "demo" ? "bg-amber-500" : "bg-muted-foreground")}
      />
      {label}
    </span>
  )
}
