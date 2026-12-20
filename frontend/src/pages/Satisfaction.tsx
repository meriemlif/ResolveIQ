import { useMemo } from 'react'
import { baseOption, ChartPanel, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { Choice, Empty, Failure, HEAD, Panel, ROW, TD, Th, Waiting } from '../components/ui'
import { useLive, useMeta } from '../lib/api'
import { count, decimal, month, percent, plural } from '../lib/format'
import { useFilters } from '../lib/useFilters'

interface Opinion { clients: number; reponses: number; note: number | null; csat: number | null; taux_reponse: number | null; marge: number | null }
interface Data {
  depuis: string; ensemble: Opinion; notes: { note: number; reponses: number }[]
  mois: (Opinion & { mois: string })[]; categories: (Opinion & { categorie: string })[]; sla: (Opinion & { depasse: number })[]
  delai_et_sla: (Opinion & { delai: string; depasse: number })[]; reouverture_et_sla: (Opinion & { rouvert: boolean; depasse: number })[]
}
const PERIODS = [{ value: 3, label: '3 mois' }, { value: 12, label: '12 mois' }, { value: 24, label: 'Tout' }]
// Du mécontentement à la satisfaction, gris au milieu : un avis neutre n'a pas de couleur.
const MARKS = ['#a84a08', '#e2985a', '#c9d1cc', '#5fb3a6', '#0b766b']

export function Satisfaction() {
  const { params, set } = useFilters()
  const { data: meta } = useMeta()
  const months = PERIODS.some((p) => p.value === Number(params.get('months'))) ? Number(params.get('months')) : 12
  const category = params.get('category')
  const query = new URLSearchParams({ months: String(months), ...(category && { category }) })
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>(`/satisfaction?${query}`)
  return (
    <>
      <PageHeader title="Satisfaction client" updated={dataUpdatedAt}>
        <Choice label="Catégorie" all="Toutes les catégories" value={category} onChange={(v) => set({ category: v })} options={(meta?.categories ?? []).map((c) => [c, c] as const)} />
        <Segmented label="Période" options={PERIODS} value={months} onChange={(v) => set({ months: String(v) })} />
      </PageHeader>
      {error && !data ? <Failure error={error} retry={refetch} /> : !data
        ? <div className="space-y-4"><Waiting kind="text" rows={5} /><div className="grid gap-4 xl:grid-cols-2"><Waiting title="Note selon le délai" /><Waiting title="Évolution de la note" /></div></div>
        : data.ensemble.reponses === 0 ? <Panel><Empty title="Aucun avis sur cette période" /></Panel>
        : (
          <div className="space-y-4">
            <Distribution data={data} />
            <div className="grid gap-4 xl:grid-cols-2"><Delay data={data} /><Months data={data} /></div>
            <div className="grid gap-4 xl:grid-cols-[minmax(0,6fr)_minmax(0,5fr)]"><Categories data={data} /><Reopened data={data} /></div>
            <p className="px-1 text-xs text-ink-3">Ces écarts décrivent des associations. Ils ne prouvent pas qu’un facteur cause l’autre, et les clients qui répondent peuvent différer de ceux qui ne répondent pas.</p>
          </div>
        )}
    </>
  )
}

function Distribution({ data: { ensemble: e, notes, depuis } }: { data: Data }) {
  return (
    <Panel>
      <div className="p-5">
        <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-3">
          <p className="text-lg leading-7 font-medium">{percent(e.csat)} des clients qui ont répondu sont satisfaits <span className="text-ink-3">(note de 4 ou 5)</span></p>
          <p className="text-ink-2"><strong className="text-xl font-semibold tracking-tight text-ink">{decimal(e.note, 2)}</strong> sur 5 en moyenne</p>
        </div>
        <div className="mt-4 flex gap-0.5">
          {notes.map((n) => <span key={n.note} className="h-11 min-w-px first:rounded-l-md last:rounded-r-md" style={{ flexGrow: n.reponses, flexBasis: 0, background: MARKS[n.note - 1] }} />)}
        </div>
        <ul className="mt-2.5 flex flex-wrap gap-x-7 gap-y-1.5 text-sm">
          {notes.map((n) => (
            <li key={n.note} className="inline-flex items-center gap-2"><span className="size-2.5 rounded-[3px]" style={{ background: MARKS[n.note - 1] }} aria-hidden="true" />
              Note {n.note} <strong className="font-semibold">{percent(n.reponses / e.reponses)}</strong><span className="text-ink-3">{count(n.reponses)} avis</span></li>))}
        </ul>
        <p className="mt-4 text-sm text-ink-2">{plural(e.reponses, 'réponse')} pour {plural(e.clients, 'ticket')} résolus au moins une fois depuis {month(depuis, true)}, soit un taux de réponse de {percent(e.taux_reponse, 1)}.</p>
      </div>
    </Panel>
  )
}

const errorBars = (points: ((Opinion & { x: number }) | null)[], color: string) => ({
  // Intervalle de confiance à 95 % dessiné comme un segment épais et translucide.
  type: 'line', silent: true, data: [], symbol: 'none',
  markLine: { symbol: 'none', silent: true, animation: false, label: { show: false }, lineStyle: { color, width: 2, opacity: .4, type: 'solid' },
    data: points.filter((p) => p?.note != null).map((p) => [{ coord: [p!.x, p!.note! - p!.marge!] }, { coord: [p!.x, p!.note! + p!.marge!] }]) },
})

function Delay({ data }: { data: Data }) {
  const delays = [...new Set(data.delai_et_sla.map((d) => d.delai))].sort()
  const find = (delai: string, depasse: number) => data.delai_et_sla.find((d) => d.delai === delai && d.depasse === depasse)
  // En dessous de 30 réponses, la moyenne est trop instable pour être tracée.
  const keep = (o?: Opinion) => (o && o.reponses >= 30 ? o : null)
  const option = useMemo(() => {
    const line = (name: string, depasse: number, color: string) => {
      const found = delays.map((d, x) => { const o = keep(find(d, depasse)); return o && { ...o, x } })
      return [{ name, type: 'line', data: found.map((o) => o?.note ?? null), symbol: 'circle', symbolSize: 10, lineStyle: { width: 2, color }, itemStyle: { color, borderColor: '#fff', borderWidth: 2 } }, errorBars(found, color)]
    }
    return {
      ...baseOption, legend: { ...(baseOption.legend as object), data: ['Délai respecté', 'Délai dépassé'] },
      tooltip: { ...tooltip, formatter: (items: { dataIndex: number }[]) => {
        const d = delays[items[0].dataIndex]
        return `<b>${d.slice(3)}</b><br>${[0, 1].map((k) => { const o = find(d, k); return o ? `${k ? 'Dépassé' : 'Respecté'} : ${decimal(o.note, 2)} (${count(o.reponses)} réponses)` : '' }).filter(Boolean).join('<br>')}`
      } },
      xAxis: { ...xAxis, data: delays.map((d) => d.slice(3)) }, yAxis: { ...yAxis, min: 1, max: 5, interval: 1 },
      series: [...line('Délai respecté', 0, SERIES.teal), ...line('Délai dépassé', 1, SERIES.attention)],
    }
  }, [data])
  const [ok, late] = [data.sla.find((s) => s.depasse === 0), data.sla.find((s) => s.depasse === 1)]
  return (
    <ChartPanel title={ok?.note != null && late?.note != null ? `${decimal(ok.note - late.note)} point d’écart entre délai respecté et dépassé` : 'Note selon le délai'}
      note="Note moyenne selon la durée de résolution, avec son intervalle à 95 %. Groupes de moins de 30 réponses masqués." option={option} height={270}
      summary="Note moyenne selon le délai de résolution et le respect du SLA" columns={['Délai', 'Respecté', 'Réponses', 'Dépassé', 'Réponses']}
      rows={delays.map((d) => { const [a, b] = [find(d, 0), find(d, 1)]; return [d.slice(3), decimal(a?.note, 2), count(a?.reponses ?? 0), decimal(b?.note, 2), count(b?.reponses ?? 0)] })} />
  )
}

function Months({ data }: { data: Data }) {
  const rows = data.mois
  const option = useMemo(() => {
    const points = rows.map((r, x) => ({ ...r, x }))
    const values = points.flatMap((p) => p.note == null ? [] : [p.note - p.marge!, p.note + p.marge!])
    return {
      ...baseOption, legend: undefined, grid: { left: 4, right: 14, top: 14, bottom: 2, containLabel: true },
      tooltip: { ...tooltip, formatter: (items: { dataIndex: number }[]) => { const r = rows[items[0].dataIndex]; return `<b>${month(r.mois, true)}</b><br>Note ${decimal(r.note, 2)} (± ${decimal(r.marge, 2)})<br>${percent(r.csat)} de satisfaits<br>${count(r.reponses)} réponses` } },
      xAxis: { ...xAxis, data: rows.map((r) => month(r.mois)) },
      yAxis: { ...yAxis, min: Math.floor(Math.min(...values) * 2) / 2, max: Math.min(5, Math.ceil(Math.max(...values) * 2) / 2), interval: .5, axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => decimal(v) } },
      series: [{ name: 'Note', type: 'line', data: rows.map((r) => r.note), symbol: 'circle', symbolSize: 9, lineStyle: { width: 2, color: SERIES.teal }, itemStyle: { color: SERIES.teal, borderColor: '#fff', borderWidth: 2 } }, errorBars(points, SERIES.teal)],
    }
  }, [rows])
  const low = rows.reduce((a, b) => (b.note ?? 9) < (a.note ?? 9) ? b : a, rows[0])
  return (
    <ChartPanel title={`Point bas en ${month(low.mois, true)} : ${decimal(low.note, 2)} sur 5`} note="Note moyenne par mois de création du ticket. L’axe ne part pas de 1, pour rendre les écarts lisibles." option={option} height={270}
      summary="Évolution mensuelle de la note" columns={['Mois', 'Note', 'Satisfaits', 'Réponses', 'Taux de réponse']}
      rows={rows.map((r) => [month(r.mois), decimal(r.note, 2), percent(r.csat), count(r.reponses), percent(r.taux_reponse)])} />
  )
}

