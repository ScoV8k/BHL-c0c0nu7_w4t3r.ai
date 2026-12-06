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
  return (
    <div className="pointer-events-auto absolute bottom-3 left-3 z-[500] rounded-lg border bg-background/90 px-3 py-2 text-xs shadow-sm backdrop-blur">
      <div className="flex gap-5">
        <ul className="flex flex-col gap-1">
          <Item swatch={<span className="rounded border-2 border-red-700 bg-white px-1 text-[9px] font-bold text-red-700">#</span>} label="Zgłoszenie (kolor = priorytet)" />
          <Item swatch={square("#15803d")} label="Jednostka wolna" />
          <Item swatch={square("#1d4ed8")} label="Jednostka w drodze" />
          <Item swatch={square("#7c3aed")} label="Jednostka na miejscu" />
          <Item swatch={square("#64748b")} label="Jednostka wraca" />
        </ul>
        <ul className="flex flex-col gap-1">
          <Item swatch={circle("#0f766e")} label="Wolontariusz wolny" />
          <Item swatch={circle("#b45309")} label="Wolontariusz z zadaniem" />
          <Item swatch={circle("#9ca3af")} label="Wolontariusz oczekuje" />
        </ul>
      </div>
      <p className="mt-1 text-[10px] text-muted-foreground">K karetka · S straż · P policja · W wolontariusz</p>
    </div>
  )
}
