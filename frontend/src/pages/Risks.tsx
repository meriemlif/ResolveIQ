import { useMemo } from 'react'
import { Link } from 'react-router'
import { baseOption, ChartPanel, ORDINAL, SERIES, tooltip, xAxis, yAxis } from '../components/Chart'
import { PageHeader } from '../components/Shell'
import { Failure, HEAD, Panel, ROW, TD, Th, Waiting } from '../components/ui'
import { useLive, useMeta } from '../lib/api'
import { count, percent, plural } from '../lib/format'
import { shade } from './Analysis'

interface Load { tickets: number; attendus: number }
interface Data {
  ouverts: number; en_cours_de_delai: Load; hors_delai: number; creneaux: [number, number][]
  matrice: (Load & { priorite: string; creneau: number })[]
  echeancier: (Load & { heures: number })[]
  repartition: ({ tranche: number } & Record<string, number>)[]
  categories: (Load & { categorie: string; non_affectes: number })[]
  trajectoires: { ecoule: number[]; courbes: { initial: number; pris: boolean; risque: number[] }[] }
  seuils: { seuil_eleve: number; seuil_surveillance: number }
  historique: { categorie: string; priorite: string; echeances: number; depassements: number }[]
}

export function Risks() {
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>('/risques')
  return (
    <>
      <PageHeader title="Risques SLA" updated={dataUpdatedAt} />
      {error && !data ? <Failure error={error} retry={refetch} /> : !data ? (
        <div className="space-y-4"><Waiting title="Où et quand agir" kind="table" rows={4} />
          <div className="grid gap-4 xl:grid-cols-2"><Waiting title="Échéances des 48 prochaines heures" /><Waiting title="Répartition du risque" /></div></div>
      ) : <Content data={data} />}
    </>
  )
}

function Content({ data }: { data: Data }) {
  const { en_cours_de_delai: all } = data
  return (
    <div className="space-y-4">
      <section className="px-1">
        <p className="max-w-3xl text-lg leading-7 text-ink-2">
          Sur <strong className="font-semibold text-ink">{plural(all.tickets, 'ticket')}</strong> encore dans les délais, environ{' '}
          <strong className="font-semibold text-warn">{count(all.attendus)}</strong> devraient les dépasser si rien ne change.{' '}
          {data.hors_delai > 0 && <><Link to="/alertes?level=hors_delai" className="font-semibold text-critical underline decoration-critical/40 underline-offset-2">{plural(data.hors_delai, 'ticket')}</Link> {data.hors_delai > 1 ? 'sont' : 'est'} déjà hors délai.</>}
        </p>
        <p className="mt-1 text-xs text-ink-3">Nombre attendu : somme des risques actuels de chaque ticket. C’est une estimation, pas un résultat constaté.</p>
      </section>
      <Matrix data={data} />
      <div className="grid gap-4 xl:grid-cols-2"><Schedule data={data} /><Spread data={data} /></div>
      <div className="grid gap-4 min-[87.5rem]:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]"><Paths data={data} /><Categories data={data} /></div>
    </div>
  )
}