function Categories({ data }: { data: Data }) {
  const rows = [...data.categories].sort((a, b) => (a.note ?? 0) - (b.note ?? 0))
  return (
    <Panel title="Par catégorie" note="De la note la plus basse à la plus haute">
      <div className="overflow-x-auto"><table className="w-full min-w-[480px] text-sm">
        <thead><tr className={HEAD}><Th>Catégorie</Th><Th>Satisfaits</Th><Th right>Note</Th><Th right>Réponses</Th><Th right>Taux de réponse</Th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.categorie} className={ROW}>
            <td className={`${TD} font-medium`}>{r.categorie}</td>
            <td className={TD}><span className="flex items-center gap-3"><span className="h-2 w-28 rounded-r-[4px] bg-sunken"><span className="block h-full rounded-r-[4px] bg-[#00897b]" style={{ width: `${(r.csat ?? 0) * 100}%` }} /></span>{percent(r.csat)}</span></td>
            <td className={`${TD} text-right whitespace-nowrap`}>{decimal(r.note, 2)} <span className="text-ink-3">± {decimal(r.marge, 2)}</span></td>
            <td className={`${TD} text-right`}>{count(r.reponses)}</td><td className={`${TD} text-right text-ink-2`}>{percent(r.taux_reponse)}</td>
          </tr>))}</tbody>
      </table></div>
    </Panel>
  )
}

