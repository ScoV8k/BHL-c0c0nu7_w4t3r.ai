// Stan wolontariuszy + kanał SMS. Jedno wejście: sendSms (ręcznie wpisany SMS albo skrypt planu B).
// Docelowo: POST /sms/inbound do backendu, a zmiany wracają przez /ws.
import * as React from "react"

import type { Incident } from "@/data/incidents"
import { VOLUNTEERS, type Sms, type Volunteer } from "@/data/volunteers"
import { findVolunteer, handleSms } from "@/sms/handle-sms"

const REPLY_DELAY_MS = 700 // system odpowiada chwilę po SMS-ie
const time = () => new Date().toTimeString().slice(0, 8)

export function useVolunteers({
  incidentsRef,
  updateIncident,
}: {
  incidentsRef: React.RefObject<Incident[]>
  updateIncident: (id: number, patch: Partial<Incident>) => void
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
        status: "szkic", // register_volunteer: szkic od razu po START
        consent: false,
        skills: [],
        availability: null,
        maxKm: null,
        limits: null,
        district: null,
        notes: null,
        trust: "niski", // nowy z SMS-a: niskie zaufanie (docs/DECISIONS.md)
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
    res.incidents?.forEach(({ id: incidentId, patch }) => updateIncident(incidentId, patch))
    if (id != null) replyLater(id, res.replies)
    return { id, replies: res.replies }
  }

  // Koniec rozmowy w scenariuszu z wolontariuszami: dobór i SMS z propozycją (notify_volunteers).
  const notify = (incidentId: number) => {
    const incident = incidentsRef.current?.find((i) => i.id === incidentId)
    if (!incident || incident.scenario.value === 4 || incident.volunteersPaused) return
    const hit = findVolunteer(incident, ref.current, incidentsRef.current ?? [])
    if (!hit) return
    const { v, km } = hit
    updateIncident(incident.id, {
      volunteers: [
        ...incident.volunteers,
        { volunteer: v.name, skills: v.skills, distanceKm: Math.round(km * 10) / 10, status: "powiadomiony" },
      ],
    })
    append(v.id, {
      from: "system",
      text: `Zadanie w pobliżu (${km.toFixed(1)} km), zgłoszenie #${incident.id}: ${incident.short}. ${incident.address}. Odpisz TAK lub NIE.`,
      at: time(),
    })
  }

  return { volunteers, sendSms, notify }
}
