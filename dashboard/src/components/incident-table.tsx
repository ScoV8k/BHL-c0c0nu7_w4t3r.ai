import * as React from "react"
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table"
import { ArrowDownIcon, ArrowUpDownIcon, ArrowUpIcon } from "lucide-react"

import type { IncidentPatch } from "@/lib/overrides"
import { PriorityBadge } from "@/components/priority-badge"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import {
  CONFIDENCE_REVIEW_THRESHOLD,
  KIND_LABEL,
  SCENARIO_LABEL,
  SCENARIO_SHORT,
  STATUS_LABEL,
  type Field,
  type Incident,
} from "@/data/incidents"
import { ALL_KINDS, ALL_PRIORITIES, ALL_SCENARIOS, ALL_STATUSES } from "@/lib/incident-filters"
import { LiveDot } from "@/components/live-dot"
import { byOperator } from "@/lib/fields"
import { cn } from "@/lib/utils"
import { AwaitingAi } from "@/components/awaiting-ai"

// Dane przykładowe mają tylko godzinę "HH:MM". Po podłączeniu backendu: prawdziwy znacznik czasu.
const minutes = (time: string) => {
  const [h, m] = time.split(":").map(Number)
  return h * 60 + m
}
const gapMinutes = (i: Incident) =>
  i.gap && i.gap.windowMin != null ? i.gap.etaMin - i.gap.windowMin : null
const reviewCount = (i: Incident) =>
  Object.values(i.labels).filter((l) => l.confidence < CONFIDENCE_REVIEW_THRESHOLD).length
const isFinished = (i: Incident) => i.status === "zakonczone" || i.status === "anulowane"

// Niebieska kropka: wartość ustawił operator (AI jej nie nadpisze).
function OperatorDot({ field }: { field: Field<unknown> }) {
  if (field.source !== "operator") return null
  return (
    <span
      className="size-1.5 shrink-0 rounded-full bg-blue-600 dark:bg-blue-400"
      role="img"
      title={`Zmienione przez operatora, ${field.at}`}
      aria-label="zmienione przez operatora"
    />
  )
}

// Edycja w komórce: klik nie zaznacza wiersza (stopPropagation), zmiana idzie z autorem "operator".
function CellSelect<T extends string | number>({
  field,
  options,
  render,
  renderValue = render,
  disabled,
  onChange,
  label,
  className,
}: {
  field: Field<T>
  options: T[]
  render: (v: T) => React.ReactNode
  renderValue?: (v: T) => React.ReactNode
  disabled: boolean
  onChange: (v: T) => void
  label: string
  className?: string
}) {
  return (
    // Klik w komórkę zaznacza też wiersz (zdarzenie idzie dalej do wiersza), więc panel pokazuje edytowane zgłoszenie.
    <div className="flex items-center gap-1.5">
      <Select
        value={String(field.value)}
        onValueChange={(v) => onChange(options.find((o) => String(o) === v)!)}
        disabled={disabled}
      >
        <SelectTrigger
          size="sm"
          aria-label={label}
          className={cn(
            "h-7 border-transparent bg-transparent px-1.5 shadow-none hover:border-input dark:bg-transparent",
            className,
          )}
        >
          <SelectValue>{renderValue(field.value)}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={String(o)} value={String(o)}>
              {render(o)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <OperatorDot field={field} />
    </div>
  )
}

function SortHeader({
  label,
  sorted,
  onClick,
}: {
  label: string
  sorted: false | "asc" | "desc"
  onClick?: (e: unknown) => void
}) {
  const Icon = sorted === "asc" ? ArrowUpIcon : sorted === "desc" ? ArrowDownIcon : ArrowUpDownIcon
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground",
        sorted && "text-foreground",
      )}
    >
      {label}
      <Icon className={cn("size-3.5", !sorted && "opacity-40")} aria-hidden="true" />
    </button>
  )
}

