// Stan wolontariuszy + kanał SMS. Jedno wejście: sendSms (ręcznie wpisany SMS albo skrypt planu B).
// Docelowo: POST /sms/inbound do backendu, a zmiany wracają przez /ws.
import * as React from "react"

import { ASSIGNMENT_LABEL, type AssignmentStatus, type Incident } from "@/data/incidents"
import { skillsText, VOLUNTEERS, type Sms, type Volunteer } from "@/data/volunteers"
import type { LogFn } from "@/lib/audit"
import { findVolunteer, handleSms, RESPONSE_TIMEOUT_MS } from "@/sms/handle-sms"

const REPLY_DELAY_MS = 700 // system odpowiada chwilę po SMS-ie
const time = () => new Date().toTimeString().slice(0, 8)
const stamp = () => Date.now()
const ACTIVE_ASSIGNMENT: AssignmentStatus[] = ["powiadomiony", "zgoda", "w_toku"]

export function useVolunteers({
  incidentsRef,
  updateIncident,
  log,
}: {
  incidentsRef: React.RefObject<Incident[]>
  updateIncident: (id: number, patch: Partial<Incident>) => void
  log: LogFn
}) {
  const [volunteers, setVolunteers] = React.useState<Volunteer[]>(VOLUNTEERS)
  // Ref aktualizowany od razu przy zmianie, żeby kolejne SMS-y (np. ze skryptu) widziały świeży stan.
  const ref = React.useRef(volunteers)
  const nextId = React.useRef(VOLUNTEERS.length + 1)
  const timers = React.useRef<number[]>([])
  React.useEffect(() => () => timers.current.forEach(clearTimeout), [])

  const commit = (fn: (prev: Volunteer[]) => Volunteer[]) => {
    ref.current = fn(ref.current)
    setVolunteers(ref.current)
  }
  const append = (id: number, msg: Sms, patch: Partial<Volunteer> = {}) =>
    commit((prev) => prev.map((v) => (v.id === id ? { ...v, ...patch, sms: [...v.sms, msg] } : v)))
  const later = (ms: number, fn: () => void) => timers.current.push(window.setTimeout(fn, ms))
  const replyLater = (id: number, texts: string[]) =>
    texts.forEach((text, k) =>
      timers.current.push(
        window.setTimeout(() => append(id, { from: "system", text, at: time() }), REPLY_DELAY_MS * (k + 1)),
      ),
    )

  // SMS od wolontariusza (volunteerId = null: nieznany numer). Zwraca id nadawcy (nowe po START) i odpowiedzi.
  const sendSms = (volunteerId: number | null, text: string) => {
    const v = volunteerId == null ? null : (ref.current.find((x) => x.id === volunteerId) ?? null)
    const res = handleSms(text, v, incidentsRef.current ?? [])
    const incoming: Sms = { from: "wolontariusz", text: text.trim(), at: time() }
    let id = v?.id ?? null

    if (res.create) {
      id = nextId.current++
      const suffix = String(400 + id).slice(-3)
      const draft: Volunteer = {
        id,
        name: `Wolontariusz ${suffix}`, // SMS nie podaje imienia; profil ma numer
        phone: `+48 613 *** ${suffix}`,
        status: "oczekuje", // register_volunteer: profil od razu po START
        consent: false,
        skills: [],
        availability: null,
        maxKm: null,
        limits: null,
        district: null,
        notes: null,
        trustLevel: 1, // nowy z SMS-a: niskie zaufanie (docs/DECISIONS.md)
        tasksDone: 0,
        lat: null,
        lon: null,
        sms: [incoming],
        regStep: 0,
      }
      commit((prev) => [draft, ...prev])
    } else if (id != null) {
      append(id, incoming, res.volunteer)
    }
    res.incidents?.forEach(({ id: incidentId, patch }) => {
      updateIncident(incidentId, patch)
      const mine = patch.volunteers?.find((a) => a.volunteer === v!.name)
      const effect = patch.status === "zakonczone" ? "zgłoszenie zamknięte" : patch.problem ? "zgłoszenie wraca do operatora" : mine ? ASSIGNMENT_LABEL[mine.status].toLowerCase() : ""
      log(incidentId, "wolontariusz", v!.name, "handle_sms_reply", `SMS „${text.trim()}” → ${effect}`)
      // NIE albo STOP w trakcie zadania → kolejny kandydat (po chwili, gdy stan zgłoszenia się odświeży).
      // PROBLEM też daje "przerwany", ale wstrzymuje wolontariuszy: decyzja należy do operatora.
      const dropped = mine?.status === "odmowa" || (mine?.status === "przerwany" && !patch.problem)
      if (dropped) later(1200, () => notify(incidentId))
    })
    if (id != null) replyLater(id, res.replies)
    return { id, replies: res.replies }
  }

  // Koniec rozmowy w scenariuszu z wolontariuszami: dobór i SMS z propozycją (notify_volunteers).
  const notify = (incidentId: number) => {
    const incident = incidentsRef.current?.find((i) => i.id === incidentId)
    if (!incident || incident.scenario.value === 4 || incident.volunteersPaused) return
    if (incident.status === "zakonczone" || incident.status === "anulowane") return
    const hit = findVolunteer(incident, ref.current, incidentsRef.current ?? [])
    if (!hit) {
      updateIncident(incident.id, { noCandidates: true })
      log(incident.id, "ai", "Agent", "notify_volunteers", "Brak wolnego wolontariusza w zasięgu → decyzja operatora")
      return
    }
    const { v, km } = hit
    updateIncident(incident.id, {
      noCandidates: false,
      volunteers: [
        ...incident.volunteers,
        { volunteer: v.name, skills: v.skills, distanceKm: Math.round(km * 10) / 10, status: "powiadomiony", notifiedAt: stamp() },
      ],
    })
    log(incident.id, "ai", "Agent", "notify_volunteers", `Propozycja SMS → ${v.name} (${km.toFixed(1)} km, ${skillsText(v.skills)})`)
    // Brak odpowiedzi w limicie: oznacz i powiadom kolejnego.
    later(RESPONSE_TIMEOUT_MS, () => {
      const now = incidentsRef.current?.find((i) => i.id === incident.id)
      const a = now?.volunteers.find((x) => x.volunteer === v.name)
      if (!now || a?.status !== "powiadomiony") return
      updateIncident(now.id, {
        volunteers: now.volunteers.map((x) => (x.volunteer === v.name ? { ...x, status: "brak_odpowiedzi" } : x)),
      })
      append(v.id, { from: "system", text: `Minął czas na odpowiedź, zadanie #${now.id} przekazaliśmy dalej.`, at: time() })
      log(now.id, "system", "System", "assignment_timeout", `${v.name}: brak odpowiedzi w 3 min → kolejny kandydat`)
      later(1200, () => notify(now.id))
    })
    append(v.id, {
      from: "system",
      text: `Zadanie w pobliżu (${km.toFixed(1)} km), zgłoszenie #${incident.id}: ${incident.short}. ${incident.address}. Odpisz TAK lub NIE.`,
      at: time(),
    })
  }

  // Operator zamknął lub anulował zgłoszenie: aktywni wolontariusze dostają SMS i ich przydział jest przerwany.
  // Stabilna funkcja (tylko refy i stabilne zależności), żeby można jej było użyć w useCallback w App.
  const releaseVolunteers = React.useCallback(
    (incidentId: number, status: "zakonczone" | "anulowane") => {
      const incident = incidentsRef.current?.find((i) => i.id === incidentId)
      if (!incident) return
      const active = incident.volunteers.filter((a) => ACTIVE_ASSIGNMENT.includes(a.status))
      if (active.length === 0) return
      updateIncident(incidentId, {
        volunteers: incident.volunteers.map((a) =>
          ACTIVE_ASSIGNMENT.includes(a.status) ? { ...a, status: "przerwany" as const } : a,
        ),
      })
      const text =
        status === "zakonczone"
          ? `Zgłoszenie #${incidentId} zostało zamknięte przez operatora. Nie musisz już jechać, dziękujemy!`
          : `Zgłoszenie #${incidentId} zostało anulowane. Nie musisz już jechać, dziękujemy!`
      const names = active.map((a) => a.volunteer)
      ref.current = ref.current.map((v) =>
        names.includes(v.name) ? { ...v, sms: [...v.sms, { from: "system" as const, text, at: time() }] } : v,
      )
      setVolunteers(ref.current)
      log(incidentId, "system", "System", "notify_volunteers", `SMS o ${status === "zakonczone" ? "zamknięciu" : "anulowaniu"} → ${names.join(", ")}`)
    },
    [incidentsRef, updateIncident, log],
  )

  return { volunteers, sendSms, notify, releaseVolunteers }
}
