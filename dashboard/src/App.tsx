import * as React from "react"
import { MessageSquarePlusIcon, PlayIcon, SearchIcon } from "lucide-react"

import { DemoControls } from "@/components/demo-controls"
import { IconRail, type View } from "@/components/icon-rail"
import type { IncidentPatch } from "@/components/incident-details"
import { IncidentFiltersBar } from "@/components/incident-filters-bar"
import { IncidentMap } from "@/components/incident-map"
import { IncidentPanel } from "@/components/incident-panel"
import { MapLegend } from "@/components/map-legend"
import { IncidentTable } from "@/components/incident-table"
import { ThemeProvider } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { VolunteerPanel } from "@/components/volunteer-panel"
import { VolunteerTable } from "@/components/volunteer-table"
import { tasksByVolunteer } from "@/lib/volunteer-tasks"
import { useRegistrationScript } from "@/sim/use-registration-simulator"
import { useVolunteers } from "@/sms/use-volunteers"
import { NewNumberPanel } from "@/components/new-number-panel"
import { TooltipProvider } from "@/components/ui/tooltip"
import { INCIDENTS, UNITS } from "@/data/incidents"
import { applyFilters, DEFAULT_FILTERS, type IncidentFilters } from "@/lib/incident-filters"
import { useCallSimulator } from "@/sim/use-call-simulator"

const TITLE: Record<View, string> = {
  zgloszenia: "Zgłoszenia",
  mapa: "Mapa zgłoszeń",
  wolontariusze: "Wolontariusze",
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
    onEnd: (id) => vol.notify(id),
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
  // Najświeższe zgłoszenia dla obsługi SMS (wywoływanej z zegarów i zdarzeń, poza renderem).
  const incidentsRef = React.useRef(incidents)
  React.useEffect(() => {
    incidentsRef.current = incidents
  }, [incidents])

  // Wolontariusze i kanał SMS: wpisywane ręcznie albo ze skryptu (plan B), te same reguły.
  // "new" = panel nowego numeru (jeszcze bez profilu).
  const [selectedVolunteerId, setSelectedVolunteerId] = React.useState<number | "new" | null>(null)
  const vol = useVolunteers({ incidentsRef, updateIncident })
  const volunteers = vol.volunteers
  const playRegistration = useRegistrationScript((id, text) => {
    const r = vol.sendSms(id, text)
    if (id == null && r.id != null) setSelectedVolunteerId(r.id)
    return r.id
  })
  const tasks = React.useMemo(() => tasksByVolunteer(incidents), [incidents])
  const [volunteerQuery, setVolunteerQuery] = React.useState("")
  const visibleVolunteers = React.useMemo(() => {
    const q = volunteerQuery.trim().toLocaleLowerCase("pl")
    if (!q) return volunteers
    return volunteers.filter((v) =>
      [v.name, v.district ?? "", v.skills.join(" ")].join(" ").toLocaleLowerCase("pl").includes(q),
    )
  }, [volunteers, volunteerQuery])
  const selectedVolunteer = volunteers.find((v) => v.id === selectedVolunteerId) ?? null

  const showPanel =
    view === "wolontariusze" ? selectedVolunteer != null || selectedVolunteerId === "new" : selected != null

  return (
    <ThemeProvider>
      <TooltipProvider>
        <div className="h-svh bg-[#E9ECF1] p-4 dark:bg-neutral-950">
          <div className="flex h-full overflow-hidden rounded-2xl bg-background shadow-xl dark:ring-1 dark:ring-white/10">
            <IconRail view={view} onViewChange={setView} />
            <main className="flex min-w-0 flex-1 flex-col gap-4 px-6 pt-5 pb-5">
              <div className="flex items-center justify-between gap-4">
                <h1 className="text-2xl font-semibold">{TITLE[view]}</h1>
                {view === "wolontariusze" ? (
                  <div className="flex items-center gap-2">
                    <Button size="sm" onClick={() => setSelectedVolunteerId("new")}>
                      <MessageSquarePlusIcon /> SMS z nowego numeru
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={playRegistration}
                      title="Plan B: odtwarza gotową rejestrację (te same reguły co ręczne SMS-y)"
                    >
                      <PlayIcon /> Odtwórz rejestrację
                    </Button>
                  </div>
                ) : (
                  <DemoControls
                    scenes={sim.scenes}
                    onCall={sim.start}
                    overloaded={overloaded}
                    onToggleLoad={() => setOverloaded((v) => !v)}
                  />
                )}
              </div>
              {view === "wolontariusze" ? (
                <div className="flex items-center gap-2">
                  <div className="relative w-64">
                    <SearchIcon
                      className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
                      aria-hidden="true"
                    />
                    <Input
                      value={volunteerQuery}
                      onChange={(e) => setVolunteerQuery(e.target.value)}
                      placeholder="Szukaj: imię, rejon, umiejętność"
                      aria-label="Szukaj wolontariuszy"
                      className="h-8 pl-8"
                    />
                  </div>
                  <span className="ml-auto text-xs whitespace-nowrap text-muted-foreground tabular-nums">
                    {visibleVolunteers.length} z {volunteers.length} wolontariuszy
                  </span>
                </div>
              ) : (
                <IncidentFiltersBar
                  filters={filters}
                  onChange={setFilters}
                  shown={visible.length}
                  total={incidents.length}
                />
              )}
              {view === "wolontariusze" && (
                <VolunteerTable
                  volunteers={visibleVolunteers}
                  tasks={tasks}
                  selectedId={typeof selectedVolunteerId === "number" ? selectedVolunteerId : null}
                  onSelect={setSelectedVolunteerId}
                  compact={showPanel}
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
                    volunteers={volunteers}
                    busyVolunteers={new Set(tasks.keys())}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                  />
                  <MapLegend />
                </div>
              )}
            </main>
            {showPanel && view === "wolontariusze" && selectedVolunteerId === "new" && (
              <aside className="w-[440px] shrink-0 border-l">
                <NewNumberPanel
                  onSend={(text) => vol.sendSms(null, text)}
                  onRegistered={setSelectedVolunteerId}
                  onClose={() => setSelectedVolunteerId(null)}
                />
              </aside>
            )}
            {showPanel && view === "wolontariusze" && selectedVolunteer && (
              <aside className="w-[440px] shrink-0 border-l">
                <VolunteerPanel
                  key={selectedVolunteer.id}
                  v={selectedVolunteer}
                  task={tasks.get(selectedVolunteer.name)}
                  onSend={(text) => vol.sendSms(selectedVolunteer.id, text)}
                  onClose={() => setSelectedVolunteerId(null)}
                />
              </aside>
            )}
            {showPanel && view !== "wolontariusze" && selected && (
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
