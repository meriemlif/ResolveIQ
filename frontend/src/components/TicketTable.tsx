import {
  createColumnHelper, flexRender, getCoreRowModel, useReactTable, type SortingState,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, ChevronsUpDown } from 'lucide-react'
import { useMemo } from 'react'
import { useMeta, type Ticket } from '../lib/api'
import { dateTime, duration } from '../lib/format'
import { useSheet } from '../lib/useFilters'
import { LevelText, Priority, Risk } from './ui'

export function Remaining({ ticket: t }: { ticket: Ticket }) {
  if (t.heures_restantes == null) return <span className="text-ink-3">Déjà répondu</span>
  const late = t.heures_restantes <= 0
  return (
    <span title={`Échéance : ${dateTime(t.echeance)} (délai de ${t.sla_heures} h)`} className="inline-block min-w-24">
      <span className={late ? 'font-medium text-critical' : t.heures_restantes < 2 ? 'font-medium text-warn' : ''}>
        {late ? `Dépassé de ${duration(t.heures_restantes)}` : duration(t.heures_restantes)}
      </span>
      {!late && (
        <span className="mt-1 block h-[3px] w-20 rounded-full bg-sunken" aria-hidden="true">
          <span className="block h-full rounded-full bg-ink-3" style={{ width: `${Math.min(t.ecoule, 1) * 100}%` }} />
        </span>
      )}
    </span>
  )
}

const column = createColumnHelper<Ticket>()
type Meta = { className?: string }

/** Tableau commun. Le tri est demandé au serveur : il porte sur toute la file, pas sur la page. */
export function TicketTable({ tickets, compact = false, sorting, onSort, dimmed = false }: {
  tickets: Ticket[]; compact?: boolean; sorting?: SortingState; onSort?: (next: SortingState) => void; dimmed?: boolean
}) {
  const { data: meta } = useMeta()
  const order = meta?.priorites
  const sheet = useSheet()
  const uniform = new Set(tickets.map((t) => t.niveau)).size === 1
  const columns = useMemo(() => [
    column.accessor('id', { header: 'Ticket', enableSorting: false, cell: (c) => (
      <button onClick={(e) => { e.stopPropagation(); sheet.open(c.getValue()) }} aria-label={`Ouvrir la fiche du ticket ${c.getValue()}`}
        className="font-medium text-brand-deep group-hover:underline">{c.getValue()}</button>) }),
    ...(uniform ? [] : [column.accessor('niveau', { header: 'Urgence', enableSorting: false, cell: (c) => <LevelText level={c.getValue()} /> })]),
    column.accessor('heures_restantes', { id: 'echeance', header: 'Temps restant', cell: (c) => <Remaining ticket={c.row.original} /> }),
    column.accessor('risque_actualise', { id: 'risque', header: 'Risque actuel', cell: (c) => <Risk value={c.getValue()} strong /> }),
    ...(compact ? [] : [column.accessor('risque_initial', {
      id: 'risque_initial', header: 'Risque initial', meta: { className: 'hidden min-[87.5rem]:table-cell' } satisfies Meta,
      cell: (c) => <Risk value={c.getValue()} /> })]),
    column.accessor('categorie', { header: 'Catégorie', enableSorting: false }),
    column.accessor('priorite', { header: 'Priorité', enableSorting: false,
      cell: (c) => order ? <Priority name={c.getValue()} order={order} /> : c.getValue() }),
    column.accessor('statut', { header: 'Statut', enableSorting: false, meta: { className: compact ? 'hidden' : '' } satisfies Meta,
      cell: (c) => c.row.original.rouvert ? 'Rouvert' : c.getValue() }),
    column.accessor('conseiller', { header: 'Conseiller', enableSorting: false, meta: { className: compact ? 'hidden' : '' } satisfies Meta,
      cell: (c) => c.getValue() ? `N° ${c.getValue()}` : <span className="text-ink-3">Non affecté</span> }),
    column.accessor('action', { header: 'Action suggérée', enableSorting: false, cell: (c) => <span className="block min-w-36 whitespace-normal leading-5">{c.getValue()}</span> }),
  ], [compact, order, uniform])
  const table = useReactTable({
    data: tickets, columns, getCoreRowModel: getCoreRowModel(), manualSorting: true, enableSorting: !!onSort,
    enableSortingRemoval: true, state: { sorting: sorting ?? [] }, getRowId: (t) => String(t.id),
    onSortingChange: (next) => onSort?.(typeof next === 'function' ? next(sorting ?? []) : next),
  })
  const hide = (meta: unknown) => (meta as Meta | undefined)?.className ?? ''
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Tableau des tickets">
      <table className={`w-full text-sm transition-opacity ${dimmed ? 'opacity-60' : ''}`}>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id} className="border-y border-line bg-canvas text-left text-xs text-ink-3">
              {group.headers.map((h) => {
                const dir = h.column.getIsSorted()
                const Icon = dir === 'asc' ? ArrowUp : dir === 'desc' ? ArrowDown : ChevronsUpDown
                return (
                  <th key={h.id} scope="col" aria-sort={dir ? (dir === 'asc' ? 'ascending' : 'descending') : undefined}
                    className={`px-3 py-2 font-medium whitespace-nowrap first:pl-4 last:pr-4 ${hide(h.column.columnDef.meta)}`}>
                    {h.column.getCanSort() ? (
                      <button onClick={h.column.getToggleSortingHandler()}
                        className={`inline-flex items-center gap-1 hover:text-ink ${dir ? 'text-ink' : ''}`}>
                        {flexRender(h.column.columnDef.header, h.getContext())}<Icon size={12} aria-hidden="true" />
                      </button>
                    ) : flexRender(h.column.columnDef.header, h.getContext())}
                  </th>
                )
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} onClick={() => sheet.open(row.original.id)} aria-selected={sheet.id === row.original.id}
              className={`group cursor-pointer border-b border-line last:border-0 hover:bg-brand-wash/50 ${sheet.id === row.original.id ? 'bg-brand-wash' : ''}`}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id} className={`px-3 whitespace-nowrap first:pl-4 last:pr-4 ${compact ? 'h-10' : 'h-11'} ${hide(cell.column.columnDef.meta)}`}>
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
