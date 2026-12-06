import { ChevronDownIcon, SearchIcon, XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { KIND_LABEL, PRIORITY_STYLE, SCENARIO_LABEL, STATUS_LABEL } from "@/data/incidents"
import {
  ALL_KINDS,
  ALL_PRIORITIES,
  ALL_SCENARIOS,
  ALL_STATUSES,
  DEFAULT_FILTERS,
  isDefaultFilters,
  type IncidentFilters,
} from "@/lib/incident-filters"

function toggle<T>(list: T[], value: T, on: boolean) {
  return on ? [...list, value] : list.filter((x) => x !== value)
}

// Lista rozwijana z polami wyboru; na przycisku nazwa + liczba zaznaczonych opcji.
function MultiFilter<T extends string | number>({
  label,
  heading,
  options,
  selected,
  render,
  onChange,
}: {
  label: string
  heading: string
  options: T[]
  selected: T[]
  render: (v: T) => React.ReactNode
  onChange: (v: T[]) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="gap-1 font-normal">
          {label}
          <span className="rounded-full bg-primary px-1.5 text-[10px] font-semibold text-primary-foreground tabular-nums">
            {selected.length}
          </span>
          <ChevronDownIcon className="text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-60">
        <DropdownMenuLabel>{heading}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {options.map((o) => (
          <DropdownMenuCheckboxItem
            key={String(o)}
            checked={selected.includes(o)}
            onCheckedChange={(on) => onChange(toggle(selected, o, on === true))}
            onSelect={(e) => e.preventDefault()} // menu zostaje otwarte przy zaznaczaniu kilku
          >
            {render(o)}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function IncidentFiltersBar({
  filters,
  onChange,
  shown,
  total,
}: {
  filters: IncidentFilters
  onChange: (f: IncidentFilters) => void
  shown: number
  total: number
}) {
  const set = (patch: Partial<IncidentFilters>) => onChange({ ...filters, ...patch })

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative w-64">
        <SearchIcon
          className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden="true"
        />
        <Input
          value={filters.query}
          onChange={(e) => set({ query: e.target.value })}
          placeholder="Szukaj: adres, opis, numer"
          aria-label="Szukaj zgłoszeń"
          className="h-8 pl-8"
        />
      </div>
      <MultiFilter
        label="Priorytet"
        heading="Pokaż priorytety"
        options={ALL_PRIORITIES}
        selected={filters.priorities}
        onChange={(priorities) => set({ priorities })}
        render={(p) => (
          <>
            <span
              aria-hidden="true"
              className="size-2.5 rounded-full"
              style={{ backgroundColor: PRIORITY_STYLE[p].color }}
            />
            <span className="font-semibold">{p}</span>
            <span className="text-muted-foreground">{PRIORITY_STYLE[p].label}</span>
          </>
        )}
      />
      <MultiFilter
        label="Status"
        heading="Pokaż statusy"
        options={ALL_STATUSES}
        selected={filters.statuses}
        onChange={(statuses) => set({ statuses })}
        render={(s) => STATUS_LABEL[s]}
      />
      <MultiFilter
        label="Rodzaj"
        heading="Pokaż rodzaje zdarzeń"
        options={ALL_KINDS}
        selected={filters.kinds}
        onChange={(kinds) => set({ kinds })}
        render={(k) => KIND_LABEL[k]}
      />
      <MultiFilter
        label="Scenariusz"
        heading="Pokaż scenariusze"
        options={ALL_SCENARIOS}
        selected={filters.scenarios}
        onChange={(scenarios) => set({ scenarios })}
        render={(s) => `${s}. ${SCENARIO_LABEL[s]}`}
      />
      {!isDefaultFilters(filters) && (
        <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => onChange(DEFAULT_FILTERS)}>
          <XIcon /> Wyczyść
        </Button>
      )}
      <span className="ml-auto text-xs whitespace-nowrap text-muted-foreground tabular-nums">
        {shown} z {total} zgłoszeń
      </span>
    </div>
  )
}
