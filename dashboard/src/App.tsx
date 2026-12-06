import * as React from "react"

import { DemoControls } from "@/components/demo-controls"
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
import { useCallSimulator } from "@/sim/use-call-simulator"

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
  // Flota: "Zwiększ obciążenie" (scena C) zajmuje wszystkie wolne karetki. Liczniki liczą się z tej listy.
  const [overloaded, setOverloaded] = React.useState(false)
  const units = React.useMemo(
    () =>
      overloaded
        ? UNITS.map((u) => (u.type === "karetka" && u.status === "wolna" ? { ...u, status: "wyslana" as const } : u))
        : UNITS,
    [overloaded],
  )
  // Rozmowy z symulatora (docelowo: zdarzenia z /ws). Nowe zgłoszenie od razu się zaznacza.
  const sim = useCallSimulator({
    units,
    firstId: Math.max(...INCIDENTS.map((i) => i.id)) + 1,
    onStart: setSelectedId,
  })
  // Pola operatora (overrides) nakładane na wersję AI: AI ich nie nadpisze.
  const incidents = React.useMemo(
    () => [...sim.calls, ...INCIDENTS].map((i) => ({ ...i, ...overrides[i.id] })),
    [sim.calls, overrides],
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
              <div className="flex items-center justify-between gap-4">
                <h1 className="text-2xl font-semibold">{TITLE[view]}</h1>
                <DemoControls
                  scenes={sim.scenes}
                  onCall={sim.start}
                  overloaded={overloaded}
                  onToggleLoad={() => setOverloaded((v) => !v)}
                />
              </div>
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
                    units={units}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                  />
                </div>
              )}
              {view === "kpi" && <KpiView incidents={incidents} units={units} />}
            </main>
            {showPanel && (
              <aside className="w-[440px] shrink-0 border-l">
                <IncidentPanel
                  key={selected.id} // nowy panel dla innego zgłoszenia: bez fałszywych podświetleń zmian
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
