import { ArrowRight, TrendingDown, TrendingUp } from 'lucide-react'
import { useMemo, type ReactNode } from 'react'
import { Link } from 'react-router'
import { baseOption, ChartPanel, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { FilterMenu } from '../components/FilterMenu'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { TicketTable } from '../components/TicketTable'
import { Empty, Failure, Panel, Waiting } from '../components/ui'
import { useMeta, useOverview, type Anomaly, type Overview as Data } from '../lib/api'
import { count, day, percent, plural, points, time } from '../lib/format'
import { LEVEL_ORDER, LEVELS } from '../lib/levels'
import { useFilters } from '../lib/useFilters'

const PERIODS = [{ value: 7, label: '7 jours' }, { value: 30, label: '30 jours' }, { value: 90, label: '90 jours' }]

export function Overview() {
  const { params, set } = useFilters()
  const { data: meta } = useMeta()
  const days = PERIODS.some((p) => p.value === Number(params.get('days'))) ? Number(params.get('days')) : 30
  const categories = params.getAll('category')
  const priorities = params.getAll('priority')
  const scope = new URLSearchParams([
    ...categories.map((c) => ['category', c]), ...priorities.map((p) => ['priority', p])]).toString()
  const { data, error, refetch, dataUpdatedAt } = useOverview(`days=${days}${scope && `&${scope}`}`)
  return (
    <>
      <PageHeader title="Vue d’ensemble" updated={dataUpdatedAt}>
        <FilterMenu label="Catégorie" options={meta?.categories ?? []} value={categories} onChange={(v) => set({ category: v })} />
        <FilterMenu label="Priorité" options={meta?.priorites ?? []} value={priorities} onChange={(v) => set({ priority: v })} />
        <Segmented label="Période" options={PERIODS} value={days} onChange={(v) => set({ days: String(v) })} />
      </PageHeader>
      {error && !data ? <Failure error={error} retry={refetch} />
        : !data ? <Loading /> : <Content data={data} scope={scope} />}
    </>
  )
}

const Loading = () => (
  <div className="space-y-4" aria-busy="true" aria-label="Chargement">
    <Waiting kind="text" rows={5} />
    <div className="grid gap-4 min-[87.5rem]:grid-cols-[minmax(0,1fr)_312px]">
      <Waiting title="À traiter en premier" kind="table" rows={8} /><Waiting title="Échéances d’ici 12 heures" height={150} />
    </div>
    <div className="grid gap-4 lg:grid-cols-2"><Waiting title="Tickets créés et résolus" /><Waiting title="Respect du SLA par jour d’échéance" /></div>
  </div>
)

function Content({ data: d, scope }: { data: Data; scope: string }) {
  const alerts = (level?: string) => `/alertes?${new URLSearchParams([
    ...new URLSearchParams(scope), ...(level ? [['level', level]] : [])])}`
  return (
    <div className="space-y-4">
      <Situation data={d} alerts={alerts} />
      <div className="grid gap-4 min-[87.5rem]:grid-cols-[minmax(0,1fr)_312px]">
        <Panel title="À traiter en premier" note="Tickets encore dans les délais, du plus au moins urgent"
          action={<Link to={alerts()} className="inline-flex items-center gap-1 font-medium whitespace-nowrap text-brand hover:text-brand-deep">
            Toute la file<ArrowRight size={14} aria-hidden="true" /></Link>}>
          {d.prioritaires.length ? <TicketTable tickets={d.prioritaires} compact />
            : <Empty title="Aucun ticket à risque élevé">Les tickets ouverts sont dans les délais et peu exposés.</Empty>}
        </Panel>
        <div className="grid content-start gap-4 md:grid-cols-2 min-[87.5rem]:grid-cols-1">
          <Deadlines data={d} />
          <Unusual items={d.anomalies} day={d.periode.fin} />
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <FlowChart data={d} />
        <SlaChart data={d} />
      </div>
      <Categories data={d} />
    </div>
  )
}

function Situation({ data: d, alerts }: { data: Data; alerts: (level?: string) => string }) {
  const { file, sla } = d
  const delta = sla.taux != null && sla.taux_precedent != null ? sla.taux - sla.taux_precedent : null
  return (
    <Panel>
      <h2 className="sr-only">Situation actuelle</h2>
      <div className="grid gap-x-8 gap-y-5 px-5 pt-5 pb-4 sm:grid-cols-3 lg:grid-cols-[1.7fr_1fr_1fr_1.2fr]">
        <div className="sm:col-span-3 lg:col-span-1">
          <p className="text-ink-2">Tickets à traiter avant l’échéance</p>
          <p className="mt-1 flex items-baseline gap-3">
            <span className="text-[44px] leading-none font-semibold tracking-tight">{count(file.a_traiter)}</span>
            <span className="text-ink-2">
              {file.niveaux.immediate
                ? <>dont <strong className="font-semibold text-warn">{plural(file.niveaux.immediate, 'immédiat')}</strong></>
                : 'aucun n’exige une action immédiate'}
            </span>
          </p>
        </div>
        <Figure label="Déjà hors délai" value={count(file.niveaux.hors_delai)} tone={file.niveaux.hors_delai ? 'text-critical' : ''}>
          sans première réponse
        </Figure>
        <Figure label="Tickets ouverts" value={count(file.ouverts)}>
          {plural(file.non_affectes, 'non affecté')}
        </Figure>
        <Figure label={`SLA respecté sur ${d.periode.jours} jours`} value={percent(sla.taux, 1)}>
          {delta == null ? plural(sla.echeances, 'échéance') : (
            <span className="inline-flex items-center gap-1">
              {delta !== 0 && (delta > 0 ? <TrendingUp size={13} aria-hidden="true" /> : <TrendingDown size={13} aria-hidden="true" />)}
              {points(delta)}, contre {percent(sla.taux_precedent, 1)} avant
            </span>
          )}
        </Figure>
      </div>
      {file.ouverts > 0 && (
        <div className="border-t border-line px-5 py-3.5">
          <div className="flex h-2.5 gap-0.5" aria-hidden="true">
            {LEVEL_ORDER.filter((l) => file.niveaux[l]).map((l) => (
              <span key={l} className={`min-w-1 first:rounded-l-full last:rounded-r-full ${LEVELS[l].fill}`}
                style={{ flexGrow: file.niveaux[l], flexBasis: 0 }} />
            ))}
          </div>
          <ul className="mt-2.5 flex flex-wrap gap-x-6 gap-y-1.5">
            {LEVEL_ORDER.map((l) => (
              <li key={l}>
                <Link to={alerts(l)} className="group inline-flex items-center gap-2 text-ink-2 hover:text-ink">
                  <span className={`size-2.5 rounded-[3px] ${LEVELS[l].fill}`} aria-hidden="true" />
                  <span className="group-hover:underline">{LEVELS[l].label}</span>
                  <strong className="font-semibold text-ink">{count(file.niveaux[l])}</strong>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  )
}

const Figure = ({ label, value, tone = '', children }: { label: string; value: string; tone?: string; children: ReactNode }) => (
  <div className="lg:border-l lg:border-line lg:pl-6">
    <p className="text-ink-2">{label}</p>
    <p className={`mt-1 text-2xl leading-8 font-semibold tracking-tight ${tone}`}>{value}</p>
    <p className="text-xs text-ink-3">{children}</p>
  </div>
)

function Deadlines({ data }: { data: Data }) {
  const slots = data.echeances
  const option = useMemo(() => {
    const now = Date.now()
    const bar = { type: 'bar', stack: 'e', barMaxWidth: 16 }
    return {
      ...baseOption, tooltip, yAxis: { ...yAxis, minInterval: 1, splitNumber: 3 },
      xAxis: { ...xAxis, data: slots.map((s) => time(now + s.heure * 3.6e6)), axisLabel: { color: '#55605c', interval: 2 } },
      series: [
        { ...bar, name: 'À risque', data: slots.map((s) => s.a_risque), itemStyle: { color: SERIES.attention, borderColor: '#fff', borderWidth: 1 } },
        { ...bar, name: 'Autres', data: slots.map((s) => s.autres), itemStyle: { color: SERIES.neutral, borderColor: '#fff', borderWidth: 1 } },
      ],
    }
  }, [slots])
  const total = slots.reduce((n, s) => n + s.a_risque + s.autres, 0)
  return (
    <ChartPanel title="Échéances d’ici 12 heures" note={`${plural(total, 'ticket')} sans première réponse`} height={150}
      option={option} summary={`${total} échéances dans les 12 prochaines heures`}
      columns={['Dans', 'À risque', 'Autres']} rows={slots.map((s) => [`${s.heure} à ${s.heure + 1} h`, s.a_risque, s.autres])} />
  )
}

function Unusual({ items, day: last }: { items: Anomaly[]; day: string }) {
  return (
    <Panel title="Écarts inhabituels" note={`${day(last, true)}, comparé aux 8 mêmes jours de semaine précédents`}>
      <ul className="space-y-2.5 px-4 pb-4">
        {items.length === 0 && <li className="text-ink-2">Volumes et dépassements dans la normale pour toutes les catégories.</li>}
        {items.slice(0, 4).map((a) => (
          <li key={a.categorie + a.mesure} className="border-l-2 border-warn-strong pl-3">
            <p className="font-medium">{a.categorie} : {a.mesure === 'volume'
              ? `${plural(a.valeur, 'ticket')} créés` : `${percent(a.valeur)} de dépassements`}</p>
            <p className="text-xs text-ink-3">Habituellement {a.mesure === 'volume' ? count(a.habituel) : percent(a.habituel)}</p>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

const lineMarks = (color: string) => ({
  type: 'line', symbol: 'circle', symbolSize: 8, lineStyle: { width: 2, color },
  itemStyle: { color, borderColor: '#fff', borderWidth: 2 },
})

function FlowChart({ data }: { data: Data }) {
  const s = data.series
  const option = useMemo(() => ({
    ...baseOption, tooltip, yAxis, xAxis: { ...xAxis, data: s.map((p) => day(p.jour)) },
    series: [
      { name: 'Créés', type: 'bar', data: s.map((p) => p.crees), itemStyle: { color: SERIES.neutral, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 20 },
      { ...lineMarks(SERIES.teal), name: 'Résolus', data: s.map((p) => p.resolus), showSymbol: s.length <= 7 },
    ],
  }), [s])
  const { crees, resolus } = data.flux
  const gap = crees - resolus
  return (
    <ChartPanel title={gap > 0 ? `${plural(gap, 'ticket créé', 'tickets créés')} de plus que résolus` : gap < 0
      ? `${plural(-gap, 'ticket résolu', 'tickets résolus')} de plus que créés` : 'Autant de tickets résolus que créés'}
      note={`${count(crees)} créés, ${count(resolus)} premières résolutions sur ${data.periode.jours} jours`}
      option={option} summary={`Tickets créés et résolus par jour : ${crees} créés, ${resolus} résolus`}
      columns={['Jour', 'Créés', 'Résolus']} rows={s.map((p) => [day(p.jour, true), p.crees, p.resolus])} />
  )
}

function SlaChart({ data }: { data: Data }) {
  const s = data.series
  const average = data.sla.taux
  const option = useMemo(() => ({
    ...baseOption, legend: undefined, grid: { left: 4, right: 56, top: 12, bottom: 2, containLabel: true },
    tooltip: { ...tooltip, valueFormatter: (v: number | null) => percent(v, 1) },
    xAxis: { ...xAxis, data: s.map((p) => day(p.jour)) },
    yAxis: { ...yAxis, min: 0, max: 1, interval: 0.25, axisLabel: { color: '#55605c', formatter: (v: number) => percent(v) } },
    series: [{
      ...lineMarks(SERIES.teal), name: 'SLA respecté', data: s.map((p) => p.taux), showSymbol: s.length <= 7,
      areaStyle: { color: SERIES.teal, opacity: 0.08 },
      markLine: average == null ? undefined : {
        symbol: 'none', silent: true, data: [{ yAxis: average }], lineStyle: { color: '#3a4643', width: 1.5, type: [6, 4] },
        label: { formatter: `Moyenne\n${percent(average, 1)}`, position: 'end', color: '#3a4643', fontSize: 11, lineHeight: 14 } },
    }],
  }), [s, average])
  return (
    <ChartPanel title="Respect du SLA par jour d’échéance"
      note={`${count(data.sla.depassements)} dépassements sur ${count(data.sla.echeances)} échéances`}
      option={option} summary={`Taux de respect du SLA par jour, ${percent(average, 1)} sur la période`}
      columns={['Jour', 'SLA respecté', 'Échéances', 'Dépassements']}
      rows={s.map((p) => [day(p.jour, true), percent(p.taux, 1), p.echeances, p.depassements])} />
  )
}

function Categories({ data }: { data: Data }) {
  const rows = data.categories
  const total = rows.reduce((n, c) => n + c.depassements, 0)
  const top = Math.max(1, ...rows.map((c) => c.depassements))
  return (
    <Panel title="Où se concentrent les dépassements" note={`${count(total)} dépassements sur ${data.periode.jours} jours, par catégorie`}>
      {rows.length === 0 ? <Empty title="Aucune échéance sur cette période" /> : (
        <div className="overflow-x-auto pb-1" tabIndex={0} role="region" aria-label="Dépassements par catégorie">
          <table className="w-full min-w-[620px] text-sm">
            <thead>
              <tr className="border-y border-line bg-canvas text-left text-xs text-ink-3">
                {['Catégorie', 'Dépassements', 'Part du total', 'SLA respecté', 'Échéances', 'Tickets créés'].map((h, i) => (
                  <th key={h} scope="col" className={`px-4 py-2 font-medium ${i > 1 ? 'text-right' : ''}`}>{h}</th>))}
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.categorie} className="border-b border-line last:border-0">
                  <td className="w-36 px-4 py-2.5 font-medium">{c.categorie}</td>
                  <td className="px-4">
                    <span className="flex items-center gap-3">
                      <span className="h-2 rounded-r-[4px] bg-[#00897b]" style={{ width: `${(c.depassements / top) * 70}%` }} aria-hidden="true" />
                      {count(c.depassements)}
                    </span>
                  </td>
                  <td className="px-4 text-right">{percent(total ? c.depassements / total : null)}</td>
                  <td className="px-4 text-right">{percent(c.taux, 1)}</td>
                  <td className="px-4 text-right text-ink-2">{count(c.echeances)}</td>
                  <td className="px-4 text-right text-ink-2">{count(c.crees)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}
