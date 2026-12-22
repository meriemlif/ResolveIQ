import { RotateCcw } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { baseOption, ChartPanel, SERIES, tooltip, yAxis } from '../components/Chart'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { Choice, Failure, HEAD, Panel, Th, Waiting } from '../components/ui'
import { useLive } from '../lib/api'
import { count, decimal, percent, plural, points } from '../lib/format'
import { useFilters } from '../lib/useFilters'

interface Outcome {
  seuil: number; vp: number; fp: number; fn: number; vn: number; precision: number; recall: number; f1: number
  signales: number; signales_par_jour: number; cout: number; tient_dans_capacite: boolean
}
interface Projection { en_attente: number; signales: number; depassements_attendus_signales: number; depassements_attendus_total: number }
interface Strategy {
  strategie: string; capacite_heure: number; interventions: number; depassements_evites: number; depassements_total: number
  precision_interventions: number; part_evitee: number
}
interface Data {
  modele: { nom: string; version: string }; jeux: string[]; seuil_actuel: number; seuil_simule: number
  hypotheses: { capacite: number; cout_fn: number; cout_fp: number; rappel_cible: number; precision_cible: number }
  historique: { jeu: string; jours: number; tickets: number; actuel: Outcome; courbe: Outcome[]; scenarios: (Outcome & { scenario: string })[] }
  projection: { actuel: Projection; simule: Projection }; priorisation: Strategy[]
}
interface Version { jeu: string; modele: string; version: string; seuil: number; precision: number; recall: number }

const SETS: Record<string, string> = { validation: 'Validation', test: 'Test récent', réserve: 'Historique réservé' }
const SCENARIOS: Record<string, (h: Data['hypotheses']) => string> = {
  rappel: (h) => `Manquer moins de ${percent(1 - h.rappel_cible)} des dépassements`,
  precision: (h) => `Au moins ${percent(h.precision_cible)} d’alertes justifiées`,
  f1: () => 'Équilibrer les deux erreurs', cout: () => 'Coût hypothétique minimal',
  capacite: (h) => `Premier seuil sous ${h.capacite} alertes/j en moyenne`,
  cout_capacite: (h) => `Coût minimal sous ${h.capacite} alertes/j en moyenne`,
}

/** Valeur stabilisée : le serveur n'est interrogé qu'après la fin du geste. */
function useSettled<T>(value: T, delay = 250) {
  const [settled, setSettled] = useState(value)
  useEffect(() => { const t = setTimeout(() => setSettled(value), delay); return () => clearTimeout(t) }, [value])
  return settled
}

export function Simulator() {
  const { params, set } = useFilters()
  const [draft, setDraft] = useState<Record<string, string>>(() => Object.fromEntries([...params]))
  const keys = ['seuil', 'capacite', 'cout_fn', 'cout_fp', 'jeu']
  const query = new URLSearchParams(keys.filter((k) => draft[k]).map((k) => [k, draft[k]])).toString()
  const settled = useSettled(query)
  useEffect(() => { if (keys.some((k) => (params.get(k) ?? '') !== (draft[k] ?? ''))) set(Object.fromEntries(keys.map((k) => [k, draft[k] || null]))) }, [settled])
  const { data, error, refetch } = useLive<Data>(`/simulateur?${settled}`)
  const change = (next: Record<string, string>) => setDraft((d) => ({ ...d, ...next }))
  return (
    <>
      <PageHeader title="Simulateur" lead="À partir de quel risque faut-il alerter l’équipe ? Un seuil bas détecte plus de dépassements mais multiplie les fausses alertes. Rien de ce que vous changez ici ne modifie le modèle en service." />
      {error && !data ? <Failure error={error} retry={refetch} /> : !data ? (
        <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]"><Waiting title="Réglages" kind="text" rows={12} /><Waiting title="Ce qu’aurait donné ce seuil" kind="table" rows={8} /></div>
      ) : <Content data={data} draft={draft} change={change} reset={() => setDraft({})} />}
    </>
  )
}

