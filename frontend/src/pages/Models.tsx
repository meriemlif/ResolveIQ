import { ExternalLink } from 'lucide-react'
import { useMemo, useState } from 'react'
import { baseOption, ChartPanel, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { Failure, HEAD, Panel, ROW, TD, Th, Waiting } from '../components/ui'
import { useLive } from '../lib/api'
import { count, dateTime, day, decimal, month, percent, plural } from '../lib/format'
import { useFilters } from '../lib/useFilters'

interface Evaluation {
  jeu: string; modele: string; version: string; seuil: number; lignes: number; taux_depassement: number; accuracy: number; precision: number
  recall: number; f1: number; roc_auc: number; pr_auc: number; brier: number; ece: number; retenu: boolean
}
interface Point { seuil: number; vp: number; fp: number; fn: number; vn: number }
interface Candidate { role: string; version: string; seuil: number; lignes: number; precision: number; recall: number; f1: number; roc_auc: number; pr_auc: number; brier: number; ece: number; avis: string; calcule_le: string }
interface Data {
  actif: { name: string; version: string; threshold: number; trained_at: string; train_from: string; test_from: string; test_to: string; folds: [string, string][]; sizes: Record<string, number> }
  lien_mlflow: string | null; jeux: string[]; jeu: string; evaluation: Evaluation[]; courbes: Record<string, Point[]>
  calibration: { modele: string; tranche: number; lignes: number; score_moyen: number; frequence_observee: number }[]
  segments: { dimension: string; valeur: string; lignes: number; taux_depassement: number; precision: number; recall: number; roc_auc: number }[]
  importance: { variable: string; poids: number }[]; candidat: Candidate[]
}
const SETS: Record<string, [string, string]> = {
  validation: ['Validation', 'Trois périodes successives, utilisées pour choisir le modèle et son seuil.'],
  test: ['Test récent', 'Les 15 % de tickets les plus récents. Déjà consultés pendant la mise au point, ils ne sont plus un contrôle indépendant.'],
  réserve: ['Historique réservé', 'Un historique généré à part, mesuré une seule fois à la fin. C’est la mesure la plus fiable.'],
}

export function Models() {
  const { params, set } = useFilters()
  const view = params.get('vue') === 'derive' ? 'derive' : 'performance'
  return (
    <>
      <PageHeader title="Modèles">
        <Segmented label="Vue" value={view} onChange={(v) => set({ vue: v })} options={[{ value: 'performance', label: 'Performance' }, { value: 'derive', label: 'Dérive' }]} />
      </PageHeader>
      {view === 'derive' ? <Drift /> : <Performance jeu={params.get('jeu')} onSet={(v) => set({ jeu: v })} />}
    </>
  )
}

function Performance({ jeu, onSet }: { jeu: string | null; onSet: (v: string) => void }) {
  const { data, error, refetch } = useLive<Data>(`/modeles${jeu ? `?jeu=${encodeURIComponent(jeu)}` : ''}`)
  if (error && !data) return <Failure error={error} retry={refetch} />
  if (!data) return <div className="space-y-4"><Waiting kind="text" rows={5} /><div className="grid gap-4 xl:grid-cols-2"><Waiting title="Courbe ROC" /><Waiting title="Courbe précision-rappel" /></div></div>
  const set = data.evaluation.filter((e) => e.jeu === data.jeu)
  const kept = set.find((e) => e.retenu)!
  return (
    <div className="space-y-4">
      <Identity data={data} />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-1 pt-2">
        <Segmented label="Données d’évaluation" value={data.jeu} onChange={onSet} options={data.jeux.map((j) => ({ value: j, label: SETS[j][0] }))} />
        <p className="text-ink-2">{SETS[data.jeu][1]} {count(kept.lignes)} tickets, {percent(kept.taux_depassement, 1)} hors délai.</p>
      </div>
      <Comparison rows={set} />
      <div className="grid gap-4 xl:grid-cols-3">
        <Roc data={data} kept={kept} /><PrecisionRecall data={data} kept={kept} /><Calibration data={data} kept={kept} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2"><Segments data={data} kept={kept} /><Importance data={data} /></div>
      {data.candidat.length === 2 && <Candidates rows={data.candidat} />}
    </div>
  )
}

function Identity({ data: { actif: m, lien_mlflow } }: { data: Data }) {
  const at = (iso: string) => +new Date(iso)
  const [start, end] = [at(m.train_from), at(m.test_to)]
  const left = (iso: string) => `${((at(iso) - start) / (end - start)) * 100}%`
  const span = (a: string, b: string) => ({ left: left(a), width: `${((at(b) - at(a)) / (end - start)) * 100}%` })
  return (
    <Panel>
      <div className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div><h2 className="text-lg font-semibold tracking-tight">{m.name}, version {m.version}</h2>
            <p className="text-ink-2">En service. Alerte à partir de {percent(m.threshold)} de risque. Entraînée le {dateTime(m.trained_at)} sur {count(m.sizes.train)} tickets.</p></div>
          {lien_mlflow ? <a href={lien_mlflow} target="_blank" rel="noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong px-2.5 font-medium hover:bg-sunken">Expérience MLflow<ExternalLink size={14} aria-hidden="true" /></a>
            : <p className="text-sm text-ink-3">MLflow ne répond pas</p>}
        </div>
        <div className="mt-5" role="img" aria-label="Périodes d’apprentissage, de validation et de test">
          <div className="relative h-5 rounded bg-[#b5dad2]">
            {m.folds.map(([a, b]) => <span key={a} className="absolute inset-y-0 bg-[#3c9f92] ring-1 ring-white" style={span(a, b)} title={`Validation : ${day(a)} au ${day(b)}`} />)}
            <span className="absolute inset-y-0 rounded-r bg-ink-2 ring-1 ring-white" style={span(m.test_from, m.test_to)} />
          </div>
          <div className="mt-1 flex justify-between text-xs text-ink-3"><span>{day(m.train_from)} {m.train_from.slice(0, 4)}</span><span>{day(m.test_to)} {m.test_to.slice(0, 4)}</span></div>
        </div>
        <p className="mt-1 flex flex-wrap gap-x-6 text-xs text-ink-2">
          {[['#b5dad2', 'Apprentissage'], ['#3c9f92', 'Validations, toujours après ce qui a été appris'], ['#3a4643', 'Test']].map(([c, l]) => <span key={l} className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-[3px]" style={{ background: c }} />{l}</span>)}
        </p>
      </div>
    </Panel>
  )
}

const METRICS: [string, keyof Evaluation, string, boolean][] = [
  ['PR-AUC', 'pr_auc', 'Qualité du classement des dépassements, tous seuils confondus', true], ['ROC-AUC', 'roc_auc', 'Probabilité de bien ordonner un ticket en retard et un ticket à l’heure', true],
  ['Précision', 'precision', 'Part d’alertes justifiées', true], ['Rappel', 'recall', 'Part des dépassements détectés', true], ['F1', 'f1', 'Équilibre des deux', true],
  ['Exactitude', 'accuracy', 'Part de prédictions justes', true], ['Brier', 'brier', 'Erreur des probabilités, plus bas est mieux', false], ['ECE', 'ece', 'Écart de calibration, plus bas est mieux', false],
]

function Comparison({ rows }: { rows: Evaluation[] }) {
  const best = (k: keyof Evaluation, high: boolean) => { const v = rows.map((r) => r[k] as number); return high ? Math.max(...v) : Math.min(...v) }
  return (
    <Panel title="Comparaison avec les autres modèles et les références" note="La meilleure valeur de chaque colonne est en gras. À performance proche, le modèle explicable est préféré.">
      <div className="overflow-x-auto"><table className="w-full min-w-[860px] text-sm">
        <thead><tr className={HEAD}><Th>Modèle</Th>{METRICS.map(([l, k, hint]) => <Th key={k} right><abbr title={hint} className="no-underline">{l}</abbr></Th>)}<Th right>Seuil</Th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.modele} className={`${ROW} ${r.retenu ? 'bg-brand-wash/60' : ''}`}>
            <td className={`${TD} whitespace-nowrap ${r.retenu ? 'font-medium' : ''}`}>{r.modele}{r.retenu && <span className="ml-2 text-xs text-brand-deep">en service</span>}</td>
            {METRICS.map(([, k, , high]) => { const none = r.precision === 0 && ['precision', 'recall', 'f1'].includes(k); return <td key={k} className={`${TD} text-right ${!none && r[k] === best(k, high) ? 'font-semibold' : 'text-ink-2'}`}>{none ? '—' : decimal(r[k] as number, 3)}</td> })}
            <td className={`${TD} text-right text-ink-2`}>{r.precision === 0 ? '—' : percent(r.seuil)}</td>
          </tr>))}</tbody>
      </table></div>
    </Panel>
  )
}

