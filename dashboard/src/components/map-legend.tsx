import * as React from "react"
import { ChevronDownIcon, MapIcon } from "lucide-react"

import { PRIORITY_STYLE, type Priority } from "@/data/incidents"

// Legenda mapy: kształt mówi, CO to jest (pinezka, kwadrat, kółko), kolor mówi, w jakim jest stanie.
function Item({ swatch, label }: { swatch: React.ReactNode; label: string }) {
  return (
    <li className="flex items-center gap-2">
      {swatch}
      <span>{label}</span>
    </li>
  )
}

const square = (color: string) => <span className="size-3 rounded-[3px]" style={{ background: color }} />
const circle = (color: string) => <span className="size-3 rounded-full" style={{ background: color }} />

export function MapLegend() {
  // Zwinięta zostaje sam przycisk, żeby nie zasłaniała mapy. Stan pamiętany po odświeżeniu.
  const [open, setOpen] = React.useState(() => localStorage.getItem("map-legend") !== "closed")
  const toggle = () =>
    setOpen((o) => {
      localStorage.setItem("map-legend", o ? "closed" : "open")
      return !o
    })

  if (!open) {
    return (
      <button
        type="button"
        onClick={toggle}
        aria-expanded={false}
        className="absolute bottom-3 left-3 z-[500] inline-flex items-center gap-1.5 rounded-lg border bg-background/90 px-3 py-1.5 text-xs font-medium shadow-sm backdrop-blur hover:bg-muted"
      >
        <MapIcon className="size-3.5" aria-hidden="true" /> Legenda
      </button>
    )
  }

  return (
    <div className="absolute bottom-3 left-3 z-[500] rounded-lg border bg-background/90 px-3 py-2 text-xs shadow-sm backdrop-blur">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={true}
        className="-mx-1 mb-1.5 flex w-[calc(100%+0.5rem)] items-center justify-between rounded px-1 font-medium hover:bg-muted"
      >
        Legenda
        <ChevronDownIcon className="size-3.5 text-muted-foreground" aria-hidden="true" />
      </button>
      <div className="flex gap-5">
        <ul className="flex flex-col gap-1">
          {/* Kolor pinezki = priorytet; na etykiecie też jest P1–P4, więc nie trzeba rozróżniać barw. */}
          {(Object.keys(PRIORITY_STYLE) as Priority[]).map((p) => (
            <Item key={p} swatch={circle(PRIORITY_STYLE[p].color)} label={`Zgłoszenie ${p}: ${PRIORITY_STYLE[p].label.toLowerCase()}`} />
          ))}
        </ul>
        <ul className="flex flex-col gap-1">
          <Item swatch={square("#15803d")} label="Jednostka wolna" />
          <Item swatch={square("#1d4ed8")} label="Jednostka w drodze" />
          <Item swatch={square("#7c3aed")} label="Jednostka na miejscu" />
          <Item swatch={square("#64748b")} label="Jednostka wraca" />
        </ul>
        <ul className="flex flex-col gap-1">
          <Item swatch={circle("#0f766e")} label="Wolontariusz wolny" />
          <Item swatch={circle("#b45309")} label="Wolontariusz z zadaniem" />
          <Item swatch={circle("#6b7280")} label="Wolontariusz oczekuje" />
        </ul>
      </div>
      <p className="mt-1 text-[10px] text-muted-foreground">K karetka · S straż · P policja · W wolontariusz</p>
    </div>
  )
}