function Content({ data, draft, change, reset }: { data: Data; draft: Record<string, string>; change: (n: Record<string, string>) => void; reset: () => void }) {
  const threshold = draft.seuil ? Number(draft.seuil) : data.seuil_actuel
  // La courbe contient déjà les 101 seuils : le curseur répond sans attendre le serveur.
  const now = data.historique.actuel
  const next = data.historique.courbe[Math.round(threshold * 100)]
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      <Controls data={data} threshold={threshold} draft={draft} change={change} reset={reset} />
      <div className="min-w-0 space-y-8">
        <section className="space-y-4">
          <Heading letter="A" title="Ce qu’aurait donné ce seuil">
            {SETS[data.historique.jeu]} : {count(data.historique.tickets)} tickets dont l’issue est connue, sur {count(data.historique.jours)} jours.
            {data.historique.jeu === 'validation'
              ? ' Les scénarios sont choisis sur ces périodes. Les résultats servent au réglage.'
              : ' Historique déjà consulté. Ne pas ajuster le seuil sur ces résultats.'}
          </Heading>
          <TradeOff now={now} next={next} />
          <div className="grid gap-4 min-[87.5rem]:grid-cols-2">
            <Errors data={data} threshold={threshold} onPick={(s) => change({ seuil: s.toFixed(2) })} />
            <Curve data={data} next={next} />
          </div>
          <div className="grid gap-4 min-[87.5rem]:grid-cols-2"><Confusion next={next} /><Table data={data} now={now} next={next} /></div>
          <Capacity data={data} next={next} />
          <Decision />
        </section>
        <section className="space-y-4">
          <Heading letter="B" title="Ce que ce seuil signalerait aujourd’hui">
            Tickets encore ouverts : leur issue est inconnue. Les dépassements sont une estimation, jamais un résultat.
          </Heading>
          <Today data={data} threshold={threshold} />
        </section>
      </div>
    </div>
  )
}

const Heading = ({ letter, title, children }: { letter: string; title: string; children: ReactNode }) => (
  <header className="flex gap-3">
    <span className="grid size-7 shrink-0 place-items-center rounded-md bg-ink font-semibold text-white" aria-hidden="true">{letter}</span>
    <div><h2 className="text-lg leading-7 font-semibold tracking-tight">{title}</h2><p className="max-w-3xl text-ink-2">{children}</p></div>
  </header>
)

