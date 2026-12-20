import { ArrowDown, ArrowUp, X } from 'lucide-react'
import { Dialog } from 'radix-ui'
import { type ReactNode } from 'react'
import { useLive, useMeta, type Ticket } from '../lib/api'
import { count, dateTime, decimal, duration, percent } from '../lib/format'
import { useSheet } from '../lib/useFilters'
import { LevelBadge, Priority, Waiting } from './ui'

interface Factor { facteur: string; log_odds: number; risque_sans: number; valeur: number | null; moyenne: number | null }
interface Explanation {
  facteurs: Factor[]; risque_moyen: number; log_odds: number; log_odds_moyen: number; ecart: number
  variables: { hour: number; weekday: number; description_length: number; description_missing: number }
}
interface Detail {
  ticket: Ticket
  evenements: { action: string; date: string; source: string }[]
  explication: Explanation | null
}

export function TicketSheet() {
  const { id, close } = useSheet()
  return (
    <Dialog.Root open={id != null} onOpenChange={(open) => { if (!open) close() }}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/30" />
        <Dialog.Content aria-describedby={undefined}
          className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[600px] flex-col bg-canvas shadow-2xl shadow-ink/30 outline-none">
          {id != null && <Sheet id={id} />}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function Sheet({ id }: { id: number }) {
  const { data, error } = useLive<Detail>(`/tickets/${id}`)
  const current = data?.ticket.id === id ? data : undefined
  const t = current?.ticket
  return (
    <>
      <header className="flex items-start justify-between gap-4 border-b border-line bg-surface px-5 py-4">
        <div className="min-w-0">
          <Dialog.Title className="text-lg font-semibold tracking-tight">Ticket {id}</Dialog.Title>
          <p className="text-ink-2">{t ? `${t.categorie}, par ${t.canal}, ${t.rouvert ? 'rouvert' : t.statut.toLowerCase()}` : ' '}</p>
        </div>
        <div className="flex items-center gap-3">
          {t && <LevelBadge level={t.niveau} />}
          <Dialog.Close aria-label="Fermer la fiche" className="grid size-8 place-items-center rounded-md text-ink-2 hover:bg-sunken"><X size={17} /></Dialog.Close>
        </div>
      </header>
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        {error && !current ? <p role="alert" className="text-ink-2">{error.message}</p>
          : !current ? <><Waiting title="Délai" kind="text" rows={3} /><Waiting title="Pourquoi ce risque" kind="table" rows={7} /></>
          : <Content data={current} />}
      </div>
    </>
  )
}

const Block = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="rounded-panel border border-line bg-surface px-4 py-3.5">
    <h3 className="mb-2 font-semibold">{title}</h3>{children}
  </section>
)

function Content({ data: { ticket: t, evenements, explication } }: { data: Detail }) {
  const late = t.heures_restantes != null && t.heures_restantes <= 0
  return (
    <>
      <Block title={t.heures_restantes == null ? 'Première réponse déjà donnée'
        : late ? `Délai dépassé de ${duration(t.heures_restantes)}` : `${duration(t.heures_restantes)} avant l’échéance`}>
        <Clock ticket={t} />
        <p className="mt-3 rounded-md bg-brand-wash px-3 py-2 text-brand-deep">
          Action suggérée : <strong className="font-semibold">{t.action.toLowerCase()}</strong>. Elle reste à faire par l’équipe.
        </p>
      </Block>
      <Risks ticket={t} />
      {explication ? <Why ticket={t} explanation={explication} /> : t.risque_initial != null && (
        <Block title="Explication indisponible">
          <p className="text-ink-2">Le score affiché ne peut pas être recalculé à l’identique avec le modèle en service. Aucune explication approximative n’est montrée.</p>
        </Block>
      )}
      <History ticket={t} events={evenements} />
      <Facts ticket={t} />
    </>
  )
}

function Clock({ ticket: t }: { ticket: Ticket }) {
  const start = +new Date(t.cree_le)
  const span = +new Date(t.echeance) - start
  const scale = Math.max(1, t.ecoule)
  const taken = t.pris_en_charge_le && (+new Date(t.pris_en_charge_le) - start) / span / scale
  return (
    <div>
      <div className="relative h-2.5 rounded-full bg-sunken">
        <span className={`absolute inset-y-0 left-0 rounded-full ${t.heures_restantes != null && t.heures_restantes <= 0 ? 'bg-critical' : 'bg-ink-2'}`}
          style={{ width: `${Math.min(1, t.ecoule / scale) * 100}%` }} />
        {taken != null && taken !== '' && <span title="Prise en charge" className="absolute -inset-y-1 w-0.5 bg-mint" style={{ left: `${Math.min(1, taken) * 100}%` }} />}
        {scale > 1 && <span title="Échéance" className="absolute -inset-y-1 w-0.5 bg-ink" style={{ left: `${100 / scale}%` }} />}
      </div>
      <dl className="mt-2.5 grid grid-cols-3 gap-3 text-sm">
        <div><dt className="text-ink-3">Créé</dt><dd>{dateTime(t.cree_le)}</dd></div>
        <div><dt className="text-ink-3">Pris en charge</dt><dd>{t.pris_en_charge_le ? dateTime(t.pris_en_charge_le) : 'Pas encore'}</dd></div>
        <div><dt className="text-ink-3">Échéance ({t.sla_heures} h)</dt><dd>{dateTime(t.echeance)}</dd></div>
      </dl>
    </div>
  )
}

function Risks({ ticket: t }: { ticket: Ticket }) {
  const Cell = ({ label, value, children }: { label: string; value: number | null; children: ReactNode }) => (
    <div>
      <p className="text-sm text-ink-2">{label}</p>
      <p className="text-2xl font-semibold tracking-tight">{percent(value)}</p>
      <p className="text-xs text-ink-3">{children}</p>
    </div>
  )
  return (
    <Block title="Risque de dépasser le délai">
      <div className="grid grid-cols-2 gap-5">
        <Cell label="À la création" value={t.risque_initial}>
          {t.evalue_le ? `${t.modele}, version ${t.modele_version}, évalué le ${dateTime(t.evalue_le)}` : 'Ticket pas encore évalué'}
        </Cell>
        <Cell label="Maintenant" value={t.risque_actualise}>
          {t.risque_actualise == null ? (t.sla_verdict === 1 ? 'Le dépassement est constaté : il n’y a plus de risque à estimer' : 'Le délai a été respecté')
            : 'Tient compte du temps écoulé et de la prise en charge'}
        </Cell>
      </div>
    </Block>
  )
}

const DAYS = ['', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']

function describe(f: Factor, t: Ticket, v: Explanation['variables']): [string, string] {
  const pair = (show: (x: number) => string) => `${show(f.valeur!)}, ${show(f.moyenne!)} en moyenne`
  return ({
    description: ['Description', v.description_missing ? 'absente' : `${count(v.description_length)} caractères`],
    file: ['Tickets ouverts à la création', f.valeur == null ? '' : pair((x) => count(x))],
    arrivees: ['Tickets reçus en 24 h', f.valeur == null ? '' : pair((x) => count(x))],
    solde: ['Reçus moins résolus en 24 h', f.valeur == null ? '' : pair((x) => count(x))],
    retards_recents: ['Dépassements récents', f.valeur == null ? '' : pair((x) => percent(x))],
    rythme_recent: ['Part du délai utilisée récemment', f.valeur == null ? '' : pair((x) => percent(x))],
    categorie: ['Catégorie', t.categorie], priorite: ['Priorité', t.priorite], canal: ['Canal', t.canal],
    heure: ['Heure de création', `${v.hour} h (UTC)`], jour: ['Jour de création', DAYS[v.weekday] ?? ''],
  } as Record<string, [string, string]>)[f.facteur] ?? [f.facteur, '']
}

function Why({ ticket: t, explanation: e }: { ticket: Ticket; explanation: Explanation }) {
  const top = Math.max(...e.facteurs.map((f) => Math.abs(f.log_odds)))
  const name = (f: Factor) => describe(f, t, e.variables)[0].toLowerCase()
  const up = e.facteurs.filter((f) => f.log_odds > 0).slice(0, 2).map(name)
  const down = e.facteurs.filter((f) => f.log_odds < 0).slice(0, 2).map(name)
  const sum = e.facteurs.reduce((n, f) => n + f.log_odds, 0)
  return (
    <Block title="Pourquoi ce risque à la création">
      <p className="text-ink-2">
        Un ticket moyen a {percent(e.risque_moyen)} de risque, celui-ci {percent(t.risque_initial)}.
        {up.length > 0 && <> Ce qui pèse le plus à la hausse : {up.join(' et ')}.</>}
        {down.length > 0 && <> À la baisse : {down.join(' et ')}.</>}
      </p>
      <div className="mt-3 flex justify-between text-xs text-ink-3">
        <span className="inline-flex items-center gap-1"><ArrowDown size={12} />Réduit le risque</span>
        <span className="inline-flex items-center gap-1">Augmente le risque<ArrowUp size={12} /></span>
      </div>
      <ul className="mt-1">
        {e.facteurs.map((f) => {
          const [label, detail] = describe(f, t, e.variables)
          const width = `${(Math.abs(f.log_odds) / top) * 100}%`
          return (
            <li key={f.facteur} className="grid grid-cols-[minmax(0,1fr)_110px] sm:grid-cols-[minmax(0,1fr)_200px] items-center gap-3 border-t border-line py-1.5"
              title={`Avec une valeur moyenne pour ce facteur, le risque serait de ${percent(f.risque_sans)}`}>
              <span className="min-w-0 text-sm">
                <span className="font-medium">{label}</span> <span className="text-ink-3">{detail}</span>
              </span>
              <span className="grid grid-cols-2 gap-px">
                <span className="flex justify-end">{f.log_odds < 0 && <span className="h-3 rounded-l-[4px] bg-[#00897b]" style={{ width }} />}</span>
                <span className="border-l border-line-strong">{f.log_odds > 0 && <span className="block h-3 rounded-r-[4px] bg-warn-strong" style={{ width }} />}</span>
              </span>
              <span className="sr-only">{f.log_odds > 0 ? 'augmente' : 'réduit'} le risque ; sans lui {percent(f.risque_sans)}</span>
            </li>
          )
        })}
      </ul>
      <p className="mt-2 text-xs text-ink-3">Chaque effet est mesuré à valeurs égales des autres facteurs. Deux facteurs liés, comme les tickets ouverts et les tickets reçus, peuvent donc se compenser.</p>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer font-medium text-brand">Vérifier le calcul</summary>
        <div className="mt-2 space-y-2 text-ink-2">
          <p>Le modèle additionne des contributions en log-odds, une unité sans lecture directe en pourcentage. La somme est ensuite convertie en probabilité.</p>
          <table className="w-full">
            <tbody>
              {[['Ticket moyen', e.log_odds_moyen], ...e.facteurs.map((f) => [describe(f, t, e.variables)[0], f.log_odds] as const),
                ['Total', e.log_odds_moyen + sum]].map(([label, value], i, all) => (
                <tr key={label} className={i === all.length - 1 ? 'border-t border-line-strong font-semibold text-ink' : ''}>
                  <td className="py-0.5">{label}</td><td className="text-right">{Number(value) >= 0 && i > 0 && i < all.length - 1 ? '+' : ''}{decimal(Number(value), 4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>1 ÷ (1 + e<sup>−({decimal(e.log_odds, 4)})</sup>) = {percent(1 / (1 + Math.exp(-e.log_odds)), 2)}.
            Écart avec le score enregistré par Spark : {e.ecart < 1e-9 ? 'nul, à la précision de calcul près' : e.ecart}.</p>
        </div>
      </details>
    </Block>
  )
}

function History({ ticket: t, events }: { ticket: Ticket; events: Detail['evenements'] }) {
  const rows = [...events.map((e) => ({ label: e.action[0].toUpperCase() + e.action.slice(1), date: e.date, future: false })),
    { label: 'Échéance du délai', date: t.echeance, future: +new Date(t.echeance) > Date.now() }]
    .sort((a, b) => +new Date(a.date) - +new Date(b.date))
  return (
    <Block title="Historique">
      <ol className="space-y-2.5">
        {rows.map((r, i) => (
          <li key={i} className="flex items-baseline gap-3">
            <span className={`size-2 shrink-0 translate-y-[-1px] rounded-full ${r.future ? 'ring-1 ring-ink-3 ring-inset' : 'bg-ink-2'}`} aria-hidden="true" />
            <span className={r.future ? 'text-ink-3' : ''}>{r.label}</span>
            <time className="ml-auto text-sm text-ink-3">{dateTime(r.date)}</time>
          </li>
        ))}
      </ol>
    </Block>
  )
}

function Facts({ ticket: t }: { ticket: Ticket }) {
  const order = useMeta().data?.priorites ?? []
  const facts: [string, ReactNode][] = [
    ['Priorité initiale', <Priority name={t.priorite} order={order} />],
    ['Priorité actuelle', <Priority name={t.priorite_actuelle} order={order} />],
    ['Statut', t.rouvert ? 'Rouvert par le client' : t.statut],
    ['Conseiller', t.conseiller ? `N° ${t.conseiller}` : 'Non affecté'],
    ['Canal', t.canal],
    ['Origine de la donnée', ({ batch: 'Historique importé', streaming: 'Temps réel (Kafka)', 'batch+streaming': 'Importé, puis mis à jour en temps réel' } as Record<string, string>)[t.source] ?? t.source],
  ]
  return (
    <Block title="Informations">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
        {facts.map(([k, v]) => <div key={k}><dt className="text-sm text-ink-3">{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </Block>
  )
}
