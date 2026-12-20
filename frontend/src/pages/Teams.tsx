import { ArrowDown, ArrowUp } from 'lucide-react'
import { useState } from 'react'
import { ORDINAL } from '../components/Chart'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { Failure, HEAD, Panel, ROW, Waiting } from '../components/ui'
import { useLive, useMeta } from '../lib/api'
import { count, decimal, duration, percent, plural } from '../lib/format'
import { useFilters } from '../lib/useFilters'

interface Agent {
  conseiller: number; tickets: number; evalues: number; taux_respect: number | null; respect_attendu: number | null; marge: number | null
  ecart_significatif: boolean; prise_en_charge_h: number | null; resolution_h: number | null; note: number | null; notes: number
  taux_reouverture: number | null; part_elevee: number; repartition: Record<string, number>; en_main: number; urgents: number
}
interface Data { fenetre: string; conseillers: Agent[]; equipe: { tickets: number; taux_respect: number | null; en_main: number } }
const WINDOWS = [{ value: '90 jours', label: '90 jours' }, { value: 'Historique', label: 'Tout l’historique' }]

const COLUMNS: [string, (a: Agent) => number | null, string?][] = [
  ['Conseiller', (a) => a.conseiller], ['En main', (a) => a.en_main, 'Tickets ouverts affectés en ce moment'],
  ['Dossiers', (a) => a.tickets, 'Tickets affectés sur la période, selon leur priorité'],
  ['Respect du délai, observé et attendu', (a) => a.taux_respect],
  ['Prise en charge', (a) => a.prise_en_charge_h, 'Délai médian entre la création et la prise en charge'],
  ['Résolution', (a) => a.resolution_h, 'Délai médian jusqu’à la première résolution'],
  ['Note', (a) => a.note, 'Note moyenne sur 5, à partir de 20 réponses'], ['Rouverts', (a) => a.taux_reouverture],
]

export function Teams() {
  const { params, set } = useFilters()
  const window = params.get('fenetre') === 'Historique' ? 'Historique' : '90 jours'
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>(`/equipes?fenetre=${encodeURIComponent(window)}`)
  return (
    <>
      <PageHeader title="Performance des équipes" updated={dataUpdatedAt}>
        <Segmented label="Période" options={WINDOWS} value={window} onChange={(v) => set({ fenetre: v })} />
      </PageHeader>
      {error && !data ? <Failure error={error} retry={refetch} /> : !data
        ? <div className="space-y-4"><Waiting kind="text" rows={3} /><Waiting title="Conseillers" kind="table" rows={14} /></div> : <Content data={data} />}
    </>
  )
}

