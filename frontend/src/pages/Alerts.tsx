import { ChevronLeft, ChevronRight, Search, X } from 'lucide-react'
import { useEffect, useState, type ComponentProps } from 'react'
import { FilterMenu } from '../components/FilterMenu'
import { PageHeader } from '../components/Shell'
import { TicketTable } from '../components/TicketTable'
import { Empty, Failure, Panel, Skeleton } from '../components/ui'
import { useMeta, useTickets, type Level, type Meta } from '../lib/api'
import { count, percent } from '../lib/format'
import { LEVEL_ORDER, LEVELS } from '../lib/levels'
import { useFilters } from '../lib/useFilters'

const SIZE = 25
const WITHIN = [['2', 'Moins de 2 h'], ['4', 'Moins de 4 h'], ['8', 'Moins de 8 h'], ['24', 'Moins de 24 h']]
const RISK = [['0.25', '25 % et plus'], ['0.5', '50 % et plus'], ['0.75', '75 % et plus']]
const FILTERS = ['category', 'priority', 'q', 'within', 'risk_min', 'unassigned']
const KEPT = [...FILTERS, 'level', 'sort', 'desc', 'page']

const explain = (level: Level, r: Meta['regles']) => ({
  hors_delai: 'L’échéance est passée sans première réponse. Les retards les plus longs en premier.',
  immediate: `Risque actuel d’au moins ${percent(r.seuil_eleve)} et échéance dans moins de ${r.fenetre_immediate_heures} h.`,
  eleve: `Risque actuel d’au moins ${percent(r.seuil_eleve)}. Sur les périodes de validation, au moins ${percent(r.precision_cible)} des tickets au-dessus de ce seuil ont dépassé leur délai.`,
  surveiller: `Risque actuel entre ${percent(r.seuil_surveillance)} et ${percent(r.seuil_eleve)}, ou ticket rouvert par le client.`,
  normal: `Risque actuel inférieur à ${percent(r.seuil_surveillance)}.`,
})[level]

