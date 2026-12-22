import { useMemo, useState } from 'react'
import { baseOption, ChartPanel, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { Segmented } from '../components/Segmented'
import { PageHeader } from '../components/Shell'
import { Empty, Failure, Panel, Th, Waiting } from '../components/ui'
import { useLive } from '../lib/api'
import { count, dateTime, day, decimal, percent } from '../lib/format'
import { shade } from './Analysis'

interface Evaluation { jeu: string; methode: string; grain: 'heure' | 'jour'; horizon: string; mae: number; rmse: number; wape: number; retenue: boolean }
interface Data {
  origine: string | null; seuil_forte_charge: number; couverture_test: number
  jours: { jour: string; prevu: number; bas: number; haut: number; forte_charge: boolean; methode: string }[]
  heures: { heure: string; prevu: number; methode: string }[]
  suivi: { jour: string; reel: number; prevu: number }[]
  evaluation: Evaluation[]
}
const SELECTION = 'Sélection par horizon'

export function Forecast() {
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>('/prevision')
  return (
    <>
      <PageHeader title="Prévision de charge" updated={dataUpdatedAt} lead={data?.jours.length
        ? `Du ${day(data.jours[0].jour)} au ${day(data.jours[data.jours.length - 1].jour)} · Prévision publiée sur sept jours, journées entières comprises.`
        : 'Volume attendu et marge d’erreur sur la période publiée.'} />
      {error && !data ? <Failure error={error} retry={refetch} /> : !data
        ? <div className="space-y-4"><Waiting title="Tickets attendus par jour" height={260} /><div className="grid gap-4 xl:grid-cols-2"><Waiting title="Prévu et réel" /><Waiting title="Fiabilité des méthodes" kind="table" /></div></div>
        : !data.jours.length ? <Panel><Empty title="Aucune prévision publiée" /></Panel> : <Content data={data} />}
    </>
  )
}

function Content({ data }: { data: Data }) {
  return (
    <div className="space-y-4">
      <Week data={data} />
      <Hours data={data} />
      <Followed data={data} />
      <Methods data={data} />
    </div>
  )
}

function Week({ data }: { data: Data }) {
  const { jours, seuil_forte_charge: busy } = data
  const option = useMemo(() => ({
    ...baseOption, legend: undefined, grid: { left: 4, right: 92, top: 20, bottom: 2, containLabel: true },
    tooltip: { ...tooltip, axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22,32,31,.05)' } }, formatter: (items: { dataIndex: number }[]) => { const j = jours[items[0].dataIndex]; return `<b>${day(j.jour, true)}</b><br>${count(j.prevu)} tickets attendus<br>entre ${count(j.bas)} et ${count(j.haut)}` } },
    xAxis: { ...xAxis, data: jours.map((j) => day(j.jour, true)) }, yAxis,
    series: [
      { type: 'bar', stack: 'i', silent: true, barMaxWidth: 34, barCategoryGap: '12%', data: jours.map((j) => j.bas), itemStyle: { color: 'transparent' } },
      { type: 'bar', stack: 'i', silent: true, barMaxWidth: 34, barCategoryGap: '12%', data: jours.map((j) => j.haut - j.bas), itemStyle: { color: '#d5e6e1', borderRadius: 5 } },
      { type: 'scatter', symbolSize: 13, data: jours.map((j) => ({ value: j.prevu, itemStyle: { color: j.forte_charge ? SERIES.attention : SERIES.teal } })), itemStyle: { borderColor: '#fff', borderWidth: 2 },
        label: { show: true, position: 'top', distance: 4, formatter: ({ dataIndex }: { dataIndex: number }) => count(jours[dataIndex].prevu), color: '#16201f', fontWeight: 600, fontSize: 12, backgroundColor: '#d5e6e1', padding: [1, 0] },
        markLine: { symbol: 'none', silent: true, data: [{ yAxis: busy }], lineStyle: { color: SERIES.attention, type: [5, 4] }, label: { formatter: `Forte charge\n${count(busy)} par jour`, color: '#a84a08', fontSize: 12, lineHeight: 15 } } },
    ],
  }), [jours, busy])
  const total = jours.reduce((n, j) => n + j.prevu, 0)
  const heavy = jours.filter((j) => j.forte_charge)
  const possible = jours.filter((j) => !j.forte_charge && j.haut >= busy).length
  return (
    <ChartPanel height={270} option={option}
      title={`Environ ${count(total)} tickets en 7 jours${heavy.length ? `, forte charge le ${heavy.map((j) => day(j.jour, true)).join(', ')}` : ', sans jour de forte charge prévu'}`}
      note={`Prévision faite le ${dateTime(data.origine!)}. Barre claire : intervalle visé à 80 %, qui a contenu le volume réel ${percent(data.couverture_test)} des jours de test.${possible ? ` Le seuil de forte charge reste possible ${possible > 1 ? `${possible} jours` : 'un jour'}.` : ''}`}
      summary="Tickets attendus par jour avec leur intervalle" columns={['Jour', 'Prévu', 'Bas', 'Haut']} rows={jours.map((j) => [day(j.jour, true), count(j.prevu), count(j.bas), count(j.haut)])}>
      <p className="mt-3 text-xs text-ink-3">Forte charge : le dixième le plus chargé des 90 derniers jours. La prévision prolonge les habitudes récentes ; elle ne connaît ni les promotions ni les incidents à venir.</p>
    </ChartPanel>
  )
}

function Hours({ data }: { data: Data }) {
  const hourOf = (iso: string) => Number(new Intl.DateTimeFormat('fr-FR', { hour: 'numeric', timeZone: 'UTC' }).format(new Date(iso)).replace(/\D/g, ''))
  const top = Math.max(...data.heures.map((h) => h.prevu))
  // Un afflux isolé d'une semaine passée est repris par la moyenne : il faut le dire, pas le cacher.
  const peak = data.heures.reduce((a, b) => (b.prevu > a.prevu ? b : a), data.heures[0])
  const same = data.heures.filter((h) => hourOf(h.heure) === hourOf(peak.heure) && h !== peak).map((h) => h.prevu).sort((a, b) => a - b)
  const odd = peak.prevu > 3 * (same[Math.floor(same.length / 2)] ?? Infinity)
  return (
    <Panel title="Quand prévoir du renfort" note="Tickets attendus par heure (UTC)">
      <div className="overflow-x-auto px-4 pb-4" tabIndex={0} role="region" aria-label="Tickets attendus par heure">
        <table className="w-full min-w-[820px] table-fixed border-separate border-spacing-0.5 text-center text-xs">
          <thead><tr className="text-ink-3"><th className="w-24" />{Array.from({ length: 24 }, (_, h) => <th key={h} scope="col" className="font-normal">{h}</th>)}</tr></thead>
          <tbody>{data.jours.map((j) => (
            <tr key={j.jour}><th scope="row" className="text-left text-sm font-medium">{day(j.jour, true)}</th>
              {data.heures.filter((h) => h.heure.slice(0, 10) === j.jour).sort((a, b) => a.heure.localeCompare(b.heure)).map((h) => (
                <td key={h.heure} title={`${hourOf(h.heure)} h : ${decimal(h.prevu)} tickets`} className="h-7 rounded-[3px]" style={shade(h.prevu / top * .999, 'teal')}>{Math.round(h.prevu)}</td>))}
            </tr>))}</tbody>
        </table>
      </div>
      {odd && <p className="border-t border-line px-4 py-2.5 text-sm text-ink-2">Le pic du {day(peak.heure.slice(0, 10), true)} à {hourOf(peak.heure)} h vient d’un afflux exceptionnel d’une semaine récente, que la méthode prolonge. À confirmer avant de renforcer l’équipe sur ce créneau.</p>}
    </Panel>
  )
}

function Followed({ data }: { data: Data }) {
  const rows = data.suivi
  const option = useMemo(() => ({
    ...baseOption, tooltip: { ...tooltip, valueFormatter: (v: number) => count(v) }, xAxis: { ...xAxis, boundaryGap: false, data: rows.map((r) => day(r.jour)) }, yAxis,
    series: [
      { name: 'Réel', type: 'line', showSymbol: false, data: rows.map((r) => r.reel), lineStyle: { width: 2, color: SERIES.ink }, itemStyle: { color: SERIES.ink } },
      { name: 'Prévu la veille', type: 'line', showSymbol: false, data: rows.map((r) => r.prevu), lineStyle: { width: 2, color: SERIES.teal, type: [5, 4] }, itemStyle: { color: SERIES.teal } },
    ],
  }), [rows])
  const gap = rows.reduce((n, r) => n + Math.abs(r.reel - r.prevu), 0) / Math.max(1, rows.reduce((n, r) => n + r.reel, 0))
  return (
    <ChartPanel title={`${percent(gap)} d’écart moyen pour le lendemain`} note="Volume prévu la veille et volume réel, sur les 60 derniers jours" option={option} height={240}
      summary="Volumes prévus et réels" columns={['Jour', 'Réel', 'Prévu']} rows={rows.map((r) => [day(r.jour, true), count(r.reel), count(r.prevu)])} />
  )
}

function Methods({ data }: { data: Data }) {
  const [grain, setGrain] = useState<'jour' | 'heure'>('jour')
  const rows = data.evaluation.filter((e) => e.grain === grain && e.methode !== SELECTION)
  const horizons = [...new Set(rows.map((r) => r.horizon))].filter((h) => h !== 'Tous').sort()
  const methods = [...new Set(rows.map((r) => r.methode))]
  const mean = (jeu: string, m: string, h: string) => { const f = rows.filter((r) => r.jeu.startsWith(jeu) && r.methode === m && r.horizon === h); return f.length ? f.reduce((n, r) => n + r.wape, 0) / f.length : null }
  const sets = [['validation', 'Validation'], ['test', 'Test'], ['réserve', 'Réservé']].filter(([s]) => rows.some((r) => r.jeu.startsWith(s)))
  const chosen = (h: string) => rows.find((r) => r.horizon === h && r.retenue)?.methode
  const best = (jeu: string, h: string) => methods.reduce((a, b) => (mean(jeu, b, h) ?? 9) < (mean(jeu, a, h) ?? 9) ? b : a)
  const surprise = horizons.filter((h) => sets.some(([s]) => s !== 'validation' && best(s, h) !== chosen(h)))
  return (
    <Panel title="Quelle méthode, à quel horizon" note="Écart moyen en pourcentage du volume réel (WAPE). Plus bas est mieux."
      stack action={<Segmented label="Pas de temps" value={grain} onChange={setGrain} options={[{ value: 'jour', label: 'Par jour' }, { value: 'heure', label: 'Par heure' }]} />}>
      <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-sm">
        <thead className="text-xs text-ink-3">
          <tr className="border-t border-line bg-canvas"><Th />{horizons.map((h) => <th key={h} scope="colgroup" colSpan={sets.length} className="border-l border-line px-3 pt-2 text-left font-semibold text-ink">{h}</th>)}</tr>
          <tr className="border-b border-line bg-canvas"><Th className="pb-2 text-left">Méthode</Th>{horizons.map((h) => sets.map(([s, label], i) => <th key={h + s} scope="col" className={`px-3 pb-2 text-right font-medium ${i ? '' : 'border-l border-line'}`}>{label}</th>))}</tr>
        </thead>
        <tbody>{methods.slice().sort((a, b) => (mean('validation', a, horizons[0]) ?? 9) - (mean('validation', b, horizons[0]) ?? 9)).map((m) => (
          <tr key={m} className="border-b border-line">
            <th scope="row" className="py-2 pr-3 pl-4 text-left font-medium">{m}</th>
            {horizons.map((h) => sets.map(([s], i) => (
              <td key={h + s} className={`px-3 text-right ${i ? '' : 'border-l border-line'} ${chosen(h) === m ? 'bg-brand-wash' : ''} ${s !== 'validation' && best(s, h) === m ? 'font-semibold underline decoration-ink-3 underline-offset-4' : ''}`}>{percent(mean(s, m, h), 1)}</td>)))}
          </tr>))}</tbody>
      </table></div>
      <p className="px-4 py-3 text-xs text-ink-2">
        Fond vert : méthode retenue. Elle est choisie sur la moyenne de trois validations successives ; un modèle n’est préféré à une référence simple que s’il apporte un vrai gain.
        {surprise.length > 0 && ' Les valeurs soulignées sont les meilleures mesurées ensuite : une autre méthode y fait parfois mieux. Le choix n’est pas modifié après coup, car ce serait choisir d’après le résultat à prédire.'}
      </p>
    </Panel>
  )
}