function Matrix({ data }: { data: Data }) {
  const order = useMeta().data?.priorites ?? [...new Set(data.matrice.map((m) => m.priorite))]
  const top = Math.max(1, ...data.matrice.map((m) => m.attendus))
  const name = ([lo, hi]: [number, number]) => lo ? `${lo} à ${hi} h` : `Moins de ${hi} h`
  return (
    <Panel title="Où et quand agir" note="Dépassements attendus selon la priorité et le temps restant. Cliquez pour ouvrir les tickets concernés.">
      <div className="overflow-x-auto px-4 pb-4">
        <table className="w-full min-w-[640px] table-fixed border-separate border-spacing-1">
          <thead><tr className="text-xs text-ink-3"><th className="w-24" />{data.creneaux.map((c) => <th key={c[1]} scope="col" className="pb-1 font-medium">{name(c)}</th>)}</tr></thead>
          <tbody>
            {order.map((p) => (
              <tr key={p}>
                <th scope="row" className="text-left text-sm font-medium">{p}</th>
                {data.creneaux.map((c, i) => {
                  const cell = data.matrice.find((m) => m.priorite === p && m.creneau === i)
                  if (!cell?.tickets) return <td key={i} className="h-[68px] rounded-md bg-canvas text-center text-ink-3">—</td>
                  return (
                    <td key={i} className="p-0">
                      <Link to={`/alertes?priority=${encodeURIComponent(p)}&within=${c[1]}&sort=echeance`} style={shade(cell.attendus / top * .999, 'warn')}
                        className="flex h-[68px] flex-col items-center justify-center rounded-md hover:ring-2 hover:ring-ink">
                        <span className="text-xl leading-6 font-semibold">{count(cell.attendus)}</span>
                        <span className="text-xs">sur {plural(cell.tickets, 'ticket')}</span>
                      </Link>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

function Schedule({ data }: { data: Data }) {
  const rows = data.echeancier
  const option = useMemo(() => {
    const line = (name: string, color: string, key: keyof Load, area = 0) => ({
      name, type: 'line', showSymbol: false, step: 'end', lineStyle: { width: 2, color }, itemStyle: { color },
      areaStyle: area ? { color, opacity: area } : undefined, data: rows.map((r) => Math.round(r[key])) })
    return { ...baseOption, tooltip, yAxis, xAxis: { ...xAxis, boundaryGap: false, data: rows.map((r) => `${r.heures} h`) },
      series: [line('Échéances', '#7d8b86', 'tickets'), line('Dépassements attendus', SERIES.attention, 'attendus', .12)] }
  }, [rows])
  const soon = rows[7]
  return (
    <ChartPanel title={`${plural(Math.round(soon.attendus), 'dépassement')} attendus d’ici 8 heures`} note="Cumul sur les 48 prochaines heures, pour les tickets déjà ouverts"
      option={option} height={240} summary="Cumul des échéances et des dépassements attendus" columns={['Dans', 'Échéances', 'Dépassements attendus']}
      rows={rows.map((r) => [`${r.heures} h`, r.tickets, count(r.attendus)])} />
  )
}

function Spread({ data }: { data: Data }) {
  const { repartition: rows, seuils } = data
  const names = useMeta().data?.priorites ?? ['Élevée', 'Normale', 'Basse']
  const option = useMemo(() => ({
    ...baseOption, tooltip: { ...tooltip, axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22,32,31,.05)' } } }, yAxis,
    xAxis: { ...xAxis, data: rows.map((r) => `${Math.round(r.tranche * 100)}–${Math.round(r.tranche * 100) + 10} %`), axisLabel: { ...xAxis.axisLabel, fontSize: 11 } },
    series: names.map((p, i) => ({ name: p, type: 'bar', stack: 'r', barMaxWidth: 30, data: rows.map((r) => r[p]), itemStyle: { color: ORDINAL[i], borderColor: '#fff', borderWidth: 1 } })),
  }), [rows, names.join()])
  const high = rows.filter((r) => r.tranche >= .8).reduce((n, r) => n + names.reduce((m, p) => m + r[p], 0), 0)
  return (
    <ChartPanel title={`${plural(high, 'ticket')} à plus de 80 % de risque`} option={option} height={240}
      note={`Tickets par niveau de risque actuel. Risque élevé à partir de ${percent(seuils.seuil_eleve)}, surveillance à partir de ${percent(seuils.seuil_surveillance)}.`}
      summary="Répartition des tickets par risque actuel et priorité" columns={['Risque', ...names]}
      rows={rows.map((r) => [`${Math.round(r.tranche * 100)} à ${Math.round(r.tranche * 100) + 10} %`, ...names.map((p) => r[p])])} />
  )
}

function Paths({ data }: { data: Data }) {
  const { ecoule, courbes } = data.trajectoires
  const option = useMemo(() => ({
    ...baseOption, legend: undefined, grid: { left: 4, right: 118, top: 12, bottom: 22, containLabel: true },
    tooltip: { ...tooltip, valueFormatter: (v: number) => percent(v) },
    xAxis: { ...xAxis, boundaryGap: false, data: ecoule.map((e) => percent(e)), name: 'Part du délai écoulée', nameLocation: 'middle', nameGap: 26 },
    yAxis: { ...yAxis, min: 0, max: 1, interval: .25, axisLabel: { ...yAxis.axisLabel, formatter: (v: number) => percent(v) } },
    series: courbes.map((c) => {
      const color = ORDINAL[c.initial > .7 ? 0 : c.initial > .4 ? 1 : 2] === ORDINAL[2] ? '#7fbfb4' : ORDINAL[c.initial > .7 ? 0 : 1]
      return { name: `Risque initial ${percent(c.initial)}, ${c.pris ? 'pris en charge' : 'non pris en charge'}`, type: 'line', showSymbol: false, data: c.risque,
        lineStyle: { width: 2, color, type: c.pris ? [5, 4] : 'solid' }, itemStyle: { color },
        endLabel: { show: c.pris, formatter: `Départ à ${percent(c.initial)}`, color: '#3a4643', fontSize: 12 } }
    }),
  }), [ecoule, courbes])
  return (
    <ChartPanel title="Comment le risque évolue sans réponse" option={option} height={280}
      note="Priorité normale, calcul du modèle. Trait plein : personne n’a pris le ticket. Pointillé : pris en charge, pas encore résolu."
      summary="Évolution du risque selon la part du délai écoulée" columns={['Délai écoulé', ...courbes.map((c) => `${percent(c.initial)} ${c.pris ? 'pris' : 'non pris'}`)]}
      rows={ecoule.map((e, i) => [percent(e), ...courbes.map((c) => percent(c.risque[i]))])} />
  )
}

function Categories({ data }: { data: Data }) {
  const past = (c: string) => {
    const found = data.historique.filter((h) => h.categorie === c)
    const due = found.reduce((n, h) => n + h.echeances, 0)
    return due ? found.reduce((n, h) => n + h.depassements, 0) / due : null
  }
  return (
    <Panel title="Exposition par catégorie" note="Risque estimé sur la file actuelle, à côté de ce qui a été observé sur 90 jours">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead><tr className={HEAD}><Th>Catégorie</Th><Th right>Dépassements attendus</Th><Th right>Risque moyen</Th><Th right>Observé sur 90 j</Th><Th right>Non affectés</Th></tr></thead>
          <tbody>
            {data.categories.map((c) => (
              <tr key={c.categorie} className={ROW}>
                <td className={`${TD} font-medium`}><Link className="hover:underline" to={`/alertes?category=${encodeURIComponent(c.categorie)}`}>{c.categorie}</Link></td>
                <td className={`${TD} text-right`}><strong className="font-semibold">{count(c.attendus)}</strong> <span className="text-ink-3">sur {count(c.tickets)}</span></td>
                <td className={`${TD} text-right`}>{percent(c.tickets ? c.attendus / c.tickets : null)}</td>
                <td className={`${TD} text-right text-ink-2`}>{percent(past(c.categorie))}</td>
                <td className={`${TD} text-right`}>{c.non_affectes
                  ? <Link className="text-brand underline underline-offset-2" to={`/alertes?category=${encodeURIComponent(c.categorie)}&unassigned=true`}>{count(c.non_affectes)}</Link> : 0}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}
