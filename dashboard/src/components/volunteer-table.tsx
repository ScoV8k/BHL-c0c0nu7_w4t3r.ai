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

import { LiveDot } from "@/components/live-dot"
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ASSIGNMENT_LABEL } from "@/data/incidents"
import { TRUST_LABEL, VOLUNTEER_STATUS_CLASS as STATUS_CLASS, VOLUNTEER_STATUS_LABEL, type Trust, type Volunteer, type VolunteerStatus } from "@/data/volunteers"
import type { VolunteerTask } from "@/lib/volunteer-tasks"
import { cn } from "@/lib/utils"

const STATUS_ORDER: VolunteerStatus[] = ["aktywny", "oczekuje", "szkic", "nieaktywny"]
const TRUST_ORDER: Trust[] = ["wysoki", "sredni", "niski"]


const dash = <span className="text-muted-foreground">—</span>

function SortHeader({ label, sorted, onClick }: { label: string; sorted: false | "asc" | "desc"; onClick?: (e: unknown) => void }) {
  const Icon = sorted === "asc" ? ArrowUpIcon : sorted === "desc" ? ArrowDownIcon : ArrowUpDownIcon
  return (
    <button type="button" onClick={onClick} className={cn("inline-flex items-center gap-1 whitespace-nowrap hover:text-foreground", sorted && "text-foreground")}>
      {label}
      <Icon className={cn("size-3.5", !sorted && "opacity-40")} aria-hidden="true" />
    </button>
  )
}

export function VolunteerTable({
  volunteers,
  tasks,
  selectedId,
  onSelect,
  compact,
}: {
  volunteers: Volunteer[]
  tasks: Map<string, VolunteerTask>
  selectedId: number | null
  onSelect: (id: number) => void
  compact: boolean // obok panelu: mniej kolumn
}) {
  const [sorting, setSorting] = React.useState<SortingState>([])

  const columns = React.useMemo<ColumnDef<Volunteer>[]>(
    () => [
      {
        id: "name",
        header: "Wolontariusz",
        accessorFn: (v) => v.name,
        cell: ({ row: { original: v } }) => (
          <div className="flex flex-col">
            <span className="inline-flex items-center gap-1.5 font-medium whitespace-nowrap">
              {v.name} {v.regStep != null && <LiveDot />}
            </span>
            <span className="text-xs whitespace-nowrap text-muted-foreground tabular-nums">{v.phone}</span>
          </div>
        ),
      },
      {
        id: "status",
        header: "Status",
        accessorFn: (v) => STATUS_ORDER.indexOf(v.status),
        cell: ({ row: { original: v } }) => (
          <span className={cn("rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", STATUS_CLASS[v.status])}>
            {VOLUNTEER_STATUS_LABEL[v.status]}
          </span>
        ),
      },
      {
        id: "skills",
        header: "Umiejętności",
        enableSorting: false,
        cell: ({ row: { original: v } }) =>
          // Tekst w jednej linii (pełna lista w podpowiedzi i w panelu), żeby wiersze miały równą wysokość.
          v.skills.length ? (
            <span className={cn("block truncate", compact ? "w-44" : "w-60")} title={v.skills.join(", ")}>
              {v.skills.join(", ")}
            </span>
          ) : dash,
      },
      {
        id: "task",
        header: "Zadanie",
        accessorFn: (v) => tasks.get(v.name)?.incidentId ?? 0,
        cell: ({ row: { original: v } }) => {
          const t = tasks.get(v.name)
          return t ? (
            <span className="whitespace-nowrap">
              <b className="tabular-nums">#{t.incidentId}</b>{" "}
              <span className="text-muted-foreground">{ASSIGNMENT_LABEL[t.status]}</span>
            </span>
          ) : (
            <span className="text-muted-foreground">wolny</span>
          )
        },
      },
      {
        id: "district",
        header: "Rejon",
        accessorFn: (v) => v.district ?? "",
        cell: ({ row: { original: v } }) => (v.district ? <span className="whitespace-nowrap">{v.district}</span> : dash),
      },
      {
        id: "maxKm",
        header: "Zasięg",
        accessorFn: (v) => v.maxKm ?? -1,
        cell: ({ row: { original: v } }) => (v.maxKm != null ? <span className="whitespace-nowrap tabular-nums">{v.maxKm} km</span> : dash),
      },
      {
        id: "availability",
        header: "Dostępność",
        accessorFn: (v) => v.availability ?? "",
        cell: ({ row: { original: v } }) => (v.availability ? <span className="whitespace-nowrap">{v.availability}</span> : dash),
      },
      {
        id: "trust",
        header: "Zaufanie",
        accessorFn: (v) => TRUST_ORDER.indexOf(v.trust),
        cell: ({ row: { original: v } }) => <span className="whitespace-nowrap">{TRUST_LABEL[v.trust]}</span>,
      },
      {
        id: "tasksDone",
        header: "Wykonane",
        accessorFn: (v) => v.tasksDone,
        cell: ({ row: { original: v } }) => <span className="tabular-nums">{v.tasksDone}</span>,
      },
      {
        id: "limits",
        header: "Ograniczenia",
        accessorFn: (v) => v.limits ?? "",
        cell: ({ row: { original: v } }) =>
          !v.limits ? dash : v.limits === "brak" ? <span className="text-muted-foreground">brak</span> : (
            <span className="whitespace-nowrap text-amber-800 dark:text-amber-300">{v.limits}</span>
          ),
      },
    ],
    [tasks, compact],
  )

  const table = useReactTable({
    data: volunteers,
    columns,
    state: { sorting, columnVisibility: { availability: !compact, tasksDone: !compact, limits: !compact } },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getRowId: (v) => String(v.id),
    isMultiSortEvent: () => false,
  })

  return (
    <div className="min-h-0 flex-1 overflow-auto rounded-lg border">
      <table className="w-full caption-bottom text-sm">
        <TableHeader className="sticky top-0 z-10 bg-muted/80 backdrop-blur">
          {table.getHeaderGroups().map((hg) => (
            <TableRow key={hg.id} className="hover:bg-transparent">
              {hg.headers.map((h) => (
                <TableHead key={h.id} aria-sort={h.column.getIsSorted() === "asc" ? "ascending" : h.column.getIsSorted() === "desc" ? "descending" : undefined} className="h-9 text-xs text-muted-foreground">
                  {h.column.getCanSort() ? (
                    <SortHeader label={String(h.column.columnDef.header)} sorted={h.column.getIsSorted()} onClick={h.column.getToggleSortingHandler()} />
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
            const selected = row.original.id === selectedId
            return (
              <TableRow
                key={row.id}
                data-state={selected ? "selected" : undefined}
                onClick={() => onSelect(row.original.id)}
                aria-selected={selected}
                // Enter lub spacja na samym wierszu (nie w liście rozwijanej w komórce)
                onKeyDown={(e) => {
                  if (e.target !== e.currentTarget) return
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    onSelect(row.original.id)
                  }
                }}
                tabIndex={0}
                className={cn("cursor-pointer outline-none focus-visible:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset", selected && "shadow-[inset_3px_0_0_var(--color-primary)]")}
              >
                {row.getVisibleCells().map((cell) => (
                  <TableCell key={cell.id} className="py-1.5">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </TableCell>
                ))}
              </TableRow>
            )
          })}
          {volunteers.length === 0 && (
            <TableRow className="hover:bg-transparent">
              <TableCell colSpan={table.getVisibleLeafColumns().length} className="py-10 text-center text-muted-foreground">
                Brak wolontariuszy dla wyszukiwania
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </table>
    </div>
  )
}
