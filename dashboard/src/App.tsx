import * as React from "react"

import { IconRail } from "@/components/icon-rail"
import type { IncidentPatch } from "@/components/incident-card"
import { IncidentList } from "@/components/incident-list"
import { IncidentMap } from "@/components/incident-map"
import { ThemeProvider } from "@/components/theme-provider"
import { TopBar } from "@/components/top-bar"
import { TooltipProvider } from "@/components/ui/tooltip"
import { INCIDENTS } from "@/data/incidents"

export default function App() {
  // Wspólny stan zaznaczenia: karta na liście i pinezka na mapie czytają i zmieniają to samo.
  const [selectedId, setSelectedId] = React.useState<number | null>(INCIDENTS[0]?.id ?? null)
  // Decyzje operatora trzymane osobno od propozycji AI (docelowo: POST do API).
  const [overrides, setOverrides] = React.useState<Record<number, IncidentPatch>>({})

  const incidents = React.useMemo(
    () => INCIDENTS.map((i) => ({ ...i, ...overrides[i.id] })),
    [overrides],
  )
  const pendingCount = incidents.filter((i) => i.status === "pending").length

  const updateIncident = (id: number, patch: IncidentPatch) =>
    setOverrides((prev) => ({ ...prev, [id]: { ...prev[id], ...patch } }))

  return (
    <ThemeProvider>
      <TooltipProvider>
        <div className="h-svh bg-[#E9ECF1] p-4 dark:bg-neutral-950">
          <div className="flex h-full flex-col overflow-hidden rounded-2xl bg-background shadow-xl dark:ring-1 dark:ring-white/10">
            <TopBar pendingCount={pendingCount} />
            <div className="flex min-h-0 flex-1">
              <IconRail />
              <aside className="w-[460px] shrink-0 border-r">
                <IncidentList
                  incidents={incidents}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                  onChange={updateIncident}
                />
              </aside>
              {/* isolate: z-indeksy Leaflet (400-1000) zostają wewnątrz mapy i nie przykrywają okien dialogowych */}
              <main className="relative isolate min-w-0 flex-1">
                <IncidentMap incidents={incidents} selectedId={selectedId} onSelect={setSelectedId} />
              </main>
            </div>
          </div>
        </div>
      </TooltipProvider>
    </ThemeProvider>
  )
}
