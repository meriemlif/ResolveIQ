import { X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { baseOption, ChartPanel, SCALE, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { Choice, Empty, Failure, HEAD, Panel, Th, Waiting } from '../components/ui'
import { useLive, useMeta } from '../lib/api'
import { count, day, decimal, duration, month as monthName, percent, plural, points } from '../lib/format'
import { useFilters } from '../lib/useFilters'

interface Cell {
  mois: string; categorie: string; priorite: string; tickets: number; ouverts: number; evalues: number; depassements: number
  taux_depassement: number | null; moyenne_h: number | null; mediane_h: number | null; p90_h: number | null
  taux_reouverture: number | null; note: number | null
}
interface Data {
  cellule: Cell | null; mois_precedent: Cell | null; annee_precedente: Cell | null; mois: Cell[]
  categories: Cell[]; priorites: Cell[]; croisement: Cell[]
  statuts: { statut: string; tickets: number }[]
  creneaux: { jour: number; heure: number; tickets: number; evalues: number; depassements: number }[]
  en_attente: { jour: string; crees: number; resolus: number; en_attente: number }[]
  selection: { mois: string | null; categorie: string | null; priorite: string | null }
  mois_en_cours: string
}
const WEEK = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']

export function Analysis() {
  const { params, set } = useFilters()
  const { data: meta } = useMeta()
  const query = new URLSearchParams([...params].filter(([k]) => ['month', 'category', 'priority'].includes(k)))
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>(`/analyse?${query}`)
  const pick = (key: string) => (v: string | null) => set({ [key]: v })
  return (
    <>
      <PageHeader title="Analyse des tickets" updated={dataUpdatedAt}
        lead="Cliquez sur un mois, une catégorie ou une priorité : tous les graphiques se recalculent sur cette sélection.">
        <Choice label="Mois" all="Tout l’historique" value={params.get('month')} onChange={pick('month')}
          options={(data?.mois ?? []).map((m) => [m.mois, monthName(m.mois)] as const).reverse()} />
        <Choice label="Catégorie" all="Toutes les catégories" value={params.get('category')} onChange={pick('category')}
          options={(meta?.categories ?? []).map((c) => [c, c] as const)} />
        <Choice label="Priorité" all="Toutes les priorités" value={params.get('priority')} onChange={pick('priority')}
          options={(meta?.priorites ?? []).map((p) => [p, p] as const)} />
        {query.size > 0 && (
          <button onClick={() => set({ month: null, category: null, priority: null })} className="inline-flex h-8 items-center gap-1 font-medium text-ink-2 hover:text-ink">
            <X size={14} aria-hidden="true" />Effacer
          </button>
        )}
      </PageHeader>
      {error && !data ? <Failure error={error} retry={refetch} /> : !data ? (
        <div className="space-y-4">
          <Waiting title="Volumes et dépassements par mois" height={250} />
          <div className="grid gap-4 xl:grid-cols-2"><Waiting title="La sélection en chiffres" kind="table" rows={7} /><Waiting title="Où se situent les dépassements" kind="table" rows={6} /></div>
        </div>
      ) : (
        <div className="space-y-4">
          <Months data={data} onPick={(m) => set({ month: m === data.selection.mois ? null : m })} />
          {!data.cellule ? <Panel><Empty title="Aucun ticket pour cette sélection" /></Panel> : (
            <>
              <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
                <Comparison data={data} />
                <Matrix data={data} order={meta?.priorites ?? []} onPick={(category, priority) => set({ category, priority })} />
              </div>
              <Heatmap data={data} />
              <div className="grid gap-4 xl:grid-cols-2"><Delays data={data} /><Backlog data={data} /></div>
            </>
          )}
        </div>
      )}
    </>
  )
}

function Months({ data, onPick }: { data: Data; onPick: (month: string) => void }) {
  const { mois, selection, mois_en_cours } = data
  const option = useMemo(() => {
    const on = (m: string) => !selection.mois || selection.mois === m
    const names = mois.map((m) => monthName(m.mois))
    return {
      ...baseOption, legend: undefined,
      tooltip: { ...tooltip, formatter: (items: { dataIndex: number }[]) => {
        const m = mois[items[0].dataIndex]
        return `<b>${monthName(m.mois, true)}</b><br>${count(m.tickets)} tickets<br>${percent(m.taux_depassement, 1)} de dépassements (${count(m.depassements)} sur ${count(m.evalues)})`
      } },
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      grid: [{ left: 48, right: 12, top: 26, height: 100 }, { left: 48, right: 12, top: 160, height: 60 }],
      xAxis: [{ ...xAxis, data: names, axisLabel: { show: false } }, { ...xAxis, data: names, gridIndex: 1 }],
      yAxis: [{ ...yAxis, splitNumber: 2, name: 'Tickets créés', nameTextStyle: { align: 'left', padding: [0, 0, 0, -44] } },
        { ...yAxis, gridIndex: 1, splitNumber: 2, name: 'Part hors délai', nameTextStyle: { align: 'left', padding: [0, 0, 0, -44] },
          axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => percent(v) } }],
      series: [
        { type: 'bar', barMaxWidth: 34, data: mois.map((m) => ({ value: m.tickets, itemStyle: { color: on(m.mois) ? SERIES.teal : SERIES.neutral, borderRadius: [3, 3, 0, 0] } })) },
        { type: 'bar', barMaxWidth: 34, xAxisIndex: 1, yAxisIndex: 1, data: mois.map((m) => ({ value: m.taux_depassement, itemStyle: { color: on(m.mois) ? SERIES.attention : SERIES.neutral, borderRadius: [3, 3, 0, 0] } })) },
      ],
    }
  }, [mois, selection.mois])
  return (
    <ChartPanel title="Volumes et dépassements par mois" height={250} option={option}
      note={`Cliquez sur un mois pour l’ouvrir jour par jour. Le premier mois est incomplet et ${monthName(mois_en_cours, true)} est en cours.`}
      onPick={({ index }) => { if (mois[index]) onPick(mois[index].mois) }} summary="Tickets créés et part hors délai, mois par mois"
      columns={['Mois', 'Tickets', 'Dépassements', 'Part hors délai', 'Délai médian']}
      rows={mois.map((m) => [monthName(m.mois), count(m.tickets), count(m.depassements), percent(m.taux_depassement, 1), m.mediane_h == null ? '—' : duration(m.mediane_h)])} />
  )
}

type Kind = 'count' | 'rate' | 'time' | 'mark'
const MEASURES: [string, keyof Cell, Kind, boolean?][] = [
  ['Tickets créés', 'tickets', 'count'], ['Part hors délai', 'taux_depassement', 'rate', true],
  ['Délai médian de résolution', 'mediane_h', 'time', true], ['Délai moyen', 'moyenne_h', 'time', true],
  ['9 tickets sur 10 résolus en moins de', 'p90_h', 'time', true], ['Tickets rouverts', 'taux_reouverture', 'rate', true],
  ['Note moyenne sur 5', 'note', 'mark', false],
]
const show = (v: number | null, kind: Kind) => v == null ? '—'
  : kind === 'count' ? count(v) : kind === 'rate' ? percent(v, 1) : kind === 'time' ? duration(v) : decimal(v, 2)

function Comparison({ data }: { data: Data }) {
  const now = data.cellule!
  const others = [['Mois précédent', data.mois_precedent], ['Un an avant', data.annee_precedente]] as const
  const monthly = data.selection.mois != null
  const gap = (a: number | null, b: number | null | undefined, kind: Kind, worseUp?: boolean) => {
    if (a == null || b == null) return null
    const delta = a - b
    if (Math.abs(delta) < (kind === 'time' ? 1 / 60 : kind === 'count' ? 1 : kind === 'rate' ? .0005 : .005)) return <span className="block text-xs text-ink-3">stable</span>
    const text = kind === 'rate' ? points(delta) : kind === 'count' ? (b ? `${delta > 0 ? '+' : ''}${percent(delta / b)}` : '—')
      : `${delta > 0 ? '+' : '−'}${kind === 'time' ? duration(delta) : decimal(Math.abs(delta), 2)}`
    const tone = worseUp === undefined || Math.abs(delta) < 1e-9 ? 'text-ink-3' : (delta > 0) === worseUp ? 'text-warn' : 'text-brand'
    return <span className={`block text-xs ${tone}`}>{text}</span>
  }
  const statuses = data.statuts.reduce((n, s) => n + s.tickets, 0)
  return (
    <Panel title="La sélection en chiffres" note={monthly
      ? data.selection.mois === data.mois_en_cours ? 'Mois en cours : les comparaisons portent sur des mois complets.' : 'Écarts par rapport aux deux périodes de référence'
      : 'Choisissez un mois pour le comparer au précédent et à l’année d’avant.'}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className={HEAD}><Th>Mesure</Th><Th right>Sélection</Th>{monthly && others.map(([l]) => <Th key={l} right>{l}</Th>)}</tr></thead>
          <tbody>
            {MEASURES.map(([label, key, kind, worse]) => (
              <tr key={key} className="border-b border-line last:border-0">
                <td className="py-2 pr-3 pl-4">{label}</td>
                <td className="px-3 text-right font-semibold last:pr-4">{show(now[key] as number | null, kind)}</td>
                {monthly && others.map(([l, cell]) => (
                  <td key={l} className="px-3 text-right text-ink-2 last:pr-4">
                    {cell ? <>{show(cell[key] as number | null, kind)}{gap(now[key] as number | null, cell[key] as number | null, kind, worse)}</> : '—'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="border-t border-line px-4 py-2.5 text-sm text-ink-2">
        {data.statuts.slice().sort((a, b) => b.tickets - a.tickets).map((s) => `${s.statut} ${percent(s.tickets / statuses, s.tickets / statuses < .01 ? 1 : 0)}`).join(', ')}
      </p>
    </Panel>
  )
}

/** Teinte d'une case, du plus clair au plus foncé. Le chiffre reste toujours écrit. */
export function shade(x: number, kind: keyof typeof SCALE) {
  const i = Math.min(4, Math.max(0, Math.floor(x * 5)))
  return { background: SCALE[kind][i], color: i > 2 ? '#fff' : '#16201f' }
}

function Matrix({ data, order, onPick }: { data: Data; order: string[]; onPick: (c: string | null, p: string | null) => void }) {
  const { selection: s, croisement } = data
  const top = Math.max(.01, ...croisement.map((c) => c.taux_depassement ?? 0))
  const at = (c: string, p: string) => croisement.find((x) => x.categorie === c && x.priorite === p)
  const categories = data.categories
  return (
    <Panel title="Où se situent les dépassements" note={`Part hors délai par catégorie et priorité${s.mois ? `, ${monthName(s.mois, true)}` : ''}`}>
      <div className="overflow-x-auto px-4 pb-4">
        <table className="w-full min-w-[460px] border-separate border-spacing-0.5 text-sm">
          <thead>
            <tr className="text-xs text-ink-3"><th className="w-28" />{order.map((p) => <th key={p} scope="col" className="pb-1 font-medium">Priorité {p.toLowerCase()}</th>)}
              {!s.priorite && <th className="pb-1 pl-3 text-right font-medium">Ensemble</th>}</tr>
          </thead>
          <tbody>
            {categories.map((row) => (
              <tr key={row.categorie}>
                <th scope="row" className="pr-2 text-left font-medium">{row.categorie}</th>
                {order.map((p) => {
                  const cell = at(row.categorie, p)
                  const on = s.categorie === row.categorie && s.priorite === p
                  const faded = (s.categorie && s.categorie !== row.categorie) || (s.priorite && s.priorite !== p)
                  return (
                    <td key={p} className="p-0">
                      <button disabled={!cell} aria-pressed={on} onClick={() => onPick(on ? null : row.categorie, on ? null : p)}
                        title={cell && `${count(cell.depassements)} dépassements sur ${count(cell.evalues)} tickets`}
                        className={`h-10 w-full rounded-[4px] font-medium hover:ring-2 hover:ring-ink ${on ? 'ring-2 ring-ink' : ''} ${faded ? 'opacity-45' : ''}`}
                        style={shade((cell?.taux_depassement ?? 0) / top * .999, 'warn')}>
                        {cell ? percent(cell.taux_depassement) : '—'}
                      </button>
                    </td>
                  )
                })}
                {!s.priorite && <td className="pl-3 text-right text-ink-2">{percent(row.taux_depassement)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

function Heatmap({ data }: { data: Data }) {
  const [view, setView] = useState<'volume' | 'taux'>('volume')
  const slots = data.creneaux
  const weeks = Math.max(1, data.en_attente.length / 7)
  // Un créneau trop peu fourni n'a pas de taux fiable : il est laissé vide.
  const value = (s: Data['creneaux'][number]) => view === 'volume' ? s.tickets / weeks : s.evalues >= 10 ? s.depassements / s.evalues : null
  const option = useMemo(() => {
    const values = slots.map(value).filter((v): v is number => v != null)
    return {
      ...baseOption, legend: undefined, grid: { left: 4, right: 12, top: 6, bottom: 44, containLabel: true },
      tooltip: { ...tooltip, trigger: 'item', formatter: ({ data: d }: { data: number[] }) => {
        const s = slots.find((x) => x.heure === d[0] && x.jour === 7 - d[1])!
        return `<b>${WEEK[s.jour - 1]}, ${s.heure} h à ${s.heure + 1} h</b><br>${decimal(s.tickets / weeks)} tickets par semaine<br>${percent(s.evalues ? s.depassements / s.evalues : null)} hors délai (${s.evalues} évalués)`
      } },
      xAxis: { ...xAxis, data: Array.from({ length: 24 }, (_, h) => `${h} h`), axisLabel: { ...xAxis.axisLabel, interval: 1 } },
      yAxis: { type: 'category', data: [...WEEK].reverse(), axisTick: { show: false }, axisLine: { show: false }, axisLabel: { color: '#3a4643' } },
      visualMap: { min: 0, max: Math.max(...values, .01), orient: 'horizontal', left: 0, bottom: 0, itemHeight: 120, itemWidth: 10, calculable: false,
        text: view === 'volume' ? [`${decimal(Math.max(...values))} par semaine`, '0'] : [percent(Math.max(...values)), '0 %'],
        inRange: { color: SCALE[view === 'volume' ? 'teal' : 'warn'] }, textStyle: { color: '#55605c' } },
      series: [{ type: 'heatmap', data: slots.filter((s) => value(s) != null).map((s) => [s.heure, 7 - s.jour, value(s)]),
        itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 3 }, emphasis: { itemStyle: { borderColor: '#16201f' } } }],
    }
  }, [slots, view])
  const best = slots.reduce((a, b) => (value(b) ?? 0) > (value(a) ?? 0) ? b : a, slots[0])
  return (
    <ChartPanel height={270} option={option}
      title={view === 'volume' ? `Pic d’arrivées le ${WEEK[best.jour - 1].toLowerCase()} vers ${best.heure} h` : `Tickets les plus exposés : créés le ${WEEK[best.jour - 1].toLowerCase()} vers ${best.heure} h`}
      note={view === 'volume' ? 'Quand renforcer l’accueil : tickets créés par semaine, heure de Casablanca' : 'Part hors délai selon le moment de création ; créneaux de moins de 10 tickets laissés vides'}
      controls={<Segmented label="Mesure" value={view} onChange={setView} options={[{ value: 'volume', label: 'Volume' }, { value: 'taux', label: 'Hors délai' }]} />}
      summary="Répartition des tickets par jour de semaine et heure" columns={['Créneau', 'Tickets', 'Hors délai']}
      rows={slots.map((s) => [`${WEEK[s.jour - 1]} ${s.heure} h`, s.tickets, percent(s.evalues ? s.depassements / s.evalues : null)])} />
  )
}

function Delays({ data }: { data: Data }) {
  const rows = useMemo(() => [...data.categories].filter((c) => c.mediane_h != null).sort((a, b) => a.p90_h! - b.p90_h!), [data.categories])
  const option = useMemo(() => {
    const dot = (color: string, size = 11) => ({ type: 'scatter', symbolSize: size, itemStyle: { color, borderColor: '#fff', borderWidth: 2 }, z: 3 })
    return {
      ...baseOption, grid: { left: 4, right: 20, top: 34, bottom: 2, containLabel: true },
      tooltip: { ...tooltip, axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22,32,31,.05)' } }, formatter: (items: { dataIndex: number }[]) => {
        const c = rows[items[0].dataIndex]
        return `<b>${c.categorie}</b><br>Médian ${duration(c.mediane_h!)}<br>Moyen ${duration(c.moyenne_h!)}<br>9 sur 10 en moins de ${duration(c.p90_h!)}`
      } },
      legend: { ...(baseOption.legend as object), data: ['Médian', 'Moyen', '9 tickets sur 10'] },
      xAxis: { ...yAxis, axisLabel: { ...yAxis.axisLabel, formatter: '{value} h' } },
      yAxis: { ...xAxis, type: 'category', data: rows.map((c) => c.categorie), axisLabel: { color: '#3a4643' } },
      series: [
        { type: 'bar', stack: 'r', silent: true, barWidth: 6, itemStyle: { color: 'transparent' }, data: rows.map((c) => c.mediane_h) },
        { type: 'bar', stack: 'r', silent: true, barWidth: 6, itemStyle: { color: '#dfe7e2' }, data: rows.map((c) => c.p90_h! - c.mediane_h!) },
        { ...dot(SERIES.teal, 13), name: 'Médian', data: rows.map((c) => c.mediane_h) },
        { ...dot('#7d8b86'), name: 'Moyen', data: rows.map((c) => c.moyenne_h) },
        { ...dot(SERIES.attention, 13), name: '9 tickets sur 10', data: rows.map((c) => c.p90_h) },
      ],
    }
  }, [rows])
  const worst = rows.at(-1)
  return (
    <ChartPanel title={worst ? `${worst.categorie} : un ticket sur dix dépasse ${duration(worst.p90_h!)}` : 'Délais de résolution'}
      note="Délai jusqu’à la première résolution, par catégorie" height={260} option={option} summary="Délais médian, moyen et neuvième décile par catégorie"
      columns={['Catégorie', 'Médian', 'Moyen', '9 sur 10']} rows={rows.map((c) => [c.categorie, duration(c.mediane_h!), duration(c.moyenne_h!), duration(c.p90_h!)])} />
  )
}

function Backlog({ data }: { data: Data }) {
  const rows = data.en_attente
  const peak = rows.reduce((a, b) => b.en_attente > a.en_attente ? b : a, rows[0])
  const option = useMemo(() => ({
    ...baseOption, legend: undefined, grid: { left: 4, right: 14, top: 16, bottom: 2, containLabel: true }, tooltip,
    xAxis: { ...xAxis, boundaryGap: false, data: rows.map((r) => day(r.jour)) }, yAxis,
    series: [{ name: 'En attente', type: 'line', showSymbol: rows.length < 3, data: rows.map((r) => r.en_attente), lineStyle: { width: 2, color: SERIES.teal },
      itemStyle: { color: SERIES.teal }, areaStyle: { color: SERIES.teal, opacity: .08 } }],
  }), [rows])
  if (!peak) return <Panel title="Tickets en attente"><Empty title="Pas encore de journée complète" /></Panel>
  return (
    <ChartPanel title={`Pic de ${plural(peak.en_attente, 'ticket')} en attente le ${day(peak.jour)}`} height={260} option={option}
      note="Tickets créés et pas encore résolus une première fois, en fin de journée" summary="Évolution du nombre de tickets en attente"
      columns={['Jour', 'Créés', 'Résolus', 'En attente']} rows={rows.map((r) => [day(r.jour, true), r.crees, r.resolus, r.en_attente])} />
  )
}
