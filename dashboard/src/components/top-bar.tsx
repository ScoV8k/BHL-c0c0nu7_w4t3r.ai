import { BellIcon, MapPinIcon, SirenIcon, WifiOffIcon } from "lucide-react"

export function TopBar({ pendingCount }: { pendingCount: number }) {
  return (
    <header className="flex h-16 shrink-0 items-center border-b">
      <div className="flex w-[72px] shrink-0 items-center justify-center">
        <span className="flex size-10 items-center justify-center rounded-xl bg-red-600 text-white">
          <SirenIcon className="size-5" aria-hidden="true" />
        </span>
      </div>
      <div className="flex flex-1 flex-wrap items-center gap-x-6 gap-y-1 px-6">
        <div className="flex flex-col">
          <span className="text-sm font-semibold">c0c0nu7_w4t3r.ai</span>
          <span className="text-xs text-muted-foreground">Stanowisko operatora · dane przykładowe</span>
        </div>
        <div className="ml-auto flex items-center gap-6">
          <span className="flex items-center gap-2 text-sm">
            <span className="relative">
              <BellIcon className="size-5 text-muted-foreground" aria-hidden="true" />
              {pendingCount > 0 && (
                <span className="absolute -top-0.5 -right-0.5 size-2 rounded-full bg-orange-500" />
              )}
            </span>
            <span>
              <b>{pendingCount}</b> <span className="text-muted-foreground">do zatwierdzenia</span>
            </span>
          </span>
          <span className="flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs text-muted-foreground">
            <WifiOffIcon className="size-3.5" aria-hidden="true" /> Tryb offline
          </span>
          <span className="flex items-center gap-3 rounded-lg border px-3 py-1.5">
            <MapPinIcon className="size-4 text-muted-foreground" aria-hidden="true" />
            <span className="flex flex-col leading-tight">
              <span className="text-sm font-semibold">Warszawa</span>
              <span className="text-xs text-muted-foreground">Powódź</span>
            </span>
          </span>
        </div>
      </div>
    </header>
  )
}