const axis = (name: string, gap: number) => ({ ...yAxis, min: 0, max: 1, interval: .25, name, nameLocation: 'middle', nameGap: gap, axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => percent(v) } })
const square = { left: 26, right: 12, top: 10, bottom: 24, containLabel: true }

function curves(data: Data, kept: Evaluation, xy: (p: Point) => [number, number], active: [number, number]) {
  const others = Object.keys(data.courbes).filter((m) => m !== kept.modele)
  const line = (m: string, main: boolean) => ({ name: m, type: 'line', showSymbol: false, data: data.courbes[m].filter((p) => p.vp + p.fp > 0).map(xy), z: main ? 3 : 2, lineStyle: { width: main ? 2.5 : 1.5, color: main ? SERIES.teal : '#a9b6b0' }, itemStyle: { color: main ? SERIES.teal : '#a9b6b0' } })
  return [...others.map((m) => line(m, false)), ...(data.courbes[kept.modele] ? [line(kept.modele, true)] : []),
    { name: `Seuil en service`, type: 'scatter', data: [active], symbolSize: 12, z: 5, itemStyle: { color: SERIES.ink, borderColor: '#fff', borderWidth: 2 } }]
}
const hover = (x: string, y: string) => ({ ...tooltip, trigger: 'item', formatter: ({ seriesName, data: d }: { seriesName: string; data: number[] }) => `<b>${seriesName}</b><br>${x} ${percent(d[0], 1)}<br>${y} ${percent(d[1], 1)}` })

