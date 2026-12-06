import * as React from "react"

import { IconRail, type View } from "@/components/icon-rail"
import type { IncidentPatch } from "@/components/incident-details"
import { IncidentFiltersBar } from "@/components/incident-filters-bar"
import { IncidentMap } from "@/components/incident-map"
import { IncidentPanel } from "@/components/incident-panel"
import { IncidentTable } from "@/components/incident-table"
import { KpiView } from "@/components/kpi-view"
import { ThemeProvider } from "@/components/theme-provider"
import { TooltipProvider } from "@/components/ui/tooltip"
import { INCIDENTS, UNITS } from "@/data/incidents"
import { applyFilters, DEFAULT_FILTERS, type IncidentFilters } from "@/lib/incident-filters"

const TITLE: Record<View, string> = {
  zgloszenia: "Zgłoszenia",
  mapa: "Mapa zgłoszeń",
  kpi: "Najważniejsze KPI",
}

export default function App() {
  const [view, setView] = React.useState<View>("zgloszenia")
  // Wspólny stan zaznaczenia: wiersz w tabeli, pinezka na mapie i panel szczegółów czytają to samo.
  const [selectedId, setSelectedId] = React.useState<number | null>(INCIDENTS[0]?.id ?? null)
  // Decyzje operatora trzymane osobno od propozycji AI (docelowo: PATCH /incidents/{id}).
  const [overrides, setOverrides] = React.useState<Record<number, IncidentPatch>>({})
  const incidents = React.useMemo(
    () => INCIDENTS.map((i) => ({ ...i, ...overrides[i.id] })),
    [overrides],
  )
  // Filtry: jeden wynik dla tabeli i mapy (zostają przy przełączaniu widoków).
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
  const showPanel = selected != null && view !== "kpi"

  return (
    <ThemeProvider>
      <TooltipProvider>
        <div className="h-svh bg-[#E9ECF1] p-4 dark:bg-neutral-950">
          <div className="flex h-full overflow-hidden rounded-2xl bg-background shadow-xl dark:ring-1 dark:ring-white/10">
            <IconRail view={view} onViewChange={setView} />
            <main className="flex min-w-0 flex-1 flex-col gap-4 px-6 pt-5 pb-5">
              <h1 className="text-2xl font-semibold">{TITLE[view]}</h1>
              {view !== "kpi" && (
                <IncidentFiltersBar
                  filters={filters}
                  onChange={setFilters}
                  shown={visible.length}
                  total={incidents.length}
                />
              )}
              {view === "zgloszenia" && (
                <IncidentTable
                  incidents={visible}
                  selectedId={selectedId}
                  onSelect={setSelectedId}
                  onChange={updateIncident}
                  compact={showPanel}
                />
              )}
              {view === "mapa" && (
                // isolate: z-indeksy Leaflet (400-1000) zostają wewnątrz mapy i nie przykrywają okien
                <div className="relative isolate min-h-0 flex-1 overflow-hidden rounded-lg border">
                  <IncidentMap
                    incidents={visible}
                    units={UNITS}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                  />
                </div>
              )}
              {view === "kpi" && <KpiView incidents={incidents} units={UNITS} />}
            </main>
            {showPanel && (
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