export function IncidentTable({
  incidents,
  selectedId,
  onSelect,
  onChange,
  compact,
}: {
  compact: boolean // obok otwartego panelu szczegółów: mniej kolumn, żeby nic się nie ucinało
  incidents: Incident[]
  selectedId: number | null
  onSelect: (id: number | null) => void
  onChange: (id: number, patch: IncidentPatch) => void
}) {
  // Domyślnie: najnowsze na górze.
  const [sorting, setSorting] = React.useState<SortingState>([{ id: "time", desc: true }])
  const rowRefs = React.useRef(new Map<number, HTMLTableRowElement>())

  // Po kliknięciu pinezki na mapie przewiń tabelę do wiersza.
  React.useEffect(() => {
    if (selectedId == null) return
    rowRefs.current.get(selectedId)?.scrollIntoView({ block: "nearest", behavior: "smooth" })
  }, [selectedId])

  const columns = React.useMemo<ColumnDef<Incident>[]>(
    () => [
      {
        id: "id",
        header: "#",
        accessorFn: (i) => i.id,
        cell: ({ row }) => (
          <span className="inline-flex items-center gap-1.5 font-semibold whitespace-nowrap tabular-nums">
            #{row.original.id}
            {row.original.callActive && <LiveDot />}
          </span>
        ),
      },
      {
        id: "time",
        header: "Czas",
        accessorFn: (i) => minutes(i.time),
        cell: ({ row }) => <span className="tabular-nums">{row.original.time}</span>,
      },
      {
        id: "priority",
        header: "Priorytet",
        accessorFn: (i) => ALL_PRIORITIES.indexOf(i.priority.value),
        cell: ({ row }) =>
          row.original.awaitingAi && row.original.priority.source !== "operator" ? (
            <span className="text-muted-foreground" title="Czeka na ocenę AI">—</span>
          ) : (
          <CellSelect
            label="Priorytet"
            field={row.original.priority}
            options={ALL_PRIORITIES}
            disabled={isFinished(row.original)}
            render={(p) => <PriorityBadge priority={p} />}
            onChange={(p) => onChange(row.original.id, { priority: byOperator(p) })}
          />
          ),
      },
      {
        id: "status",
        header: "Status",
        accessorFn: (i) => ALL_STATUSES.indexOf(i.status),
        cell: ({ row }) => (
          // PROBLEM pod statusem: kolumna nie poszerza się (wiersz i tak ma dwie linie)
          <span className="inline-flex flex-col items-start gap-0.5 whitespace-nowrap">
            {STATUS_LABEL[row.original.status]}
            {row.original.problem && (
              <span
                className="rounded bg-red-600 px-1.5 text-[10px] leading-4 font-bold text-white"
                title={row.original.problem}
              >
                PROBLEM
              </span>
            )}
          </span>
        ),
      },
      {
        id: "incident",
        header: "Zgłoszenie",
        enableSorting: false,
        cell: ({ row }) => (
          // Stała maks. szerokość: dłuższy tekst ucina się wielokropkiem (pełny w panelu), tabela się nie rozjeżdża.
          <div className={cn("flex min-w-0 flex-col", compact ? "w-52" : "w-72")} title={`${row.original.short}
${row.original.address}`}>
            <span className="truncate font-medium">{row.original.short}</span>
            <span className="truncate text-xs text-muted-foreground">{row.original.address}</span>
          </div>
        ),
      },
      {
        id: "kind",
        header: "Rodzaj",
        accessorFn: (i) => KIND_LABEL[i.kind.value],
        cell: ({ row }) => (
          <CellSelect
            label="Rodzaj zdarzenia"
            field={row.original.kind}
            options={ALL_KINDS}
            disabled={isFinished(row.original)}
            render={(k) => KIND_LABEL[k]}
            onChange={(k) => onChange(row.original.id, { kind: byOperator(k) })}
          />
        ),
      },
      {
        id: "scenario",
        header: "Scenariusz",
        accessorFn: (i) => i.scenario.value,
        cell: ({ row }) =>
          row.original.awaitingAi && row.original.scenario.source !== "operator" ? (
            <AwaitingAi />
          ) : (
          <CellSelect
            label="Scenariusz"
            field={row.original.scenario}
            options={ALL_SCENARIOS}
            disabled={isFinished(row.original)}
            render={(s) => `${s}. ${SCENARIO_LABEL[s]}`}
            renderValue={(s) => `${s}. ${SCENARIO_SHORT[s]}`}
            onChange={(s) => onChange(row.original.id, { scenario: byOperator(s) })}
          />
          ),
      },
      {
        id: "gap",
        header: "Luka",
        meta: { title: "Luka w pomocy: o ile minut służby przyjadą po oknie krytycznym" },
        accessorFn: (i) => gapMinutes(i) ?? -Infinity,
        cell: ({ row }) => {
          const gap = gapMinutes(row.original)
          if (gap == null) return <span className="text-muted-foreground">—</span>
          return gap > 0 ? (
            <span className="font-semibold whitespace-nowrap text-red-700 tabular-nums dark:text-red-400">
              {gap} min
            </span>
          ) : (
            <span className="whitespace-nowrap text-green-700 dark:text-green-400">zdążą</span>
          )
        },
      },
      {
        id: "review",
        header: "Sprawdź",
        meta: { title: "Etykiety basal-omni z niską pewnością, do sprawdzenia przez operatora" },
        accessorFn: reviewCount,
        cell: ({ row }) => {
          const n = row.original.awaitingAi ? 0 : reviewCount(row.original)
          if (n === 0) return <span className="text-muted-foreground">—</span>
          return (
            <span
              className="rounded bg-amber-100 px-1.5 py-0.5 text-xs font-medium whitespace-nowrap text-amber-900 dark:bg-amber-950 dark:text-amber-300"
              title={`Etykiety z pewnością poniżej ${CONFIDENCE_REVIEW_THRESHOLD * 100}%`}
            >
              {n} {n === 1 ? "etykieta" : n < 5 ? "etykiety" : "etykiet"}
            </span>
          )
        },
      },
      {
        id: "volunteers",
        header: "Wolontariusze",
        accessorFn: (i) => i.volunteers.length,
        cell: ({ row }) => {
          const v = row.original.volunteers
          if (v.length === 0) return <span className="text-muted-foreground">—</span>
          const agreed = v.filter((a) => ["zgoda", "w_toku", "zakonczony"].includes(a.status)).length
          return (
            <span className="whitespace-nowrap tabular-nums">
              {agreed}/{v.length} <span className="text-muted-foreground">zgoda</span>
              {row.original.volunteersPaused && (
                <span className="ml-1 text-amber-700 dark:text-amber-400">· wstrzymane</span>
              )}
            </span>
          )
        },
      },
    ],
    [onChange, compact],
  )

  const table = useReactTable({
    data: incidents,
    columns,
    // W trybie compact chowamy kolumny, które i tak są w panelu szczegółów.
    state: { sorting, columnVisibility: { kind: !compact, volunteers: !compact } },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getRowId: (i) => String(i.id),
    isMultiSortEvent: () => false, // klik w nagłówek: sortuj tylko po tej kolumnie
  })

  return (
    // Własny kontener przewijania, żeby nagłówek tabeli był przyklejony u góry (sticky).
    <div className="min-h-0 flex-1 overflow-auto rounded-lg border">
      <table className="w-full caption-bottom text-sm">
        <TableHeader className="sticky top-0 z-10 bg-muted/80 backdrop-blur">
          {table.getHeaderGroups().map((hg) => (
            <TableRow key={hg.id} className="hover:bg-transparent">
              {hg.headers.map((h) => (
                <TableHead
                  key={h.id}
                  aria-sort={h.column.getIsSorted() === "asc" ? "ascending" : h.column.getIsSorted() === "desc" ? "descending" : undefined}
                  className="h-9 text-xs text-muted-foreground"
                  title={(h.column.columnDef.meta as { title?: string } | undefined)?.title}
                >
                  {h.column.getCanSort() ? (
                    <SortHeader
                      label={String(h.column.columnDef.header)}
                      sorted={h.column.getIsSorted()}
                      onClick={h.column.getToggleSortingHandler()}
                    />
                  ) : (
                    String(h.column.columnDef.header)
                  )}
                </TableHead>
              ))}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => {
            const i = row.original
            const selected = i.id === selectedId
            return (
              <TableRow
                key={row.id}
                ref={(el) => {
                  if (el) rowRefs.current.set(i.id, el)
                  else rowRefs.current.delete(i.id)
                }}
                data-state={selected ? "selected" : undefined}
                // pointerdown, nie click: lista rozwijana w komórce przechwytuje click, a wiersz ma się zaznaczyć też przy edycji
                onPointerDown={() => onSelect(i.id)}
                aria-selected={selected}
                // Enter lub spacja na samym wierszu (nie w liście rozwijanej w komórce)
                onKeyDown={(e) => {
                  if (e.target !== e.currentTarget) return
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    onSelect(i.id)
                  }
                }}
                tabIndex={0}
                className={cn(
                  "cursor-pointer outline-none focus-visible:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
                  selected && "shadow-[inset_3px_0_0_var(--color-primary)]",
                  isFinished(i) && "text-muted-foreground",
                )}
              >
                {row.getVisibleCells().map((cell) => (
                  <TableCell
                    key={cell.id}
                    className="py-1.5"
                  >
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
            )
          })}
          {incidents.length === 0 && (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={table.getVisibleLeafColumns().length} className="py-10 text-center text-muted-foreground">
                Brak zgłoszeń dla wybranych filtrów
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </table>
    </div>
  )
}