function Reopened({ data }: { data: Data }) {
  const at = (rouvert: boolean, depasse: number) => data.reouverture_et_sla.find((r) => r.rouvert === rouvert && r.depasse === depasse)
  return (
    <Panel title="Réouverture et délai" note="Note moyenne sur 5 ; le second chiffre est le nombre de réponses">
      <table className="w-full table-fixed border-separate border-spacing-1 px-3 pb-3">
        <thead className="text-xs text-ink-3"><tr><th className="w-28" /><th scope="col" className="font-medium">Délai respecté</th><th scope="col" className="font-medium">Délai dépassé</th></tr></thead>
        <tbody>{[false, true].map((rouvert) => (
          <tr key={String(rouvert)}><th scope="row" className="text-left text-sm font-medium">{rouvert ? 'Rouvert' : 'Jamais rouvert'}</th>
            {[0, 1].map((depasse) => { const c = at(rouvert, depasse); return (
              <td key={depasse} className="h-20 rounded-md bg-canvas text-center">
                <span className="block text-xl font-semibold">{c && c.reponses >= 30 ? decimal(c.note, 2) : '—'}</span><span className="text-xs text-ink-3">{plural(c?.reponses ?? 0, 'réponse')}</span>
              </td>) })}
          </tr>))}</tbody>
      </table>
    </Panel>
  )
}