function Roc({ data, kept }: { data: Data; kept: Evaluation }) {
  const fpr = (p: Point) => p.fp / (p.fp + p.vn), tpr = (p: Point) => p.vp / (p.vp + p.fn)
  const points = data.courbes[kept.modele] ?? []
  const at = points[Math.round(kept.seuil * 100)]
  const option = useMemo(() => ({ ...baseOption, legend: undefined, grid: square, tooltip: hover('Fausses alertes', 'Détectés'), xAxis: axis('Tickets à l’heure signalés à tort', 26), yAxis: axis('Dépassements détectés', 42),
    series: [{ name: 'Hasard', type: 'line', silent: true, showSymbol: false, data: [[0, 0], [1, 1]], lineStyle: { color: '#c5cdc6', width: 1, type: [4, 4] } }, ...curves(data, kept, (p) => [fpr(p), tpr(p)], at ? [fpr(at), tpr(at)] : [0, 0])] }), [data, kept])
  return <ChartPanel title={`ROC-AUC ${decimal(kept.roc_auc, 3)}`} note="Vert : modèle en service. Gris : les autres." option={option} height={280} summary="Courbe ROC" columns={['Seuil', 'Faux positifs', 'Détectés']} rows={points.filter((_, i) => i % 5 === 0).map((p) => [percent(p.seuil), percent(fpr(p), 1), percent(tpr(p), 1)])} />
}

