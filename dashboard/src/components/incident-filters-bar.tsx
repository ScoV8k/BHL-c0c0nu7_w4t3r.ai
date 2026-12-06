import { ChevronDownIcon, XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { PRIORITY_STYLE, STATUS_LABEL } from "@/data/incidents"
import {
  ALL_PRIORITIES,
  ALL_STATUSES,
  DEFAULT_FILTERS,
  isDefaultFilters,
  type IncidentFilters,
  type SortOrder,
} from "@/lib/incident-filters"

const SORT_LABEL: Record<SortOrder, string> = {
  newest: "Najnowsze",
  priority: "Najważniejsze",
}

function toggle<T>(list: T[], value: T, on: boolean) {
  return on ? [...list, value] : list.filter((x) => x !== value)
}

// Krótki przycisk: sama nazwa + licznik zaznaczonych, gdy filtr coś ukrywa. Nic się nie ucina.
function FilterButton({ label, count }: { label: string; count?: number }) {
  return (
    <DropdownMenuTrigger asChild>
      <Button variant="outline" size="sm" className="gap-1 font-normal">
        {label}
        {count != null && (
          <span className="rounded-full bg-primary px-1.5 text-[10px] font-semibold text-primary-foreground tabular-nums">
            {count}
          </span>
        )}
        <ChevronDownIcon className="text-muted-foreground" />
      </Button>
    </DropdownMenuTrigger>
  )
}

export function IncidentFiltersBar({
  filters,
  onChange,
}: {
  filters: IncidentFilters
  onChange: (f: IncidentFilters) => void
}) {
  const set = (patch: Partial<IncidentFilters>) => onChange({ ...filters, ...patch })

  return (
    <div className="flex items-center gap-2">
        <DropdownMenu>
          <FilterButton label="Kolejność" />
          <DropdownMenuContent align="start" className="w-48">
            <DropdownMenuLabel>Kolejność</DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuRadioGroup
              value={filters.sort}
              onValueChange={(v) => set({ sort: v as SortOrder })}
            >
              {(Object.keys(SORT_LABEL) as SortOrder[]).map((s) => (
                <DropdownMenuRadioItem key={s} value={s}>
                  {SORT_LABEL[s]}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <FilterButton
            label="Priorytet"
            count={filters.priorities.length < ALL_PRIORITIES.length ? filters.priorities.length : undefined}
          />
          <DropdownMenuContent align="start" className="w-56">
            <DropdownMenuLabel>Pokaż priorytety</DropdownMenuLabel>
            <DropdownMenuSeparator />
            {ALL_PRIORITIES.map((p) => (
              <DropdownMenuCheckboxItem
                key={p}
                checked={filters.priorities.includes(p)}
                onCheckedChange={(on) => set({ priorities: toggle(filters.priorities, p, on === true) })}
                onSelect={(e) => e.preventDefault()} // menu zostaje otwarte przy zaznaczaniu kilku
              >
                <span
                  aria-hidden="true"
                  className="size-2.5 rounded-full"
                  style={{ backgroundColor: PRIORITY_STYLE[p].color }}
                />
                <span className="font-semibold">{p}</span>
                <span className="text-muted-foreground">{PRIORITY_STYLE[p].label}</span>
              </DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <FilterButton
            label="Status"
            count={filters.statuses.length < ALL_STATUSES.length ? filters.statuses.length : undefined}
          />
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel>Pokaż statusy</DropdownMenuLabel>
            <DropdownMenuSeparator />
            {ALL_STATUSES.map((s) => (
              <DropdownMenuCheckboxItem
                key={s}
                checked={filters.statuses.includes(s)}
                onCheckedChange={(on) => set({ statuses: toggle(filters.statuses, s, on === true) })}
                onSelect={(e) => e.preventDefault()}
              >
                {STATUS_LABEL[s]}
              </DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

      {!isDefaultFilters(filters) && (
        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto shrink-0 text-muted-foreground"
          onClick={() => onChange(DEFAULT_FILTERS)}
          aria-label="Wyczyść filtry"
          title="Wyczyść filtry"
        >
          <XIcon />
        </Button>
      )}
    </div>
  )
}