function Controls({ data, threshold, draft, change, reset }: {
  data: Data; threshold: number; draft: Record<string, string>; change: (n: Record<string, string>) => void; reset: () => void
}) {
  const h = data.hypotheses
  const moved = Object.values(draft).some(Boolean)
  const number = (key: string, label: string, value: number, unit: string, max: number, min = 0) => (
    <label className="flex items-center justify-between gap-3">
      <span className="text-sm">{label}</span>
      <span className="flex shrink-0 items-center gap-1.5 text-sm whitespace-nowrap text-ink-3">
        <input type="number" min={min} max={max} value={draft[key] ?? value} onChange={(e) => {
          const v = e.target.value
          if (v === '' || (Number(v) >= min && Number(v) <= max)) change({ [key]: v })
        }} className="h-8 w-[4.5rem] rounded-md border border-line-strong px-2 text-right text-base text-ink" />{unit}
      </span>
    </label>
  )
  return (
    <Panel className="lg:sticky lg:top-4">
      <div className="space-y-5 p-4">
        <div>
          <div className="flex items-baseline justify-between">
            <label htmlFor="seuil" className="font-semibold">Seuil d’alerte</label>
            <output htmlFor="seuil" className="text-2xl font-semibold tracking-tight">{percent(threshold)}</output>
          </div>
          <div className="relative mt-2">
            <input id="seuil" type="range" min={0} max={1} step={0.01} value={threshold} onChange={(e) => change({ seuil: e.target.value })}
              className="relative z-10 w-full accent-brand" aria-describedby="seuil-aide" />
            <span className="absolute top-full h-1.5 w-0.5 bg-ink" style={{ left: `calc(8px + ${data.seuil_actuel} * (100% - 16px))` }} aria-hidden="true" />
          </div>
          <p id="seuil-aide" className="mt-2.5 text-xs text-ink-3">Alerter dès que le risque à la création atteint cette valeur. Repère : {percent(data.seuil_actuel)}, seuil en service.</p>
        </div>
        <fieldset>
          <legend className="mb-1.5 font-semibold">Partir d’un objectif</legend>
          <div className="space-y-1">
            {data.historique.scenarios.filter((s) => SCENARIOS[s.scenario]).map((s) => {
              const on = Math.abs(s.seuil - threshold) < .005
              return (
                <button key={s.scenario} aria-pressed={on} onClick={() => change({ seuil: s.seuil.toFixed(2) })}
                  className={`flex min-h-8 w-full items-center justify-between gap-2 rounded-md px-2.5 py-1 text-left text-sm ${on ? 'bg-brand-wash font-medium text-brand-deep' : 'hover:bg-sunken'}`}>
                  {SCENARIOS[s.scenario](h)}<span className="text-ink-3">{percent(s.seuil)}</span>
                </button>
              )
            })}
          </div>
          <p className="mt-1.5 text-xs text-ink-3">Seuils calculés sur la validation seulement, puis mesurés ici. Sur une période plus chargée, l’objectif peut ne plus être tenu.</p>
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="mb-1.5 font-semibold">Hypothèses</legend>
          {number('capacite', 'Interventions', h.capacite, 'par jour', 500, 1)}
          {number('cout_fn', 'Coût d’un oubli', h.cout_fn, 'points', 1000)}
          {number('cout_fp', 'Coût fausse alerte', h.cout_fp, 'points', 1000)}
          <p className="text-xs text-ink-3">Coûts fictifs, à fixer avec le métier.</p>
        </fieldset>
        <label className="block">
          <span className="mb-1.5 block font-semibold">Données d’évaluation</span>
          <Choice label="Données d’évaluation" value={draft.jeu || data.historique.jeu} onChange={(v) => change({ jeu: v ?? '' })}
            options={data.jeux.map((j) => [j, SETS[j]] as const)} />
        </label>
        <button onClick={reset} disabled={!moved} className="inline-flex items-center gap-1.5 font-medium text-brand disabled:text-ink-3">
          <RotateCcw size={14} aria-hidden="true" />Revenir aux réglages en service
        </button>
      </div>
    </Panel>
  )
}

/** Deux questions, deux barres : que rate-t-on, et combien d'alertes sont inutiles ? */
function TradeOff({ now, next }: { now: Outcome; next: Outcome }) {
  const breaches = next.vp + next.fn
  const widest = Math.max(breaches, next.signales, now.signales)
  const bar = (good: number, bad: number, color: string, height: string) => (
    <div className="flex gap-0.5" style={{ width: `${((good + bad) / widest) * 100}%` }}>
      <span className={`${height} min-w-px rounded-l-[4px] bg-[#00897b]`} style={{ flexGrow: good, flexBasis: 0 }} />
      <span className={`${height} min-w-px rounded-r-[4px]`} style={{ flexGrow: bad, flexBasis: 0, background: color }} />
    </div>
  )
  const changed = now.seuil !== next.seuil
  const missed = next.fn - now.fn
  const noise = next.fp - now.fp
  return (
    <Panel>
      <div className="p-4">
        <p className="text-lg leading-7 font-medium" aria-live="polite">
          {!changed ? <>Le seuil en service détecte {percent(now.recall)} des dépassements ; {percent(now.precision)} de ses alertes sont justifiées.</>
            : <>Par rapport au seuil en service : {plural(Math.abs(missed), 'dépassement')} {missed > 0 ? 'manqués en plus' : 'détectés en plus'}, {plural(Math.abs(noise), 'fausse alerte', 'fausses alertes')} {noise > 0 ? 'en plus' : 'en moins'}.</>}
        </p>
        <div className="mt-4 space-y-5">
          <div>
            <p className="mb-1.5 font-semibold">{count(breaches)} dépassements réels</p>
            {bar(next.vp, next.fn, SERIES.attention, 'h-7')}
            <p className="mt-1.5 flex flex-wrap gap-x-6 text-sm">
              <Key color="#00897b">{count(next.vp)} détectés à temps ({percent(next.recall, 1)})</Key>
              <Key color={SERIES.attention}>{count(next.fn)} non détectés</Key>
            </p>
          </div>
          <div>
            <p className="mb-1.5 font-semibold">{count(next.signales)} alertes envoyées à l’équipe</p>
            {bar(next.vp, next.fp, '#a9b6b0', 'h-7')}
            <p className="mt-1.5 flex flex-wrap gap-x-6 text-sm">
              <Key color="#00897b">{count(next.vp)} justifiées ({percent(next.precision, 1)})</Key>
              <Key color="#a9b6b0">{count(next.fp)} fausses alertes</Key>
            </p>
          </div>
        </div>
      </div>
    </Panel>
  )
}

