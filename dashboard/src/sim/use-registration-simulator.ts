import * as React from "react"

import type { Volunteer } from "@/data/volunteers"
import { NEW_VOLUNTEER, REGISTRATION } from "@/sim/registration"

const REPLY_MS = 1200 // system odpowiada po SMS-ie wolontariusza
const ANSWER_MS = 2200 // wolontariusz odpisuje po pytaniu
const time = () => new Date().toTimeString().slice(0, 8)

// Odtwarza rozmowę SMS rejestracji; po podłączeniu backendu te zmiany przyjdą przez /ws.
export function useRegistrationSimulator({ firstId, onStart }: { firstId: number; onStart: (id: number) => void }) {
  const [registered, setRegistered] = React.useState<Volunteer[]>([])
  const nextId = React.useRef(firstId)
  const timers = React.useRef<number[]>([])
  React.useEffect(() => () => timers.current.forEach(clearTimeout), [])

  const start = () => {
    const id = nextId.current++
    const n = id - firstId
    const draft: Volunteer = {
      id,
      name: n === 0 ? NEW_VOLUNTEER.name : `${NEW_VOLUNTEER.name} (${n + 1})`,
      phone: NEW_VOLUNTEER.phone,
      status: "szkic", // register_volunteer: szkic profilu od razu po START
      consent: false,
      skills: [],
      availability: null,
      maxKm: null,
      limits: null,
      district: null,
      notes: null,
      trust: "niski", // nowy z SMS-a: niskie zaufanie, rośnie z wykonanymi zadaniami
      tasksDone: 0,
      lat: null,
      lon: null,
      sms: [],
      registering: true,
    }
    setRegistered((prev) => [draft, ...prev])
    onStart(id)

    let t = 300
    REGISTRATION.forEach((step, i) => {
      if (i > 0) t += step.from === "system" ? REPLY_MS : ANSWER_MS
      timers.current.push(
        window.setTimeout(
          () =>
            setRegistered((prev) =>
              prev.map((v) =>
                v.id === id
                  ? { ...v, ...step.patch?.(v), sms: [...v.sms, { from: step.from, text: step.text, at: time() }] }
                  : v,
              ),
            ),
          t,
        ),
      )
    })
  }

  return { registered, start }
}
