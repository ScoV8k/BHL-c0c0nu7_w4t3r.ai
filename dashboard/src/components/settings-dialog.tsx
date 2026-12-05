import { MonitorIcon, MoonIcon, SunIcon } from "lucide-react"

import { useTheme, type Theme } from "@/components/theme-provider"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

const THEME_OPTIONS: { value: Theme; label: string; icon: typeof SunIcon }[] = [
  { value: "light", label: "Jasny", icon: SunIcon },
  { value: "dark", label: "Ciemny", icon: MoonIcon },
  { value: "system", label: "Systemowy", icon: MonitorIcon },
]

export function SettingsDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const { theme, setTheme } = useTheme()

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Ustawienia</DialogTitle>
          <DialogDescription>Ustawienia stanowiska operatora.</DialogDescription>
        </DialogHeader>
        <section className="flex flex-col gap-2">
          <h3 id="theme-label" className="text-sm font-medium">
            Wygląd
          </h3>
          <ToggleGroup
            type="single"
            variant="outline"
            aria-labelledby="theme-label"
            value={theme}
            onValueChange={(v) => v && setTheme(v as Theme)}
            className="w-full"
          >
            {THEME_OPTIONS.map(({ value, label, icon: Icon }) => (
              <ToggleGroupItem key={value} value={value} className="h-16 flex-1 flex-col gap-1">
                <Icon className="size-5" aria-hidden="true" />
                <span className="text-xs">{label}</span>
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <p className="text-xs text-muted-foreground">
            „Systemowy” dopasowuje się do ustawień komputera. Wybór jest zapamiętany na tym stanowisku.
          </p>
        </section>
      </DialogContent>
    </Dialog>
  )
}
