import * as React from "react"
import { LoaderIcon, MessageSquarePlusIcon, PlayIcon, SearchIcon } from "lucide-react"

import { DemoControls } from "@/components/demo-controls"
import { IconRail, type View } from "@/components/icon-rail"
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
import { skillsText } from "@/data/volunteers"
import { NewNumberPanel } from "@/components/new-number-panel"
import { TooltipProvider } from "@/components/ui/tooltip"
import { INCIDENTS, UNIT_TYPE_LABEL, type Incident } from "@/data/incidents"
import { byOperator } from "@/lib/fields"
import { UnitCounters } from "@/components/unit-counters"
import { describePatch, type AuditEntry, type LogFn } from "@/lib/audit"
import { applyOverrides, mergePatch, type IncidentPatch } from "@/lib/overrides"
import { useFleet } from "@/sim/use-fleet"
import { useBackend } from "@/api/use-backend"
import { actions } from "@/api/actions"
import { useMicCall, useWhisperHealth } from "@/audio/use-mic-call"
import { ApiError } from "@/api/client"
import { useApiCalls } from "@/api/use-api-calls"
import { describeJob, useSimJobs } from "@/api/use-sim-jobs"
import { NewCallPanel } from "@/components/new-call-panel"
import { DataModeBadge } from "@/components/data-mode-badge"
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
  // Flota jednostek: liczniki, wysyłka, zwalnianie (docelowo: /resources).
  const fleet = useFleet()
  // Źródło danych: baza przez API, a gdy API nie działa, dane demo w przeglądarce.
  const backend = useBackend()
  const live = backend.mode === "api"
  const units = live ? backend.units : fleet.units
  const refresh = backend.refresh
  // Komunikat o błędzie zapisu (np. 409 nieaktualna wersja, 403 brak zgody), znika sam.
  const [notice, setNotice] = React.useState<string | null>(null)
  // Scena C w trybie bazy: backend zajmuje wolne karetki, potem przeliczamy otwarte zgłoszenia (luka w pomocy).
  const [liveLoad, setLiveLoad] = React.useState(false)
  const toggleLiveLoad = async () => {
    try {
      await actions.load(liveLoad ? "reset" : "increase")
      setLiveLoad(!liveLoad)
      const open = backend.incidents.filter((i) => !i.awaitingAi && !["zakonczone", "anulowane"].includes(i.status))
      await Promise.all(open.map((i) => actions.reevaluate(i.id)))
      await refresh()
    } catch (e) {
      setNotice(`Nie zmieniono obciążenia: ${e instanceof Error ? e.message : String(e)}`)
    }
  }
  React.useEffect(() => {
    if (!notice) return
    const t = window.setTimeout(() => setNotice(null), 6000)
    return () => window.clearTimeout(t)
  }, [notice])
  const [newCall, setNewCall] = React.useState(false)
  // Numer "nowego telefonu" w symulatorze SMS (tryb bazy): losowy, żeby nie trafić w istniejący profil.
  const [newPhone] = React.useState(() => `+48 513 ${String(Math.floor(Math.random() * 1e6)).padStart(6, "0")}`)
  // Dziennik audytowy: każde wywołanie narzędzia (agent, reguły, operator, SMS) per zgłoszenie.
  const [audit, setAudit] = React.useState<Record<number, AuditEntry[]>>({})
  const log = React.useCallback<LogFn>((id, actor, who, tool, text) => {
    const at = new Date().toTimeString().slice(0, 8)
    setAudit((prev) => ({ ...prev, [id]: [...(prev[id] ?? []), { at, actor, who, tool, text }] }))
  }, [])
  // Rozmowy z symulatora (docelowo: zdarzenia z /ws). Nowe zgłoszenie od razu się zaznacza.
  const sim = useCallSimulator({
    units,
    firstId: Math.max(...INCIDENTS.map((i) => i.id)) + 1,
    onStart: setSelectedId,
    onEnd: (id) => vol.notify(id),
    log,
  })
  // Rozmowy w trybie bazy: zapis przez /ingest/transcript i /evaluate.
  const apiCalls = useApiCalls({
    onStart: (id) => {
      setNewCall(false)
      setSelectedId(id)
      void refresh()
    },
    onError: (m) => setNotice(`Zapis rozmowy nie powiódł się: ${m}`),
  })
  // Rozmowa z mikrofonu: Whisper na żywo, etykiety z potoku AI (ai.worker), reguły z backendu.
  const mic = useMicCall({
    onIncident: (id) => {
      setNewCall(false)
      setSelectedId(id)
      void refresh()
    },
    onError: (m) => setNotice(m),
  })
  const whisper = useWhisperHealth(live && newCall)
  const micLive = mic.state === "recording" || mic.pending > 0
  const micControls = { level: mic.level, pending: mic.pending, onStop: mic.stop }
  // Pola operatora (overrides) nakładane na wersję AI: AI ich nie nadpisze.
  const incidents = React.useMemo(
    () =>
      live
        ? // baza: zapisy idą przez API; lokalnie tylko rozmowy w toku i potwierdzenie PROBLEM
          backend.incidents.map((i) => ({
            ...i,
            ...(overrides[i.id]?.problem !== undefined && { problem: overrides[i.id].problem }),
            ...(i.id in apiCalls.active && { callActive: true, manual: apiCalls.active[i.id] }),
            ...(i.id === mic.incidentId && micLive && { callActive: true, manual: false }),
          }))
        : [...sim.calls, ...INCIDENTS].map((i) => applyOverrides(i, overrides[i.id], units)),
    [sim.calls, overrides, units, live, backend.incidents, apiCalls.active, mic.incidentId, micLive],
  )
  // Filtry: jeden wynik dla tabeli i mapy (zostają przy przełączaniu widoków).
  const [filters, setFilters] = React.useState<IncidentFilters>(DEFAULT_FILTERS)
  const visible = React.useMemo(
    () => applyFilters(incidents, filters, selectedId),
    [incidents, filters, selectedId],
  )
  const updateIncident = React.useCallback(
    (id: number, patch: IncidentPatch) =>
      setOverrides((prev) => ({ ...prev, [id]: mergePatch(prev[id], patch) })),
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
  // Rejestracja zaczęta w panelu "Nowy numer": po START zostaje ten sam widok telefonu (bez numeru i statusu w nagłówku).
  const [smsFlowId, setSmsFlowId] = React.useState<number | null>(null)
  const vol = useVolunteers({ incidentsRef, updateIncident, log })

  // Zmiana z panelu operatora: zapis + dziennik; zamknięcie lub anulowanie zwalnia jednostki.
  const release = fleet.release
  const releaseVolunteers = vol.releaseVolunteers
  // Tryb bazy: jedna zmiana operatora = jedno wywołanie API (audyt zapisuje backend).
  const changeInApi = React.useCallback(
    async (id: number, patch: IncidentPatch) => {
      const i = incidentsRef.current.find((x) => x.id === id)
      if (!i) return
      try {
        if (patch.priority) await actions.patchField(i, "priority", patch.priority.value)
        else if (patch.kind) await actions.patchField(i, "kind", patch.kind.value)
        else if (patch.scenario) await actions.patchField(i, "scenario", patch.scenario.value)
        else if (patch.labels) {
          const [axis, l] = Object.entries(patch.labels)[0]
          await actions.patchField(i, `labels.${axis}`, l!.value)
          await actions.reevaluate(id) // reguły liczy backend; pól ustawionych przez operatora nie rusza
        } else if (patch.status === "anulowane") await actions.cancel(id, patch.cancelReason ?? "")
        else if (patch.status === "zakonczone") await actions.close(id)
        else if (patch.volunteersPaused !== undefined) await actions.pause(id, patch.volunteersPaused)
        else return updateIncident(id, patch) // np. potwierdzenie PROBLEM: tylko w interfejsie
        await refresh()
      } catch (e) {
        setNotice(
          e instanceof ApiError && e.status === 409
            ? `#${id}: ktoś zmienił to zgłoszenie w międzyczasie. Pokazuję aktualną wersję, zmień jeszcze raz.`
            : `Nie zapisano (#${id}): ${e instanceof Error ? e.message : String(e)}`,
        )
        await refresh()
      }
    },
    [updateIncident, refresh],
  )
  const changeByOperator = React.useCallback(
    (id: number, patch: IncidentPatch) => {
      if (live) return void changeInApi(id, patch)
      updateIncident(id, patch)
      describePatch(patch).forEach(([tool, text]) => log(id, "operator", "Operator", tool, text))
      if (patch.status === "zakonczone" || patch.status === "anulowane") {
        release(id)
        releaseVolunteers(id, patch.status) // wolontariusze w drodze dostają SMS, że nie muszą jechać
      }
    },
    [updateIncident, log, release, releaseVolunteers, live, changeInApi],
  )
  // Operator zatwierdza ocenę AI: priorytet, rodzaj i scenariusz zapisane jako jego decyzja (AI ich już nie zmieni).
  const confirmAssessment = React.useCallback(
    async (i: Incident) => {
      const fields = (["priority", "kind", "scenario"] as const).filter((f) => i[f].source !== "operator")
      if (!live) return changeByOperator(i.id, Object.fromEntries(fields.map((f) => [f, byOperator(i[f].value)])) as IncidentPatch)
      try {
        let version = i.version ?? 0
        for (const f of fields) version = (await actions.patchOperator(i.id, version, f, i[f].value)).version
      } catch (e) {
        setNotice(`Nie zatwierdzono (#${i.id}): ${e instanceof Error ? e.message : String(e)}`)
      }
      await refresh()
    },
    [live, changeByOperator, refresh],
  )
  // Wysyłka jednostek: operator zatwierdza propozycję (akcja groźna = zgoda człowieka).
  const dispatchUnits = (i: Incident) => {
    const picks = fleet.suggest(i, units).filter((p) => p.unit)
    if (live) {
      actions
        .dispatch(i.id, picks.map((p) => p.unit!.dbId!))
        .then(() => refresh())
        .catch((e) => setNotice(`Wysyłka nie powiodła się: ${e.message}`))
      return
    }
    const ids = picks.map((p) => p.unit!.id)
    fleet.dispatch(ids, i.id)
    updateIncident(i.id, { unitsApproved: true, status: "przydzielone" })
    log(
      i.id,
      "operator",
      "Operator",
      "dispatch_units",
      `Zatwierdzono wysłanie: ${picks.map((p) => `${p.unit!.id} (${UNIT_TYPE_LABEL[p.type].toLowerCase()}, ${p.km} km)`).join(", ")}`,
    )
  }
  const volunteers = live ? backend.volunteers : vol.volunteers
  // Demo workflow w backendzie: nagranie -> Whisper -> AI -> reguły; rozmowa SMS z wolontariuszem (mock).
  const [audioFiles, setAudioFiles] = React.useState<string[]>([])
  React.useEffect(() => {
    if (!live) return
    actions
      .audioFiles()
      .then((r) => setAudioFiles(r.files))
      .catch(() => setAudioFiles([]))
  }, [live])
  const simJobs = useSimJobs({
    refresh,
    onIncident: (id) => {
      setNewCall(false)
      setView((v) => (v === "wolontariusze" ? "zgloszenia" : v))
      setSelectedId(id)
    },
    onVolunteer: setSelectedVolunteerId,
    onError: setNotice,
  })
  const playRegistration = useRegistrationScript((id, text) => {
    const r = vol.sendSms(id, text)
    if (id == null && r.id != null) setSelectedVolunteerId(r.id)
    return r.id
  })
  const tasks = React.useMemo(() => tasksByVolunteer(incidents), [incidents])
  const busyVolunteers = React.useMemo(() => new Set(tasks.keys()), [tasks])
  const [volunteerQuery, setVolunteerQuery] = React.useState("")
  const visibleVolunteers = React.useMemo(() => {
    const q = volunteerQuery.trim().toLocaleLowerCase("pl")
    if (!q) return volunteers
    return volunteers.filter((v) =>
      [v.name, v.district ?? "", skillsText(v.skills)].join(" ").toLocaleLowerCase("pl").includes(q),
    )
  }, [volunteers, volunteerQuery])
  const selectedVolunteer = volunteers.find((v) => v.id === selectedVolunteerId) ?? null

  const showPanel =
    view === "wolontariusze" ? selectedVolunteer != null || selectedVolunteerId === "new" : selected != null || newCall

  // Esc zamyka panel z prawej. Listy i okna Radix same obsługują Esc (wtedy defaultPrevented),
  // a w polu tekstowym Esc nie zamyka panelu, żeby nie zgubić wpisywanego tekstu.
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return
      if (view === "wolontariusze") setSelectedVolunteerId(null)
      else setSelectedId(null)
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [view])

  return (
    <ThemeProvider>
      <TooltipProvider>
        <div className="h-svh bg-[#E9ECF1] p-4 dark:bg-neutral-950">
          <div className="flex h-full overflow-hidden rounded-2xl bg-background shadow-xl dark:ring-1 dark:ring-white/10">
            <IconRail view={view} onViewChange={setView} />
            <main className="flex min-w-0 flex-1 flex-col gap-4 px-6 pt-5 pb-5">
              {/* flex-wrap: na wąskim ekranie przyciski schodzą pod tytuł zamiast przykrywać liczniki */}
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <div className="flex min-w-0 items-center gap-4">
                  <h1 className="text-2xl font-semibold whitespace-nowrap">{TITLE[view]}</h1>
                  <DataModeBadge mode={backend.mode} error={backend.error} />
                  {view !== "wolontariusze" && <UnitCounters units={units} />}
                </div>
                {view === "wolontariusze" ? (
                  <div className="flex items-center gap-2">
                    <Button size="sm" onClick={() => setSelectedVolunteerId("new")}>
                      <MessageSquarePlusIcon /> SMS z nowego numeru
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={live ? simJobs.startVolunteer : playRegistration}
                      disabled={live && simJobs.running}
                      title={
                        live
                          ? "Przykładowa rozmowa SMS (mock): START, zgoda, quiz, profil, potem zadanie: powiadomienie, TAK, KONIEC (komendy obsługuje backend)"
                          : "Plan B: odtwarza gotową rejestrację (te same reguły co ręczne SMS-y)"
                      }
                    >
                      {live && simJobs.running ? <LoaderIcon className="animate-spin" /> : <PlayIcon />}{" "}
                      {live ? "Rozmowa z wolontariuszem" : "Odtwórz rejestrację"}
                    </Button>
                  </div>
                ) : (
                  <DemoControls
                    scenes={sim.scenes}
                    onCall={live ? apiCalls.start : sim.start}
                    onManualCall={() => {
                      if (!live) return sim.startManual()
                      setView("zgloszenia")
                      setNewCall(true)
                    }}
                    overloaded={live ? liveLoad : fleet.overloaded}
                    onToggleLoad={live ? toggleLiveLoad : () => fleet.setOverloaded((v) => !v)}
                    audioFiles={audioFiles}
                    onRecordedCall={live ? simJobs.startCall : undefined}
                    busy={simJobs.running}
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
                  onChange={changeByOperator}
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
                    busyVolunteers={busyVolunteers}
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
                  onSend={async (text) => {
                    if (!live) return vol.sendSms(null, text)
                    // baza: SMS z nowego numeru; po START backend zakłada profil "oczekuje"
                    await actions.sms(newPhone, text).catch((e) => setNotice(`SMS: ${e.message}`))
                    const snap = await refresh()
                    const v = snap?.volunteers.find((x) => x.phone === newPhone)
                    return v
                      ? { id: v.id, replies: [] }
                      : { id: null, replies: ["Numer niezarejestrowany: SMS niczego nie zmienia (wyślij START)."] }
                  }}
                  onRegistered={(id) => {
                    setSmsFlowId(id)
                    setSelectedVolunteerId(id)
                  }}
                  onClose={() => setSelectedVolunteerId(null)}
                />
              </aside>
            )}
            {showPanel && view === "wolontariusze" && selectedVolunteer && (
              <aside className="w-[440px] shrink-0 border-l">
                <VolunteerPanel
                  key={selectedVolunteer.id}
                  v={selectedVolunteer}
                  title={smsFlowId === selectedVolunteer.id ? "Nowy numer" : undefined}
                  onSend={(text) =>
                    live
                      ? void actions.sms(selectedVolunteer.phone, text).then(() => refresh()).catch((e) => setNotice(`SMS: ${e.message}`))
                      : vol.sendSms(selectedVolunteer.id, text)
                  }
                  onClose={() => setSelectedVolunteerId(null)}
                />
              </aside>
            )}
            {showPanel && view !== "wolontariusze" && newCall && (
              <aside className="w-[440px] shrink-0 border-l">
                <NewCallPanel
                  onFirst={(text) => apiCalls.startManual(text)}
                  onClose={() => setNewCall(false)}
                  mic={micControls}
                  micState={mic.state}
                  onRecord={mic.start}
                  whisper={whisper}
                />
              </aside>
            )}
            {showPanel && view !== "wolontariusze" && !newCall && selected && (
              <aside className="w-[440px] shrink-0 border-l">
                <IncidentPanel
                  key={selected.id} // nowy panel dla innego zgłoszenia: bez fałszywych podświetleń zmian
                  incident={selected}
                  onChange={(patch) => changeByOperator(selected.id, patch)}
                  units={units.filter((u) => u.incidentId === selected.id)}
                  suggestion={fleet.suggest(selected, units)}
                  onDispatch={() => dispatchUnits(selected)}
                  audit={[...(live ? (backend.audit[selected.id] ?? []) : []), ...(audit[selected.id] ?? [])]}
                  onNotifyNext={() =>
                    live
                      ? actions.notify(selected.id).then(() => refresh()).catch((e) => setNotice(`Powiadomienie: ${e.message}`))
                      : vol.notify(selected.id)
                  }
                  onSay={(text) => (live ? apiCalls.say(selected.id, text) : sim.say(selected.id, text))}
                  onHangUp={() => {
                    if (!live) return sim.hangUp(selected.id)
                    // rozmowa wpisywana ręcznie: koniec rozmowy = ocena przez modele (backend albo ai.worker)
                    if (apiCalls.active[selected.id]) void simJobs.startAnalyze(selected.id)
                    apiCalls.hangUp(selected.id)
                  }}
                  mic={selected.id === mic.incidentId && mic.state === "recording" ? micControls : undefined}
                  onConfirm={() => void confirmAssessment(selected)}
                  onClose={() => setSelectedId(null)}
                />
              </aside>
            )}
          </div>
          {simJobs.job && (
            // Postęp symulacji w backendzie (Whisper, AI, reguły / SMS-y wolontariusza).
            <div
              role="status"
              className="fixed bottom-6 left-24 z-50 flex max-w-md items-center gap-2 rounded-lg bg-neutral-900 px-4 py-2 text-sm text-white shadow-lg dark:bg-neutral-100 dark:text-neutral-900"
            >
              {simJobs.running && <LoaderIcon className="size-4 shrink-0 animate-spin" aria-hidden="true" />}
              {describeJob(simJobs.job)}
            </div>
          )}
          {notice && (
            // Błąd zapisu w API (np. 409, 403, 422): krótki komunikat, bez okna dialogowego.
            <div
              role="alert"
              className="fixed bottom-6 left-1/2 z-50 max-w-lg -translate-x-1/2 rounded-lg bg-red-700 px-4 py-2 text-sm text-white shadow-lg"
            >
              {notice}
            </div>
          )}
        </div>
      </TooltipProvider>
    </ThemeProvider>
  )
}
