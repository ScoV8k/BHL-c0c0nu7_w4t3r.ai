import * as React from "react"
import {
  BoxesIcon,
  ChartColumnIcon,
  MapIcon,
  TableIcon,
  MessageSquareIcon,
  Settings2Icon,
  SirenIcon,
  UsersIcon,
} from "lucide-react"

import { SettingsDialog } from "@/components/settings-dialog"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

export type View = "zgloszenia" | "mapa" | "kpi"

const VIEWS: { view: View; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { view: "zgloszenia", label: "Zgłoszenia", icon: TableIcon },
  { view: "mapa", label: "Mapa", icon: MapIcon },
  { view: "kpi", label: "Najważniejsze KPI", icon: ChartColumnIcon },
]
// Miejsce na kolejne widoki (jeszcze nie działają).
const LATER = [
  { label: "Wolontariusze (wkrótce)", icon: UsersIcon },
  { label: "Zasoby i jednostki (wkrótce)", icon: BoxesIcon },
  { label: "SMS (wkrótce)", icon: MessageSquareIcon },
]

function RailButton({
  label,
  icon: Icon,
  active,
  disabled,
  onClick,
}: {
  label: string
  icon: React.ComponentType<{ className?: string }>
  active?: boolean
  disabled?: boolean
  onClick?: () => void
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label={label}
          aria-current={active ? "page" : undefined}
          onClick={disabled ? undefined : onClick}
          aria-disabled={disabled || undefined}
          className={cn(
            "relative flex h-14 w-full items-center justify-center text-muted-foreground transition-colors hover:text-foreground",
            disabled && "cursor-default opacity-40 hover:text-muted-foreground",
            active && "bg-red-50 text-red-700 dark:bg-red-950/40 dark:text-red-400 before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-red-600",
          )}
        >
          <Icon className="size-5" />
        </button>
      </TooltipTrigger>
      <TooltipContent side="right">{label}</TooltipContent>
    </Tooltip>
  )
}

export function IconRail({ view, onViewChange }: { view: View; onViewChange: (v: View) => void }) {
  const [settingsOpen, setSettingsOpen] = React.useState(false)

  return (
    <nav aria-label="Widoki" className="flex w-[72px] shrink-0 flex-col border-r py-4">
      <div className="mb-4 flex justify-center">
        <span
          className="flex size-10 items-center justify-center rounded-xl bg-red-600 text-white"
          title="c0c0nu7_w4t3r.ai"
        >
          <SirenIcon className="size-5" aria-hidden="true" />
        </span>
      </div>
      <div className="flex flex-col gap-2">
        {VIEWS.map((v) => (
          <RailButton
            key={v.view}
            label={v.label}
            icon={v.icon}
            active={view === v.view}
            onClick={() => onViewChange(v.view)}
          />
        ))}
        <div className="mx-4 my-1 border-t" />
        {LATER.map((item) => (
          <RailButton key={item.label} {...item} disabled />
        ))}
      </div>
      <div className="mt-auto">
        <RailButton label="Ustawienia" icon={Settings2Icon} onClick={() => setSettingsOpen(true)} />
      </div>
      <SettingsDialog open={settingsOpen} onOpenChange={setSettingsOpen} />
    </nav>
  )
}
