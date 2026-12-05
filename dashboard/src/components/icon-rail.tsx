import * as React from "react"
import { BoxesIcon, LayoutDashboardIcon, MessageSquareIcon, Settings2Icon, UsersIcon } from "lucide-react"

import { SettingsDialog } from "@/components/settings-dialog"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

// Na razie działa tylko widok "Zgłoszenia"; reszta to miejsce na kolejne widoki.
const ITEMS = [
  { label: "Zgłoszenia", icon: LayoutDashboardIcon, active: true },
  { label: "Wolontariusze", icon: UsersIcon },
  { label: "Zasoby i jednostki", icon: BoxesIcon },
  { label: "SMS", icon: MessageSquareIcon },
]

function RailButton({
  label,
  icon: Icon,
  active,
  onClick,
}: {
  label: string
  icon: React.ComponentType<{ className?: string }>
  active?: boolean
  onClick?: () => void
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label={label}
          aria-current={active ? "page" : undefined}
          onClick={onClick}
          className={cn(
            "relative flex h-14 w-full items-center justify-center text-muted-foreground transition-colors hover:text-foreground",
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

export function IconRail() {
  const [settingsOpen, setSettingsOpen] = React.useState(false)

  return (
    <nav aria-label="Widoki" className="flex w-[72px] shrink-0 flex-col border-r py-4">
      <div className="flex flex-col gap-2">
        {ITEMS.map((item) => (
          <RailButton key={item.label} {...item} />
        ))}
      </div>
      <div className="mt-auto">
        <RailButton label="Ustawienia" icon={Settings2Icon} onClick={() => setSettingsOpen(true)} />
      </div>
      <SettingsDialog open={settingsOpen} onOpenChange={setSettingsOpen} />
    </nav>
  )
}