function PrecisionRecall({ data, kept }: { data: Data; kept: Evaluation }) {
  const recall = (p: Point) => p.vp / (p.vp + p.fn), precision = (p: Point) => p.vp / (p.vp + p.fp)
  const points = (data.courbes[kept.modele] ?? []).filter((p) => p.vp + p.fp > 0)
  const option = useMemo(() => ({ ...baseOption, legend: undefined, grid: square, tooltip: hover('Détectés', 'Justifiées'), xAxis: axis('Dépassements détectés', 26), yAxis: axis('Alertes justifiées', 42),
    series: [{ name: 'Sans modèle', type: 'line', silent: true, showSymbol: false, data: [[0, kept.taux_depassement], [1, kept.taux_depassement]], lineStyle: { color: '#c5cdc6', width: 1, type: [4, 4] } }, ...curves(data, kept, (p) => [recall(p), precision(p)], [kept.recall, kept.precision])] }), [data, kept])
  return <ChartPanel title={`PR-AUC ${decimal(kept.pr_auc, 3)}`} note="Pointillé : alerter au hasard." option={option} height={280} summary="Courbe précision-rappel" columns={['Seuil', 'Précision', 'Rappel']} rows={points.filter((_, i) => i % 5 === 0).map((p) => [percent(p.seuil), percent(precision(p), 1), percent(recall(p), 1)])} />
}

function Calibration({ data, kept }: { data: Data; kept: Evaluation }) {
  const rows = data.calibration.filter((c) => c.modele === kept.modele).sort((a, b) => a.tranche - b.tranche)
  const option = useMemo(() => ({ ...baseOption, legend: undefined, grid: square, tooltip: hover('Risque annoncé', 'Dépassements observés'), xAxis: axis('Risque annoncé', 26), yAxis: axis('Dépassements observés', 42),
    series: [{ name: 'Calibration parfaite', type: 'line', silent: true, showSymbol: false, data: [[0, 0], [1, 1]], lineStyle: { color: '#c5cdc6', width: 1, type: [4, 4] } },
      { name: kept.modele, type: 'line', symbol: 'circle', symbolSize: 9, data: rows.map((r) => [r.score_moyen, r.frequence_observee]), lineStyle: { width: 2, color: SERIES.teal }, itemStyle: { color: SERIES.teal, borderColor: '#fff', borderWidth: 2 } }] }), [rows])
  return <ChartPanel title={`${decimal(kept.ece * 100)} points d’écart de calibration`} note="Un risque annoncé de 60 % doit se réaliser 6 fois sur 10." option={option} height={280} summary="Calibration" columns={['Risque annoncé', 'Observé', 'Tickets']} rows={rows.map((r) => [percent(r.score_moyen, 1), percent(r.frequence_observee, 1), count(r.lignes)])} />
}

function Segments({ data, kept }: { data: Data; kept: Evaluation }) {
  const groups = [...new Set(data.segments.map((s) => s.dimension))]
  return (
    <Panel title="Où le modèle est moins bon" note={`Même seuil partout (${percent(kept.seuil)}). Le rappel baisse là où les dépassements sont rares.`}>
      <div className="overflow-x-auto"><table className="w-full min-w-[440px] text-sm">
        {groups.map((g) => (
          <tbody key={g}><tr className={HEAD}><Th>{g}</Th><Th right>Hors délai</Th><Th right>Précision</Th><Th>Rappel</Th><Th right>ROC-AUC</Th></tr>
            {data.segments.filter((s) => s.dimension === g).map((s) => (
              <tr key={s.valeur} className="border-b border-line last:border-0"><td className="py-1.5 pl-4">{g === 'Mois' ? month(s.valeur) : s.valeur}</td><td className="px-3 text-right text-ink-2">{percent(s.taux_depassement)}</td><td className="px-3 text-right">{percent(s.precision)}</td>
                <td className="px-3"><span className="flex items-center gap-2"><span className="h-2 w-20 rounded-r-[3px] bg-sunken"><span className="block h-full rounded-r-[3px] bg-[#3c9f92]" style={{ width: `${s.recall * 100}%` }} /></span>{percent(s.recall)}</span></td>
                <td className="pr-4 pl-3 text-right text-ink-2">{decimal(s.roc_auc, 3)}</td></tr>))}
          </tbody>))}
      </table></div>
    </Panel>
  )
}

