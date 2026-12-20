import { CircleAlert, CircleCheck, CircleHelp, ExternalLink, TriangleAlert, type LucideIcon } from 'lucide-react'
import { useMemo } from 'react'
import { baseOption, ChartPanel, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { PageHeader } from '../components/Shell'
import { Failure, Figure, HEAD, Panel, ROW, TD, Th, Waiting } from '../components/ui'
import { useLive, useMeta } from '../lib/api'
import { count, dateTime, duration, plural, time } from '../lib/format'

type State = 'actif' | 'degrade' | 'arrete' | 'inconnu'
interface Component { nom: string; role: string; etat: State; preuve: string; lien: string | null; duree_ms: number }
interface Data {
  mesure_le: string; composants: Component[]
  traitements: { job: string; debut: string; fin: string; etat: string; lignes: number | null }[]
  erreurs: { job: string; le: string; message: string }[]
  jour: { erreurs: number; traitements: number; renouvellements: number }
  evenements: { recus: number; rejetes: number; retard_median: number | null; retard_p95: number | null }
  lots: { lot: number; le: string; evenements: number; duree_ms: number; retard_s: number | null }[]
  liens: Record<string, string | null>
}
const STATES: Record<State, [string, LucideIcon, string]> = {
  actif: ['Fonctionne', CircleCheck, 'text-brand'], degrade: ['Dégradé', TriangleAlert, 'text-warn'],
  arrete: ['Arrêté', CircleAlert, 'text-critical'], inconnu: ['Non mesuré', CircleHelp, 'text-ink-3'],
}
const JOBS: Record<string, string> = {
  bronze_batch: 'Ingestion des fichiers', quality_batch: 'Contrôles de qualité', silver_batch: 'Nettoyage (Silver)', gold: 'Calcul Gold complet', gold_tables: 'Tables d’analyse', gold_cube: 'Cube et indicateurs',
  gold_streaming: 'Gold après le flux', gold_streaming_complet: 'Gold complet après le flux', ml_train: 'Entraînement', ml_predict: 'Prédictions', ml_forecast: 'Prévision de charge', ml_drift: 'Surveillance de la dérive',
  ml_explain: 'Document d’explication', ml_explore: 'Recherche de réglages', ml_holdout: 'Évaluation réservée', ml_promote: 'Mise en service', catalog: 'Catalogue', retention: 'Purge des données', dag_complet: 'Chaîne Airflow complète',
  stream_renouvellement: 'Renouvellement de Spark',
}
const seconds = (s: number | null) => s == null ? '—' : s < 90 ? `${Math.round(s)} s` : duration(s / 3600)

export function Supervision() {
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>('/supervision')
  return (
    <>
      <PageHeader title="Supervision" updated={dataUpdatedAt} lead="Un composant est déclaré en marche seulement si une opération réelle vient de réussir. Un port ouvert ne suffit pas." />
      {error && !data ? <Failure error={error} retry={refetch} /> : !data
        ? <div className="space-y-4"><Waiting title="Chaîne temps réel" kind="text" rows={6} /><div className="grid gap-4 xl:grid-cols-2"><Waiting title="Retard du flux" /><Waiting title="Traitements" kind="table" /></div></div>
        : <Content data={data} />}
    </>
  )
}

function Content({ data }: { data: Data }) {
  const by = Object.fromEntries(data.composants.map((c) => [c.nom, c]))
  const fresh = useMeta().data?.fraicheur
  const last = (job: string) => data.traitements.find((t) => t.job === job && t.etat === 'success')
  const e = data.evenements
  return (
    <div className="space-y-4">
      <Panel title="Chaîne temps réel" note="Dans l’ordre où circule un ticket">
        <ol className="grid gap-px overflow-hidden border-y border-line bg-line md:grid-cols-4">
          {['PostgreSQL', 'Debezium', 'Kafka', 'Spark'].map((n, i) => <li key={n} className="bg-surface p-4"><Part component={by[n]} step={i + 1} /></li>)}
        </ol>
        <div className="px-4 pt-3.5 pb-1 font-semibold">Services autour</div>
        <ul className="grid gap-x-6 gap-y-4 px-4 pt-1 pb-4 md:grid-cols-3">{['Airflow', 'MLflow', 'Grafana'].map((n) => <li key={n}><Part component={by[n]} /></li>)}</ul>
      </Panel>
      <div className="grid gap-x-8 gap-y-4 px-1 py-1 sm:grid-cols-2 lg:grid-cols-5">
        <Figure label="Dernier événement reçu" value={fresh?.dernier_evenement ? time(fresh.dernier_evenement) : '—'}>{fresh?.dernier_evenement && dateTime(fresh.dernier_evenement)}</Figure>
        <Figure label="Événements en 24 h" value={count(e.recus)}>{plural(e.rejetes, 'rejeté')}</Figure>
        <Figure label="Retard médian" value={seconds(e.retard_median)}>95 % en moins de {seconds(e.retard_p95)}</Figure>
        <Figure label="Dernier entraînement" value={last('ml_train') ? dateTime(last('ml_train')!.fin) : '—'}>Dernière chaîne complète : {last('dag_complet') ? dateTime(last('dag_complet')!.fin) : 'aucune'}</Figure>
        <Figure label="Échecs en 24 h" value={<span className={data.jour.erreurs ? 'text-warn' : ''}>{count(data.jour.erreurs)}</span>}>sur {plural(data.jour.traitements, 'traitement')}, {plural(data.jour.renouvellements, 'renouvellement')}</Figure>
      </div>
      <div className="grid gap-4 xl:grid-cols-2"><Lag data={data} /><Jobs data={data} /></div>
      <Panel title="Derniers échecs" note="Un échec suivi d’une réussite du même traitement a été repris automatiquement ou corrigé">
        {data.erreurs.length === 0 ? <p className="px-4 pb-4 text-ink-2">Aucun échec enregistré.</p> : (
          <ul className="border-t border-line text-sm">{data.erreurs.map((x) => { const after = data.traitements.find((t) => t.job === x.job); return (
            <li key={x.job + x.le} className="grid gap-x-4 gap-y-0.5 border-b border-line px-4 py-2 last:border-0 md:grid-cols-[220px_130px_minmax(0,1fr)_150px]">
              <span className="font-medium">{JOBS[x.job] ?? x.job}</span><span className="text-ink-3">{dateTime(x.le)}</span><span className="truncate text-ink-2" title={x.message}>{x.message}</span>
              <span className={after?.etat === 'success' ? 'text-ink-2' : 'text-warn'}>{after?.etat === 'success' ? 'Réussi depuis' : 'Toujours en échec'}</span></li>) })}</ul>)}
      </Panel>
      {data.liens.streamlit && <p className="px-1 text-ink-2">En cas de problème avec cette interface, l’ancien tableau de bord reste disponible : <a href={data.liens.streamlit} target="_blank" rel="noreferrer" className="font-medium text-brand underline underline-offset-2">ouvrir Streamlit</a>.</p>}
    </div>
  )
}

function Part({ component: c, step }: { component: Component; step?: number }) {
  const [label, Icon, tone] = STATES[c.etat]
  return (
    <div className="min-w-0">
      <div className="flex items-center justify-between gap-2">
        <p className="font-semibold">{step && <span className="mr-1.5 text-ink-3">{step}.</span>}{c.nom}</p>
        <span className={`inline-flex items-center gap-1.5 text-sm font-medium ${tone}`}><Icon size={15} aria-hidden="true" />{label}</span>
      </div>
      <p className="text-sm text-ink-3">{c.role}</p>
      <p className="mt-1.5 text-sm text-ink-2">{c.preuve}</p>
      {c.lien && c.etat !== 'arrete' && <a href={c.lien} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-sm font-medium text-brand hover:underline">Ouvrir {c.nom}<ExternalLink size={13} aria-hidden="true" /></a>}
    </div>
  )
}

function Lag({ data }: { data: Data }) {
  const rows = data.lots
  const option = useMemo(() => ({
    ...baseOption, legend: undefined, grid: { left: 4, right: 12, top: 14, bottom: 2, containLabel: true },
    tooltip: { ...tooltip, formatter: (items: { dataIndex: number }[]) => { const l = rows[items[0].dataIndex]; return `<b>Lot ${l.lot}, ${dateTime(l.le)}</b><br>${plural(l.evenements, 'événement')}<br>Retard ${seconds(l.retard_s)}<br>Traité en ${Math.round(l.duree_ms / 1000)} s` } },
    xAxis: { ...xAxis, data: rows.map((l) => time(l.le)) }, yAxis: { ...yAxis, axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => `${count(v)} s` } },
    series: [{ name: 'Retard', type: 'bar', barMaxWidth: 10, data: rows.map((l) => l.retard_s == null ? null : Math.round(l.retard_s)), itemStyle: { color: SERIES.teal, borderRadius: [2, 2, 0, 0] } }],
  }), [rows])
  return <ChartPanel title="Retard du flux, lot par lot" note={`Temps entre un événement et son arrivée dans Silver, sur les ${rows.length} derniers lots. Un arrêt du flux se voit comme un pic à la reprise.`} option={option} height={300} summary="Retard par lot"
    columns={['Lot', 'Fin', 'Événements', 'Retard', 'Durée']} rows={[...rows].reverse().map((l) => [l.lot, dateTime(l.le), l.evenements, seconds(l.retard_s), `${Math.round(l.duree_ms / 1000)} s`])} />
}

function Jobs({ data }: { data: Data }) {
  const rows = [...data.traitements].sort((a, b) => +new Date(b.fin) - +new Date(a.fin))
  return (
    <Panel title="Dernière exécution de chaque traitement">
      <div className="max-h-[320px] overflow-auto" tabIndex={0}><table className="w-full text-sm">
        <thead className="sticky top-0"><tr className={HEAD}><Th>Traitement</Th><Th>Fin</Th><Th right>Durée</Th><Th right>Lignes</Th><Th>État</Th></tr></thead>
        <tbody>{rows.map((t) => (
          <tr key={t.job} className={ROW}><td className={`${TD} font-medium`}>{JOBS[t.job] ?? t.job}</td><td className={`${TD} whitespace-nowrap text-ink-2`}>{dateTime(t.fin)}</td>
            <td className={`${TD} text-right whitespace-nowrap`}>{seconds((+new Date(t.fin) - +new Date(t.debut)) / 1000)}</td><td className={`${TD} text-right`}>{count(t.lignes)}</td><td className={`${TD} ${t.etat === 'success' ? 'text-ink-2' : 'font-medium text-warn'}`}>{t.etat === 'success' ? 'Réussi' : 'Échec'}</td></tr>))}</tbody>
      </table></div>
    </Panel>
  )
}
