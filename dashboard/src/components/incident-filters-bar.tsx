import { ChevronDownIcon, XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { PRIORITY_STYLE, STATUS_LABEL, type IncidentStatus, type Priority } from "@/data/incidents"
import {
  ALL_PRIORITIES,
  ALL_STATUSES,
  DEFAULT_FILTERS,
  isDefaultFilters,
  type IncidentFilters,
  type SortOrder,
  type TimeRange,
} from "@/lib/incident-filters"
import { cn } from "@/lib/utils"

const TIME_LABEL: Record<TimeRange, string> = {
  hour: "Ostatnia godzina",
  today: "Dziś",
  all: "Cały czas",
}

function FieldLabel({ children }: { children: React.ReactNode }) {
  return <span className="w-20 shrink-0 text-xs text-muted-foreground">{children}</span>
}

export function IncidentFiltersBar({
  filters,
  onChange,
}: {
  filters: IncidentFilters
  onChange: (f: IncidentFilters) => void
}) {
  const set = (patch: Partial<IncidentFilters>) => onChange({ ...filters, ...patch })

  const toggleStatus = (s: IncidentStatus, on: boolean) =>
    set({ statuses: on ? [...filters.statuses, s] : filters.statuses.filter((x) => x !== s) })

  const statusSummary =
    filters.statuses.length === ALL_STATUSES.length
      ? "Wszystkie"
      : filters.statuses.length === 0
        ? "Żaden"
        : filters.statuses.length === 1
          ? STATUS_LABEL[filters.statuses[0]]
          : `${filters.statuses.length} z ${ALL_STATUSES.length}`

  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-center gap-2">
        <FieldLabel>Sortuj</FieldLabel>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          value={filters.sort}
          onValueChange={(v) => v && set({ sort: v as SortOrder })}
          className="flex-1"
        >
          <ToggleGroupItem value="newest" className="flex-1">
            Najnowsze
          </ToggleGroupItem>
          <ToggleGroupItem value="priority" className="flex-1">
            Najważniejsze
          </ToggleGroupItem>
        </ToggleGroup>
      </div>

      <div className="flex items-center gap-2">
        <FieldLabel>Priorytet</FieldLabel>
        <ToggleGroup
          type="multiple"
          variant="outline"
          size="sm"
          value={filters.priorities}
          onValueChange={(v) => set({ priorities: v as Priority[] })}
          className="flex-1"
        >
          {ALL_PRIORITIES.map((p) => (
            <ToggleGroupItem
              key={p}
              value={p}
              aria-label={`${p}: ${PRIORITY_STYLE[p].label}`}
              className={cn(
                "flex-1 font-bold",
                filters.priorities.includes(p) && PRIORITY_STYLE[p].className,
              )}
            >
              {p}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      <div className="flex items-center gap-2">
        <FieldLabel>Status</FieldLabel>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" className="flex-1 justify-between font-normal">
              {statusSummary}
              <ChevronDownIcon className="text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-56">
            <DropdownMenuLabel>Pokaż statusy</DropdownMenuLabel>
            <DropdownMenuSeparator />
            {ALL_STATUSES.map((s) => (
              <DropdownMenuCheckboxItem
                key={s}
                checked={filters.statuses.includes(s)}
                onCheckedChange={(on) => toggleStatus(s, on === true)}
                onSelect={(e) => e.preventDefault()} // menu zostaje otwarte przy zaznaczaniu kilku
              >
                {STATUS_LABEL[s]}
              </DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <div className="flex items-center gap-2">
        <FieldLabel>Czas</FieldLabel>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          value={filters.time}
          onValueChange={(v) => v && set({ time: v as TimeRange })}
          className="flex-1"
        >
          {(Object.keys(TIME_LABEL) as TimeRange[]).map((t) => (
            <ToggleGroupItem key={t} value={t} className="flex-1 text-xs">
              {TIME_LABEL[t]}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>

      {!isDefaultFilters(filters) && (
        <Button
          variant="ghost"
          size="sm"
          className="self-end text-muted-foreground"
          onClick={() => onChange(DEFAULT_FILTERS)}
        >
          <XIcon /> Wyczyść filtry
        </Button>
      )}
    </div>
  )
}