const NAMES: Record<string, string> = {
  log_description: 'Longueur de la description', description_missing: 'Description absente', open_tickets: 'Tickets ouverts', arrivals_24h: 'Tickets reçus en 24 h',
  net_load_24h: 'Reçus moins résolus en 24 h', recent_breach_rate: 'Dépassements récents', recent_sla_usage: 'Part du délai utilisée récemment', off_hours: 'Hors horaires', is_weekend: 'Week-end',
}
const GROUPS: [RegExp, string][] = [[/^category_vec_/, 'Catégorie '], [/^channel_vec_/, 'Canal '], [/^initial_priority_vec_/, 'Priorité '], [/^hour_vec_/, 'Créé à '], [/^weekday_vec_/, 'Jour ']]
const DAYS = ['', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
function label(v: string) {
  const found = GROUPS.find(([r]) => r.test(v))
  if (!found) return NAMES[v] ?? v
  const value = v.replace(found[0], '').replace('telephone', 'téléphone')
  return found[1] + (found[1] === 'Créé à ' ? `${value} h (UTC)` : found[1] === 'Jour ' ? DAYS[Number(value)] ?? value : value)
}

function Importance({ data }: { data: Data }) {
  const top = Math.max(...data.importance.map((i) => Math.abs(i.poids)))
  return (
    <Panel title="Ce que le modèle a appris" note="Coefficients les plus forts de la régression, en log-odds et à échelle comparable. Ils décrivent le modèle, pas une cause.">
      <ul className="px-4 pb-4 text-sm">
        {data.importance.map((i) => { const width = `${(Math.abs(i.poids) / top) * 100}%`; return (
          <li key={i.variable} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_52px] items-center gap-3 border-t border-line py-1.5 first:border-0">
            <span>{label(i.variable)}</span>
            <span className="grid grid-cols-2"><span className="flex justify-end">{i.poids < 0 && <span className="h-2.5 rounded-l-[3px] bg-[#00897b]" style={{ width }} />}</span><span className="border-l border-line-strong">{i.poids > 0 && <span className="block h-2.5 rounded-r-[3px] bg-warn-strong" style={{ width }} />}</span></span>
            <span className="text-right text-ink-2">{i.poids > 0 ? '+' : '−'}{decimal(Math.abs(i.poids), 2)}</span>
          </li>) })}
      </ul>
    </Panel>
  )
}

function Candidates({ rows }: { rows: Candidate[] }) {
  return (
    <Panel title={`Dernier modèle candidat : ${rows[0].avis}`} note={`Le réentraînement quotidien produit un candidat, comparé ici au modèle en service sur ${count(rows[0].lignes)} tickets récents. La mise en service reste une décision humaine.`}>
      <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-sm">
        <thead><tr className={HEAD}><Th>Modèle</Th><Th right>PR-AUC</Th><Th right>ROC-AUC</Th><Th right>Précision</Th><Th right>Rappel</Th><Th right>F1</Th><Th right>Brier</Th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.role} className={ROW}><td className={`${TD} font-medium`}>{r.role === 'actif' ? 'En service' : 'Candidat'}, version {r.version}</td>
          {[r.pr_auc, r.roc_auc, r.precision, r.recall, r.f1, r.brier].map((v, i) => <td key={i} className={`${TD} text-right`}>{decimal(v, 3)}</td>)}</tr>)}</tbody>
      </table></div>
    </Panel>
  )
}

