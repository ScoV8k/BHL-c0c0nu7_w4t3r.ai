import { UNIT_STATUS_LABEL, UNIT_TYPE_LABEL, type Unit, type UnitType } from "@/data/incidents"
import { useFlash } from "@/lib/use-flash"
import { cn } from "@/lib/utils"

const PLURAL: Record<UnitType, string> = { karetka: "Karetki", straz: "Straż", policja: "Policja" }

function Chip({ type, units }: { type: UnitType; units: Unit[] }) {
  const all = units.filter((u) => u.type === type)
  const free = all.filter((u) => u.status === "wolna").length
  const flash = useFlash(free)
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs whitespace-nowrap",
        free === 0 && "border-red-300 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300",
        flash && "value-flash",
      )}
      title={`Wolne ${free} z ${all.length}
` + all.map((u) => `${u.id} ${UNIT_TYPE_LABEL[u.type]}: ${UNIT_STATUS_LABEL[u.status]}${u.incidentId ? ` (#${u.incidentId})` : ""}`).join("\n")}
    >
      {PLURAL[type]}
      <b className="tabular-nums">
        {free}/{all.length}
      </b>
    </span>
  )
}

// Liczniki wolnych jednostek (wolne / wszystkie). Po najechaniu: lista jednostek ze stanem.
export function UnitCounters({ units }: { units: Unit[] }) {
  return (
    <div className="flex items-center gap-1.5" aria-label="Wolne jednostki">
      {(["karetka", "straz", "policja"] as UnitType[]).map((t) => (
        <Chip key={t} type={t} units={units} />
      ))}
    </div>
  )
}