const Key = ({ color, children }: { color: string; children: ReactNode }) => (
  <span className="inline-flex items-center gap-2"><span className="size-2.5 rounded-[3px]" style={{ background: color }} aria-hidden="true" />{children}</span>
)

const marker = (x: number, label: string, color: string, dashed = false, position = 'end') => ({
  xAxis: x, lineStyle: { color, width: dashed ? 1 : 1.5, type: dashed ? [4, 4] : 'solid' }, label: { formatter: label, color, position, fontSize: 11.5 } })

function Errors({ data, threshold, onPick }: { data: Data; threshold: number; onPick: (s: number) => void }) {
  const curve = data.historique.courbe
  const option = useMemo(() => {
    const line = (name: string, key: 'fp' | 'fn', color: string) => ({ name, type: 'line', showSymbol: false, lineStyle: { width: 2, color }, itemStyle: { color }, data: curve.map((p) => [p.seuil, p[key]]) })
    const same = Math.abs(threshold - data.seuil_actuel) < .005
    return {
      ...baseOption, grid: { left: 4, right: 14, top: 52, bottom: 22, containLabel: true },
      tooltip: { ...tooltip, formatter: (items: { data: number[]; seriesName: string }[]) => `<b>Seuil ${percent(items[0].data[0])}</b><br>${items.map((i) => `${i.seriesName} : ${count(i.data[1])}`).join('<br>')}` },
      xAxis: { ...yAxis, type: 'value', min: 0, max: 1, interval: .25, splitLine: { show: false }, name: 'Seuil d’alerte', nameLocation: 'middle', nameGap: 26, axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => percent(v) } },
      yAxis,
      series: [{ ...line('Fausses alertes', 'fp', '#7d8b86'), markLine: { symbol: 'none', silent: true, data: [
        ...(same ? [] : [marker(data.seuil_actuel, 'En service', '#55605c', true)]), marker(threshold, same ? 'En service' : 'Simulé', '#16201f')] } },
        line('Dépassements manqués', 'fn', SERIES.attention)],
    }
  }, [curve, threshold, data.seuil_actuel])
  return (
    <ChartPanel title="Les deux erreurs s’opposent" note="Baisser l’une augmente l’autre. Cliquez dans le graphique pour choisir un seuil." option={option} height={290}
      onPick={({ value }) => { const x = Number(value); if (x >= 0 && x <= 1) onPick(x) }} summary="Fausses alertes et dépassements non détectés selon le seuil"
      columns={['Seuil', 'Fausses alertes', 'Non détectés', 'Alertes par jour']} rows={curve.filter((_, i) => i % 5 === 0).map((p) => [percent(p.seuil), count(p.fp), count(p.fn), count(p.signales_par_jour)])} />
  )
}