interface DriftVariable { famille: string; variable: string; psi: number; bruit_attendu: number; niveau: string; repartition: Record<string, [number, number]>; lignes_reference: number; lignes_recentes: number; debut: string; fin: string }
interface DriftData {
  variables: DriftVariable[]
  performance: { debut: string; fin: string; tickets: number; part_avec_verdict: number; taux_depassement: number; precision: number; recall: number; roc_auc: number; brier: number; ece: number; roc_auc_validation: number; niveau: string }[]
}
const DRIFT_NAMES: Record<string, string> = { ...NAMES, description_length: 'Longueur de la description', category: 'Catégorie', initial_priority: 'Priorité', channel: 'Canal', score: 'Risque annoncé par le modèle' }
const LEVEL: Record<string, [string, string]> = { stable: ['Stable', 'text-ink-2'], a_surveiller: ['À surveiller', 'text-warn'], derive: ['Forte dérive', 'text-warn font-semibold'] }

function Drift() {
  const { data, error, refetch } = useLive<DriftData>('/derive')
  const [open, setOpen] = useState<string>()
  if (error && !data) return <Failure error={error} retry={refetch} />
  if (!data) return <div className="grid gap-4 xl:grid-cols-2"><Waiting title="Ce qui a changé" kind="table" rows={10} /><Waiting title="Le modèle classe-t-il encore bien ?" /></div>
  const shifted = data.variables.filter((v) => v.niveau !== 'stable' && v.famille === 'variable')
  const current = data.variables.find((v) => v.variable === (open ?? data.variables[0]?.variable))!
  const weeks = data.performance.filter((w) => w.roc_auc != null)
  const aucs = weeks.map((w) => w.roc_auc)
  const ece = Math.max(...weeks.map((w) => w.ece))
  return (
    <div className="space-y-4">
      <div className="max-w-4xl px-1">
        <p className="text-lg leading-7 font-medium">{shifted.length ? `${plural(shifted.length, 'variable')} sur ${data.variables.filter((v) => v.famille === 'variable').length} ne ressemblent plus à la période d’apprentissage. Le classement des tickets, lui, tient encore.` : 'Les données récentes ressemblent à celles de l’apprentissage.'}</p>
        <p className="mt-1 text-ink-2">La plupart des tickets récents arrivent dans des conditions de charge que le modèle a rarement vues. Conséquence : l’ordre des tickets reste fiable (ROC-AUC de {decimal(Math.min(...aucs), 2)} à {decimal(Math.max(...aucs), 2)} selon la semaine), mais le pourcentage annoncé peut s’écarter de la réalité, jusqu’à {decimal(ece * 100, 0)} points en moyenne la semaine la moins bonne. Il faut lire les risques comme un ordre de priorité plus que comme une valeur exacte.</p>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Ce qui a changé" note={`${count(current.lignes_recentes)} tickets récents (${day(current.debut)} au ${day(current.fin)}) comparés à l’apprentissage. Cliquez sur une ligne pour voir la répartition.`}>
          <table className="w-full text-sm">
            <thead><tr className={HEAD}><Th>Variable</Th><Th right><abbr className="no-underline" title="Population Stability Index : 0 si les deux répartitions sont identiques">PSI</abbr></Th><Th>Constat</Th></tr></thead>
            <tbody>{data.variables.map((v) => (
              <tr key={v.variable} onClick={() => setOpen(v.variable)} className={`cursor-pointer border-b border-line last:border-0 hover:bg-brand-wash/50 ${v === current ? 'bg-brand-wash' : ''}`}>
                <td className={TD}><button aria-pressed={v === current} className="text-left font-medium">{DRIFT_NAMES[v.variable] ?? v.variable}</button>{v.famille === 'prediction' && <span className="ml-2 text-xs text-ink-3">prédiction</span>}</td>
                <td className={`${TD} text-right`}>{v.psi < .01 ? '< 0,01' : decimal(v.psi, 2)}</td><td className={`${TD} ${LEVEL[v.niveau][1]}`}>{LEVEL[v.niveau][0]}</td>
              </tr>))}</tbody>
          </table>
        </Panel>
        <div className="space-y-4"><Split variable={current} /><Weeks weeks={weeks} /></div>
      </div>
      <p className="px-1 text-xs text-ink-3">Repères usuels du PSI : moins de 0,1 stable, plus de 0,25 changement net. La surveillance informe ; elle ne relance aucun entraînement toute seule.</p>
    </div>
  )
}