function Content({ data }: { data: Data }) {
  const order = useMeta().data?.priorites ?? ['Élevée', 'Normale', 'Basse']
  const [sort, setSort] = useState({ by: 0, desc: false })
  const key = COLUMNS[sort.by][1]
  const agents = [...data.conseillers].sort((a, b) => ((key(a) ?? -Infinity) - (key(b) ?? -Infinity)) * (sort.desc ? -1 : 1))
  const loads = data.conseillers.map((a) => a.en_main)
  const busiest = Math.max(1, ...loads)
  const biggest = Math.max(1, ...data.conseillers.map((a) => a.tickets))
  const marked = data.conseillers.filter((a) => a.ecart_significatif)
  // Échelle commune à toutes les lignes, calée sur les données.
  const all = data.conseillers.flatMap((a) => a.taux_respect == null ? [] : [a.taux_respect, a.respect_attendu! - a.marge!, a.respect_attendu! + a.marge!])
  const lo = Math.max(0, Math.floor(Math.min(...all) * 20) / 20)
  const hi = Math.min(1, Math.ceil(Math.max(...all) * 20) / 20)
  const at = (x: number) => `${((x - lo) / (hi - lo)) * 100}%`
  return (
    <div className="space-y-4">
      <div className="grid gap-x-10 gap-y-4 px-1 md:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <p className="text-lg leading-7 font-medium">{marked.length === 0
            ? 'Aucun conseiller ne s’écarte nettement de ce qu’on attend de ses dossiers.'
            : `${plural(marked.length, 'conseiller')} sur ${data.conseillers.length} s’${marked.length > 1 ? 'écartent' : 'écarte'} nettement de ce qu’on attend de ${marked.length > 1 ? 'leurs' : 'ses'} dossiers.`}</p>
          <p className="text-ink-2">Les autres écarts ne dépassent pas ce que le hasard suffit à produire.</p>
        </div>
        <p className="text-ink-2"><strong className="block text-xl font-semibold tracking-tight text-ink">{Math.min(...loads)} à {busiest}</strong>tickets en main par conseiller, {decimal(data.equipe.en_main / data.conseillers.length)} en moyenne</p>
        <p className="text-ink-2"><strong className="block text-xl font-semibold tracking-tight text-ink">{percent(data.equipe.taux_respect, 1)}</strong>des délais respectés par l’ensemble, sur {count(data.equipe.tickets)} tickets affectés</p>
      </div>
      <Panel>
        <details className="border-b border-line px-4 py-3">
          <summary className="cursor-pointer font-medium">Comment lire ce tableau</summary>
          <div className="mt-2 grid max-w-5xl gap-4 text-ink-2 md:grid-cols-2">
            <p>Le taux <strong className="font-semibold text-ink">attendu</strong> est celui de toute l’équipe, la même semaine, pour la même catégorie et la même priorité, appliqué ticket par ticket. Un conseiller qui reçoit plus de dossiers difficiles a donc un taux attendu plus bas.</p>
            <p>La bande claire couvre les écarts que le hasard suffit à expliquer. Seul un point hors de la bande est signalé. Cela ne dit pas pourquoi : absences, formation ou complexité réelle des dossiers ne sont pas mesurées. Ce n’est pas un classement.</p>
          </div>
        </details>
        <div className="max-h-[75dvh] overflow-auto" tabIndex={0} role="region" aria-label="Mesures par conseiller">
          <table className="w-full min-w-[980px] text-sm">
            <thead className="sticky top-0 z-10">
              <tr className={HEAD}>
                {COLUMNS.map(([label, , hint], i) => (
                  <th key={label} scope="col" title={hint} aria-sort={sort.by === i ? (sort.desc ? 'descending' : 'ascending') : undefined}
                    className={`px-3 py-2 font-medium whitespace-nowrap first:pl-4 last:pr-4 ${i > 3 ? 'text-right' : ''} ${i === 3 ? 'w-[34%]' : ''}`}>
                    <button onClick={() => setSort({ by: i, desc: sort.by === i ? !sort.desc : i > 0 })} className={`inline-flex items-center gap-1 hover:text-ink ${sort.by === i ? 'text-ink' : ''}`}>
                      {label}{sort.by === i && (sort.desc ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" />)}
                    </button>
                    {i === 3 && <span className="mt-1 flex justify-between text-2xs font-normal"><span>{percent(lo)}</span><span>{percent((lo + hi) / 2)}</span><span>{percent(hi)}</span></span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {agents.map((a) => (
                <tr key={a.conseiller} className={ROW}>
                  <th scope="row" className="h-10 pl-4 text-left font-medium">N° {a.conseiller}</th>
                  <td className="px-3"><span className="flex items-center gap-2">
                    <span className="h-2 rounded-r-[3px] bg-ink-2" style={{ width: (a.en_main / busiest) * 56 }} aria-hidden="true" />{a.en_main}
                    {a.urgents > 0 && <span className="text-xs whitespace-nowrap text-warn">{a.urgents} à risque</span>}</span></td>
                  <td className="px-3" title={order.map((p) => `${p} : ${a.repartition[p] ?? 0}`).join(', ')}><span className="flex items-center gap-2">
                    <span className="flex h-2 gap-px" style={{ width: (a.tickets / biggest) * 72 }} aria-hidden="true">
                      {order.map((p, i) => <span key={p} style={{ flexGrow: a.repartition[p] ?? 0, flexBasis: 0, background: ORDINAL[i] }} />)}</span>{count(a.tickets)}</span></td>
                  <td className="px-3">{a.taux_respect == null ? '—' : (
                    <span className="flex items-center gap-3" title={`Observé ${percent(a.taux_respect, 1)}, attendu ${percent(a.respect_attendu, 1)} ± ${percent(a.marge, 1)}, sur ${a.evalues} tickets`}>
                      <span className="relative h-6 flex-1">
                        <span className="absolute inset-y-[7px] rounded-[3px] bg-[#dfe7e2]" style={{ left: at(a.respect_attendu! - a.marge!), right: `calc(100% - ${at(a.respect_attendu! + a.marge!)})` }} />
                        <span className="absolute inset-y-[5px] w-0.5 bg-[#93a39d]" style={{ left: at(a.respect_attendu!) }} />
                        <span className={`absolute top-1/2 size-2.5 -translate-1/2 rounded-full ring-2 ring-surface ${!a.ecart_significatif ? 'bg-ink' : a.taux_respect < a.respect_attendu! ? 'bg-warn-strong' : 'bg-[#00897b]'}`} style={{ left: at(a.taux_respect) }} />
                      </span>
                      <span className={`w-11 text-right ${a.ecart_significatif ? 'font-semibold' : ''}`}>{percent(a.taux_respect)}</span>
                    </span>)}</td>
                  <td className="px-3 text-right">{a.prise_en_charge_h == null ? '—' : duration(a.prise_en_charge_h)}</td>
                  <td className="px-3 text-right">{a.resolution_h == null ? '—' : duration(a.resolution_h)}</td>
                  <td className="px-3 text-right" title={`${a.notes} réponses`}>{decimal(a.note)}</td>
                  <td className="pr-4 pl-3 text-right">{percent(a.taux_reouverture, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line px-4 py-2.5 text-xs text-ink-2">
          {order.map((p, i) => <span key={p} className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-[3px]" style={{ background: ORDINAL[i] }} />Priorité {p.toLowerCase()}</span>)}
          <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-ink" />Observé</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-5 rounded-[3px] bg-[#dfe7e2]" />Attendu pour ces dossiers</span>
        </p>
      </Panel>
    </div>
  )
}
