import * as React from "react"
import { MapIcon, MapPinOffIcon } from "lucide-react"

import { IconRail } from "@/components/icon-rail"
import type { IncidentPatch } from "@/components/incident-details"
import { IncidentFiltersBar } from "@/components/incident-filters-bar"
import { IncidentMap } from "@/components/incident-map"
import { IncidentPanel } from "@/components/incident-panel"
import { IncidentTable } from "@/components/incident-table"
import { StatsBar } from "@/components/stats-bar"
import { ThemeProvider } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"
import { TooltipProvider } from "@/components/ui/tooltip"
import { INCIDENTS, UNITS } from "@/data/incidents"
import { applyFilters, DEFAULT_FILTERS, type IncidentFilters } from "@/lib/incident-filters"

export default function App() {
  // Wspólny stan zaznaczenia: wiersz w tabeli, pinezka na mapie i panel szczegółów czytają to samo.
  const [selectedId, setSelectedId] = React.useState<number | null>(INCIDENTS[0]?.id ?? null)
  // Decyzje operatora trzymane osobno od propozycji AI (docelowo: PATCH /incidents/{id}).
  const [overrides, setOverrides] = React.useState<Record<number, IncidentPatch>>({})
  const incidents = React.useMemo(
    () => INCIDENTS.map((i) => ({ ...i, ...overrides[i.id] })),
    [overrides],
  )
  const [showMap, setShowMap] = React.useState(false)
  // Filtry: jeden wynik dla tabeli i mapy.
  const [filters, setFilters] = React.useState<IncidentFilters>(DEFAULT_FILTERS)
  const visible = React.useMemo(
    () => applyFilters(incidents, filters, selectedId),
    [incidents, filters, selectedId],
  )
  const updateIncident = React.useCallback(
    (id: number, patch: IncidentPatch) =>
      setOverrides((prev) => ({ ...prev, [id]: { ...prev[id], ...patch } })),
    [],
  )
  const selected = incidents.find((i) => i.id === selectedId) ?? null

  return (
    <ThemeProvider>
      <TooltipProvider>
        <div className="h-svh bg-[#E9ECF1] p-4 dark:bg-neutral-950">
          <div className="flex h-full overflow-hidden rounded-2xl bg-background shadow-xl dark:ring-1 dark:ring-white/10">
            <IconRail />
            <main className="flex min-w-0 flex-1 flex-col gap-3 px-6 pt-5 pb-5">
              <div className="flex items-center justify-between gap-4">
                <h1 className="text-2xl font-semibold">Zgłoszenia</h1>
                <Button variant="outline" size="sm" onClick={() => setShowMap((v) => !v)}>
                  {showMap ? (
                    <>
                      <MapPinOffIcon /> Ukryj mapę
                    </>
                  ) : (
                    <>
                      <MapIcon /> Pokaż mapę
                    </>
                  )}
                </Button>
              </div>
              <StatsBar incidents={incidents} units={UNITS} />
              <IncidentFiltersBar
                filters={filters}
                onChange={setFilters}
                shown={visible.length}
                total={incidents.length}
              />
              <IncidentTable
                incidents={visible}
                selectedId={selectedId}
                onSelect={setSelectedId}
                onChange={updateIncident}
                compact={selected != null}
              />
              {showMap && (
                // isolate: z-indeksy Leaflet (400-1000) zostają wewnątrz mapy i nie przykrywają okien
                <div className="relative isolate h-[42%] shrink-0 overflow-hidden rounded-lg border">
                  <IncidentMap
                    incidents={visible}
                    units={UNITS}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                  />
                </div>
              )}
            </main>
            {selected && (
              <aside className="w-[440px] shrink-0 border-l">
                <IncidentPanel
                  incident={selected}
                  onChange={(patch) => updateIncident(selected.id, patch)}
                  onClose={() => setSelectedId(null)}
                />
              </aside>
            )}
          </div>
        </div>
      </TooltipProvider>
    </ThemeProvider>
  )
}