export function Alerts() {
  const { params, set } = useFilters()
  const { data: meta } = useMeta()
  const query = new URLSearchParams([...params].filter(([k]) => KEPT.includes(k)))
  query.set('size', String(SIZE))
  const { data, error, refetch, isPlaceholderData, dataUpdatedAt } = useTickets(query.toString())
  const level = params.get('level') as Level | null
  const page = Math.max(1, Number(params.get('page')) || 1)
  const sort = params.get('sort')
  const filtered = FILTERS.some((f) => params.has(f))
  const all = data ? LEVEL_ORDER.reduce((n, l) => n + data.niveaux[l], 0) : null
  const pages = data ? Math.max(1, Math.ceil(data.total / SIZE)) : 1
  // Un niveau peut se vider entre deux actualisations : ne pas rester sur une page disparue.
  useEffect(() => { if (data && !isPlaceholderData && page > pages) set({ page: String(pages) }) })
  const clear = () => set(Object.fromEntries(FILTERS.map((f) => [f, null])))
  return (
    <>
      <PageHeader title="Centre d’alertes" updated={dataUpdatedAt} />
      <Panel>
        <div role="group" aria-label="Niveau d’urgence" className="flex gap-1 overflow-x-auto border-b border-line px-3">
          {[null, ...LEVEL_ORDER].map((l) => (
            <button key={l ?? 'tous'} aria-pressed={level === l} onClick={() => set({ level: l })}
              className={`flex h-11 items-center gap-2 border-b-2 px-2.5 font-medium whitespace-nowrap ${
                level === l ? 'border-brand text-ink' : 'border-transparent text-ink-2 hover:text-ink'}`}>
              {l && <span className={`size-2.5 rounded-[3px] ${LEVELS[l].fill}`} aria-hidden="true" />}
              {l ? LEVELS[l].label : 'Tous les ouverts'}
              <span className="rounded bg-sunken px-1.5 text-xs text-ink-2">{count(l ? data?.niveaux[l] : all)}</span>
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2 px-4 py-3">
          <SearchBox value={params.get('q') ?? ''} onChange={(q) => set({ q })} />
          <FilterMenu label="Catégorie" options={meta?.categories ?? []} value={params.getAll('category')} onChange={(v) => set({ category: v })} />
          <FilterMenu label="Priorité" options={meta?.priorites ?? []} value={params.getAll('priority')} onChange={(v) => set({ priority: v })} />
          <Choice label="Temps restant" options={WITHIN} value={params.get('within')} onChange={(v) => set({ within: v })} />
          <Choice label="Risque actuel" options={RISK} value={params.get('risk_min')} onChange={(v) => set({ risk_min: v })} />
          <button aria-pressed={params.has('unassigned')} onClick={() => set({ unassigned: params.has('unassigned') ? null : 'true' })}
            className={`h-8 rounded-md border px-2.5 font-medium ${params.has('unassigned')
              ? 'border-brand bg-brand-wash text-brand-deep' : 'border-line-strong text-ink-2 hover:text-ink'}`}>
            Non affectés
          </button>
          {filtered && (
            <button onClick={clear} className="inline-flex h-8 items-center gap-1 px-1.5 font-medium text-ink-2 hover:text-ink">
              <X size={14} aria-hidden="true" />Effacer
            </button>
          )}
        </div>
        {level && meta && LEVELS[level] && <p className="px-4 pb-3 text-ink-2">{explain(level, meta.regles)}</p>}
        {error && !data ? <Failure error={error} retry={refetch} />
          : !data ? <Skeleton className="m-4 h-96" />
          : data.tickets.length === 0 ? (
            <Empty title={filtered ? 'Aucun ticket ne correspond à ces filtres' : 'Aucun ticket à ce niveau'}>
              {filtered && <button onClick={clear} className="font-medium text-brand underline">Effacer les filtres</button>}
            </Empty>
          ) : (
            <TicketTable tickets={data.tickets} dimmed={isPlaceholderData}
              sorting={sort ? [{ id: sort, desc: params.has('desc') }] : []}
              onSort={([next]) => set({ sort: next?.id ?? null, desc: next?.desc ? 'true' : null })} />
          )}
        {data && data.total > 0 && (
          <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-2.5 text-ink-2">
            <p>{count((page - 1) * SIZE + 1)} à {count(Math.min(page * SIZE, data.total))} sur {count(data.total)}
              {!sort && ', par ordre d’urgence'}</p>
            <div className="flex items-center gap-1">
              <PageButton label="Page précédente" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}><ChevronLeft size={16} /></PageButton>
              <span className="px-2">{page} / {pages}</span>
              <PageButton label="Page suivante" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}><ChevronRight size={16} /></PageButton>
            </div>
          </footer>
        )}
      </Panel>
    </>
  )
}

function SearchBox({ value, onChange }: { value: string; onChange: (q: string) => void }) {
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  useEffect(() => {
    if (text === value) return
    const timer = setTimeout(() => onChange(text), 250)
    return () => clearTimeout(timer)
  }, [text])   // seule la frappe déclenche la recherche
  return (
    <label className="flex h-8 w-52 items-center gap-2 rounded-md border border-line-strong px-2.5 focus-within:border-brand">
      <Search size={14} className="text-ink-3" aria-hidden="true" />
      <input type="search" inputMode="numeric" placeholder="Numéro de ticket" aria-label="Rechercher un ticket par numéro"
        value={text} onChange={(e) => setText(e.target.value.replace(/\D/g, '').slice(0, 20))}
        className="w-full bg-transparent outline-none placeholder:text-ink-3" />
    </label>
  )
}

const Choice = ({ label, options, value, onChange }: {
  label: string; options: string[][]; value: string | null; onChange: (v: string | null) => void
}) => (
  <select aria-label={label} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)}
    className={`h-8 cursor-pointer rounded-md border px-2 font-medium ${value
      ? 'border-brand bg-brand-wash text-brand-deep' : 'border-line-strong bg-surface text-ink-2 hover:text-ink'}`}>
    <option value="">{label}</option>
    {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
  </select>
)

const PageButton = ({ label, ...props }: ComponentProps<'button'> & { label: string }) => (
  <button aria-label={label} {...props}
    className="grid size-8 place-items-center rounded-md border border-line-strong hover:bg-sunken disabled:opacity-40" />
)