function Curve({ data, next }: { data: Data; next: Outcome }) {
  const { courbe, actuel, tickets } = data.historique
  const base = (actuel.vp + actuel.fn) / tickets
  const option = useMemo(() => {
    const points = courbe.filter((p) => p.signales > 0)
    const dot = (p: Outcome, name: string, color: string, filled: boolean) => ({ name, type: 'scatter', data: [[p.recall, p.precision]], symbolSize: 13, z: 5,
      itemStyle: filled ? { color, borderColor: '#fff', borderWidth: 2 } : { color: '#fff', borderColor: color, borderWidth: 2 } })
    const axis = (name: string, gap: number) => ({ ...yAxis, min: 0, max: 1, interval: .25, name, nameLocation: 'middle', nameGap: gap, axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => percent(v) } })
    return {
      ...baseOption, grid: { left: 26, right: 14, top: 34, bottom: 22, containLabel: true },
      legend: { ...(baseOption.legend as object), data: next.seuil === actuel.seuil ? ['Seuil en service'] : ['Seuil en service', 'Seuil simulé'] },
      tooltip: { ...tooltip, trigger: 'item', formatter: ({ data: d, seriesName }: { data: number[]; seriesName: string }) => `<b>${seriesName}</b><br>Détecte ${percent(d[0], 1)} des dépassements<br>${percent(d[1], 1)} d’alertes justifiées` },
      xAxis: axis('Dépassements détectés (rappel)', 26), yAxis: { ...axis('Alertes justifiées (précision)', 40) },
      series: [{ name: 'Courbe précision-rappel', type: 'line', showSymbol: false, data: points.map((p) => [p.recall, p.precision]), lineStyle: { width: 2, color: SERIES.teal },
        markLine: { symbol: 'none', silent: true, data: [{ yAxis: base, lineStyle: { color: '#7d8b86', type: [4, 4] }, label: { position: 'insideStartBottom', formatter: `Sans modèle : ${percent(base)}`, color: '#55605c' } }] } },
        dot(actuel, 'Seuil en service', '#16201f', next.seuil !== actuel.seuil ? false : true), ...(next.seuil === actuel.seuil ? [] : [dot(next, 'Seuil simulé', SERIES.attention, true)])],
    }
  }, [courbe, next])
  return (
    <ChartPanel title={`${percent(next.precision, 1)} de précision pour ${percent(next.recall, 1)} de rappel`} note="Chaque point de la courbe est un seuil possible" option={option} height={290}
      summary="Courbe précision-rappel" columns={['Seuil', 'Précision', 'Rappel', 'F1']} rows={courbe.filter((_, i) => i % 5 === 0).map((p) => [percent(p.seuil), percent(p.precision, 1), percent(p.recall, 1), percent(p.f1, 1)])} />
  )
}

