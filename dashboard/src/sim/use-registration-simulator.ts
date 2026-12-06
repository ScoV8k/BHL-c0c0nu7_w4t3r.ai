import * as React from "react"

// Plan B na prezentację: odtwarza SMS-y nowego wolontariusza. Przechodzą przez TE SAME reguły
// co SMS-y wpisane ręcznie (sendSms), więc wynik jest identyczny.
const SCRIPT = [
  "START",
  "TAK",
  "A",
  "A",
  "B",
  "C",
  "B D",
  "A",
  "Jestem pielęgniarką, mieszkam na Bielanach. W aucie mam składany wózek, mogę zawieźć starszą osobę.",
]
const EVERY_MS = 2600

export function useRegistrationScript(sendSms: (volunteerId: number | null, text: string) => number | null) {
  const timers = React.useRef<number[]>([])
  React.useEffect(() => () => timers.current.forEach(clearTimeout), [])

  return () => {
    const id = sendSms(null, SCRIPT[0]) // START z nowego numeru zakłada profil (oczekuje)
    if (id == null) return
    SCRIPT.slice(1).forEach((text, i) => {
      timers.current.push(window.setTimeout(() => sendSms(id, text), (i + 1) * EVERY_MS))
    })
  }
}