function Split({ variable: v }: { variable: DriftVariable }) {
  const keys = Object.keys(v.repartition)
  const numeric = keys.every((k) => /^\d+$/.test(k))
  const names = keys.map((k) => !numeric ? k : Number(k) === 0 ? 'Plus bas' : Number(k) === keys.length - 1 ? 'Plus haut' : `${Number(k) + 1}`)
  const option = useMemo(() => ({
    ...baseOption, tooltip: { ...tooltip, axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22,32,31,.05)' } }, valueFormatter: (x: number) => percent(x, 1) },
    xAxis: { ...xAxis, data: names }, yAxis: { ...yAxis, splitNumber: 3, max: (v: { max: number }) => Math.min(1, Math.ceil(v.max * 10) / 10), axisLabel: { ...yAxis.axisLabel, formatter: (x: number) => percent(x) } },
    series: [['Apprentissage', 0, SERIES.neutral], ['Récent', 1, SERIES.teal]].map(([name, i, color]) => ({ name, type: 'bar', barMaxWidth: 22, barGap: '10%', data: keys.map((k) => v.repartition[k][i as number]), itemStyle: { color, borderRadius: [3, 3, 0, 0] } })),
  }), [v])
  return <ChartPanel title={DRIFT_NAMES[v.variable] ?? v.variable} note={numeric ? 'Part des tickets par tranche, de la valeur la plus basse à la plus haute vue à l’apprentissage' : 'Part des tickets par valeur'} option={option} height={200}
    summary="Répartition à l’apprentissage et récemment" columns={['Tranche', 'Apprentissage', 'Récent']} rows={keys.map((k, i) => [names[i], percent(v.repartition[k][0], 1), percent(v.repartition[k][1], 1)])} />
}

function Weeks({ weeks }: { weeks: DriftData['performance'] }) {
  const base = weeks[0]?.roc_auc_validation
  const option = useMemo(() => ({
    ...baseOption, tooltip: { ...tooltip, valueFormatter: (x: number) => decimal(x, 3) }, grid: { left: 4, right: 96, top: 34, bottom: 2, containLabel: true },
    xAxis: { ...xAxis, data: weeks.map((w) => day(w.debut)) }, yAxis: { ...yAxis, min: 0, max: 1, interval: .25, axisLabel: { ...yAxis.axisLabel, formatter: (x: number) => decimal(x, 2) } },
    series: [{ name: 'Classement (ROC-AUC)', type: 'line', symbol: 'circle', symbolSize: 8, data: weeks.map((w) => w.roc_auc), lineStyle: { width: 2, color: SERIES.teal }, itemStyle: { color: SERIES.teal, borderColor: '#fff', borderWidth: 2 },
      markLine: { symbol: 'none', silent: true, data: [{ yAxis: base }], lineStyle: { color: '#7d8b86', type: [4, 4] }, label: { formatter: `Validation\n${decimal(base, 2)}`, color: '#55605c', lineHeight: 14 } } },
      { name: 'Erreur de probabilité (ECE)', type: 'line', symbol: 'circle', symbolSize: 8, data: weeks.map((w) => w.ece), lineStyle: { width: 2, color: SERIES.attention }, itemStyle: { color: SERIES.attention, borderColor: '#fff', borderWidth: 2 } }],
  }), [weeks])
  return <ChartPanel title="Le modèle classe-t-il encore bien ?" note="Par semaine de création, pour les tickets dont l’issue est connue" option={option} height={220} summary="Performance hebdomadaire du modèle"
    columns={['Semaine du', 'Tickets', 'ROC-AUC', 'ECE', 'Précision', 'Rappel']} rows={weeks.map((w) => [day(w.debut), count(w.tickets), decimal(w.roc_auc, 3), decimal(w.ece, 3), percent(w.precision), percent(w.recall)])} />
}