function Confusion({ next: p }: { next: Outcome }) {
  const total = p.vp + p.fp + p.fn + p.vn
  const cell = (n: number, title: string, note: string, style: string) => (
    <td className={`h-[84px] rounded-md px-3 align-middle ${style}`}>
      <span className="block text-xl leading-7 font-semibold">{count(n)}</span><span className="block text-sm font-medium">{title}</span><span className="block text-xs">{note}, {percent(n / total)}</span>
    </td>
  )
  return (
    <Panel title="Matrice de confusion" note="Répartition de tous les tickets au seuil simulé">
      <div className="px-4 pb-4">
        <table className="w-full table-fixed border-separate border-spacing-1 text-left">
          <thead className="text-xs text-ink-3"><tr><th className="w-16" /><th scope="col" className="font-medium">Alerte</th><th scope="col" className="font-medium">Pas d’alerte</th></tr></thead>
          <tbody>
            <tr><th scope="row" className="text-xs font-medium text-ink-3">Délai dépassé</th>
              {cell(p.vp, 'Intervention utile', 'Vrais positifs', 'bg-[#d3ebe5] text-brand-deep')}{cell(p.fn, 'Dépassement manqué', 'Faux négatifs', 'bg-warn-wash text-warn')}</tr>
            <tr><th scope="row" className="text-xs font-medium text-ink-3">Délai respecté</th>
              {cell(p.fp, 'Fausse alerte', 'Faux positifs', 'bg-sunken text-ink-2')}{cell(p.vn, 'Rien à signaler', 'Vrais négatifs', 'bg-canvas text-ink-2')}</tr>
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

function Table({ data, now, next }: { data: Data; now: Outcome; next: Outcome }) {
  const rate = (a: number, b: number) => points(b - a)
  const signed = (a: number, b: number) => `${b > a ? '+' : b < a ? '−' : ''}${count(Math.abs(b - a))}`
  const rows: [string, string, string, string][] = [
    ['Précision', percent(now.precision, 1), percent(next.precision, 1), rate(now.precision, next.precision)],
    ['Rappel', percent(now.recall, 1), percent(next.recall, 1), rate(now.recall, next.recall)],
    ['F1', percent(now.f1, 1), percent(next.f1, 1), rate(now.f1, next.f1)],
    ['Alertes par jour', count(now.signales_par_jour), count(next.signales_par_jour), signed(now.signales_par_jour, next.signales_par_jour)],
    ['Coût hypothétique', count(now.cout), count(next.cout), signed(now.cout, next.cout)],
  ]
  const same = now.seuil === next.seuil
  return (
    <Panel title={same ? 'Le seuil en service en chiffres' : 'En service et simulé'} note={`Coût = ${decimal(data.hypotheses.cout_fn, 0)} × oublis + ${decimal(data.hypotheses.cout_fp, 0)} × fausses alertes`}>
      <div className="overflow-x-auto"><table className="w-full text-sm">
        <thead><tr className={HEAD}><Th>Mesure</Th><Th right>Seuil {percent(now.seuil)}</Th>{!same && <><Th right>Seuil {percent(next.seuil)}</Th><Th right>Écart</Th></>}</tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r[0]} className="border-b border-line last:border-0"><td className="py-2 pl-4">{r[0]}</td><td className={`px-3 text-right last:pr-4 ${same ? 'font-semibold' : 'text-ink-2'}`}>{r[1]}</td>
            {!same && <><td className="px-3 text-right font-semibold">{r[2]}</td><td className="pr-4 pl-3 text-right text-ink-2">{r[3]}</td></>}</tr>))}</tbody>
      </table></div>
    </Panel>
  )
}

function Capacity({ data, next }: { data: Data; next: Outcome }) {
  const capacities = [...new Set(data.priorisation.map((s) => s.capacite_heure))]
  const [hourly, setHourly] = useState(capacities.includes(2) ? 2 : capacities[0] ?? 1)
  const rows = data.priorisation.filter((s) => s.capacite_heure === hourly)
  const cap = data.hypotheses.capacite
  const over = next.signales_par_jour > cap
  return (
    <Panel title="Quand l’équipe ne peut pas tout traiter" stack action={capacities.length > 1 && <Segmented label="Interventions par heure" value={hourly} onChange={setHourly} options={capacities.map((c) => ({ value: c, label: `${c} par heure` }))} />}
      note={over ? `Ce seuil produit ${count(next.signales_par_jour)} alertes par jour pour ${count(cap)} interventions possibles : il faut choisir lesquelles traiter d’abord.`
        : `En moyenne, ${decimal(next.signales_par_jour, 1)} alertes par jour pour ${count(cap)} places. Des pics restent possibles.`}>
      {rows.length === 0 ? <p className="px-4 pb-4 text-ink-2">Ordre de traitement non mesuré sur ce jeu.</p> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-sm">
          <thead><tr className={HEAD}><Th>Ordre de traitement</Th><Th>Interventions sur un ticket qui aurait dépassé</Th><Th right>Part des dépassements atteinte</Th></tr></thead>
          <tbody>{rows.map((s, i) => (
            <tr key={s.strategie} className="border-b border-line last:border-0">
              <td className={`py-2 pl-4 ${i === 0 ? 'font-semibold' : ''}`}>{s.strategie}</td>
              <td className="px-3"><span className="flex items-center gap-3">
                <span className="h-2.5 w-full max-w-72 rounded-r-[4px] bg-sunken"><span className={`block h-full rounded-r-[4px] ${i === 0 ? 'bg-[#00897b]' : 'bg-[#a9b6b0]'}`} style={{ width: `${s.precision_interventions * 100}%` }} /></span>
                <span className="whitespace-nowrap">{percent(s.precision_interventions, 1)} <span className="text-ink-3">({count(s.depassements_evites)} sur {count(s.interventions)})</span></span></span></td>
              <td className="pr-4 text-right">{percent(s.part_evitee, 1)}</td>
            </tr>))}</tbody>
        </table></div>
      )}
      <p className="border-t border-line px-4 py-2.5 text-xs text-ink-3">Simulation distincte du seuil initial, de 8 h à 20 h UTC, jusqu’à {hourly * 12} interventions par jour. Atteindre un ticket ne garantit pas que son délai aurait été tenu.</p>
    </Panel>
  )
}

/** Le choix déjà fait pour le modèle en service, mesuré une seule fois sur l'historique réservé. */
function Decision() {
  const { data } = useLive<{ evaluation: Version[]; jeux: string[] }>(`/modeles?jeu=${encodeURIComponent('réserve')}`)
  const found = (data?.jeux.includes('réserve') ? data.evaluation.filter((e) => e.jeu === 'réserve') : []).sort((a, b) => Number(a.version) - Number(b.version))
  if (found.length < 2) return null
  const [old, now] = [found[0], found.at(-1)!]
  return (
    <Panel title="Le compromis retenu pour le modèle en service" note={`De la version ${old.version} (seuil ${percent(old.seuil)}) à la version ${now.version} (seuil ${percent(now.seuil)}), sur l’historique réservé`}>
      <div className="grid gap-x-8 gap-y-3 px-4 pb-4 md:grid-cols-[auto_auto_minmax(0,1fr)]">
        {([['Alertes justifiées', old.precision, now.precision], ['Dépassements détectés', old.recall, now.recall]] as const).map(([label, a, b]) => (
          <div key={label}><p className="text-sm text-ink-2">{label}</p>
            <p className="text-xl font-semibold tracking-tight"><span className="text-ink-3">{percent(a, 1)}</span> → {percent(b, 1)}</p></div>
        ))}
        <p className="text-ink-2">Le modèle et le seuil ont changé ensemble. Une meilleure précision ne garantit pas un coût plus faible. Le risque actualisé sert à classer les dossiers, sans garantir le succès d’une intervention.</p>
      </div>
    </Panel>
  )
}

function Today({ data, threshold }: { data: Data; threshold: number }) {
  const { actuel: a, simule: s } = data.projection
  const pending = Math.abs(data.seuil_simule - threshold) > .005
  const row = (label: string, p: Projection) => (
    <div className="grid grid-cols-[110px_minmax(0,1fr)] items-center gap-3">
      <span className="text-sm">{label}</span>
      <div>
        <div className="relative h-6 rounded-r-[4px] bg-sunken">
          <span className="absolute inset-y-0 left-0 rounded-r-[4px] bg-[#b5dad2]" style={{ width: `${(p.signales / Math.max(1, p.en_attente)) * 100}%` }} />
          <span className="absolute inset-y-1.5 left-0 rounded-r-[3px] bg-[#0a564e]" style={{ width: `${(p.depassements_attendus_signales / Math.max(1, p.en_attente)) * 100}%` }} />
        </div>
        <p className="mt-1 text-sm text-ink-2"><strong className="font-semibold text-ink">{count(p.signales)}</strong> signalés, dont environ {count(p.depassements_attendus_signales)} dépassements attendus ; environ {count(p.depassements_attendus_total - p.depassements_attendus_signales)} resteraient sans alerte</p>
      </div>
    </div>
  )
  return (
    <Panel className={pending ? 'opacity-60' : ''}>
      <div className="space-y-4 p-4">
        <p className="font-semibold">{plural(a.en_attente, 'ticket')} en attente de réponse, dans les délais</p>
        {row(`En service (${percent(data.seuil_actuel)})`, a)}{data.seuil_simule !== data.seuil_actuel && row(`Simulé (${percent(data.seuil_simule)})`, s)}
        <p className="flex flex-wrap gap-x-6 text-xs text-ink-3"><Key color="#b5dad2">Tickets signalés</Key><Key color="#0a564e">Dépassements attendus parmi eux (estimation)</Key></p>
      </div>
    </Panel>
  )
}
