import { ChevronRight, Search } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { PageHeader } from '../components/Shell'
import { Failure, HEAD, Panel, Th, Waiting } from '../components/ui'
import { useLive } from '../lib/api'
import { count, dateTime, percent, plural } from '../lib/format'

interface Sheet {
  table: string; grain: string; source: string; classification: string; retention_days: number; description: string
  lignes: number; version_delta: number; modifiee_le: string; colonnes: { nom: string; type: string; description: string }[]
}
interface Data {
  bilan: { lignes_bronze: number; lignes_silver: number; lignes_quarantaine: number; lignes_dedoublonnees: number }
  motifs: { motif: string; lignes: number }[]
  chemins: { ingestion_path: string; tickets: number; derniere_mise_a_jour: string }[]
  controles: { table: string; regle: string; colonne: string | null; reussi: boolean; evaluees: number; ecarts: number; le: string }[]
  historique: { heure: string; source: string; controles: number; reussis: number; ecarts: number }[]
  flux: { evenements: number; rejets: number; doublons: number; lots: number }
  catalogue: Sheet[]
}
const PATHS: Record<string, string> = { batch: 'Historique seul', 'batch+streaming': 'Historique, puis mis à jour en temps réel', streaming: 'Temps réel seul' }
const RULES: Record<string, string> = {
  category_autorise: 'Catégorie connue', priority_autorise: 'Priorité connue', status_autorise: 'Statut connu', delai_non_negatif: 'Résolution après la création', created_at_present: 'Date de création présente',
  id_present: 'Identifiant présent', id_unique: 'Identifiant unique', note_entre_1_et_5: 'Note entre 1 et 5', canal_renseigne: 'Canal renseigné',
}
const REASONS: Record<string, string> = {
  category_autorise: 'Catégorie inconnue', priority_autorise: 'Priorité inconnue', status_autorise: 'Statut inconnu', delai_non_negatif: 'Résolution antérieure à la création',
  created_at_present: 'Date de création absente', id_present: 'Identifiant absent', note_entre_1_et_5: 'Note en dehors de 1 à 5',
}
const TABLES: Record<string, string> = { tickets: 'Tickets', feedbacks: 'Avis', events: 'Événements', agents: 'Conseillers' }
const words = (s: string) => RULES[s] ?? s.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())

export function Quality() {
  const { data, error, refetch, dataUpdatedAt } = useLive<Data>('/qualite')
  return (
    <>
      <PageHeader title="Qualité et gouvernance des données" updated={dataUpdatedAt} />
      {error && !data ? <Failure error={error} retry={refetch} /> : !data
        ? <div className="space-y-4"><Waiting title="Le parcours des données" kind="text" rows={6} /><div className="grid gap-4 xl:grid-cols-2"><Waiting title="Pourquoi des lignes sont écartées" kind="table" /><Waiting title="Contrôles Great Expectations" kind="table" /></div></div>
        : (
          <div className="space-y-4">
            <Lineage data={data} />
            <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]"><div className="space-y-4"><Rejected data={data} /><Paths data={data} /></div><Checks data={data} /></div>
            <Catalogue sheets={data.catalogue} />
            <Governance />
          </div>
        )}
    </>
  )
}

const Stage = ({ name, value, children, tone = '' }: { name: string; value: number; children: ReactNode; tone?: string }) => (
  <div className={`min-w-0 flex-1 rounded-lg border border-line p-4 ${tone}`}>
    <p className="font-semibold">{name}</p><p className="mt-1 text-2xl font-semibold tracking-tight">{count(value)}</p><p className="text-sm text-ink-2">{children}</p>
  </div>
)

function Lineage({ data: { bilan: b, catalogue, flux } }: { data: Data }) {
  const gold = catalogue.filter((t) => t.table.startsWith('gold.'))
  const arrow = <ChevronRight size={18} className="hidden shrink-0 self-center text-ink-3 lg:block" aria-hidden="true" />
  return (
    <Panel title={`${percent(b.lignes_silver / b.lignes_bronze, 1)} des lignes reçues sont utilisables`} note="De la donnée brute aux indicateurs. Chaque ligne écartée reste comptée et conservée avec son motif.">
      <div className="flex flex-col gap-2 px-4 pb-3 lg:flex-row">
        <Stage name="Bronze" value={b.lignes_bronze}>lignes reçues, gardées telles quelles (fichiers et Kafka)</Stage>{arrow}
        <Stage name="Silver" value={b.lignes_silver} tone="border-brand/40 bg-brand-wash/50">lignes contrôlées, typées, sans doublon, clients pseudonymisés</Stage>{arrow}
        <Stage name="Gold" value={gold.length}>tables d’analyse ; celles que lit cette application sont publiées dans PostgreSQL</Stage>
      </div>
      <div className="grid gap-x-8 gap-y-1 px-4 pb-4 text-sm text-ink-2 md:grid-cols-3">
        <p><strong className="font-semibold text-ink">{count(b.lignes_dedoublonnees)}</strong> doublons et versions remplacées, retirés entre Bronze et Silver</p>
        <p><strong className="font-semibold text-warn">{count(b.lignes_quarantaine)}</strong> lignes en quarantaine</p>
        <p>Temps réel, 24 dernières heures : {plural(flux.evenements, 'événement')}, {plural(flux.rejets, 'rejet')}, {plural(flux.doublons, 'doublon')}</p>
      </div>
    </Panel>
  )
}

function Rejected({ data }: { data: Data }) {
  const top = Math.max(1, ...data.motifs.map((m) => m.lignes))
  return (
    <Panel title="Pourquoi des lignes sont écartées" note="Une ligne peut cumuler plusieurs motifs">
      <ul className="space-y-2.5 px-4 pb-4">
        {data.motifs.map((m) => { const [table, rule] = m.motif.split(' : '); return (
          <li key={m.motif}><div className="flex justify-between gap-3 text-sm"><span>{REASONS[rule] ?? words(rule ?? table)} <span className="text-ink-3">({(TABLES[table] ?? table).toLowerCase()})</span></span><strong className="font-semibold">{count(m.lignes)}</strong></div>
            <span className="mt-1 block h-2 rounded-r-[4px] bg-warn-strong" style={{ width: `${(m.lignes / top) * 100}%` }} aria-hidden="true" /></li>) })}
      </ul>
      <p className="border-t border-line px-4 py-2.5 text-xs text-ink-3">Les anomalies de l’historique ont été introduites volontairement par le générateur, pour éprouver les contrôles.</p>
    </Panel>
  )
}

const Paths = ({ data }: { data: Data }) => {
  const total = data.chemins.reduce((n, c) => n + c.tickets, 0)
  return (
    <Panel title="D’où viennent les tickets">
      <table className="w-full text-sm"><tbody>{data.chemins.map((c) => (
        <tr key={c.ingestion_path} className="border-t border-line"><td className="py-2 pl-4">{PATHS[c.ingestion_path] ?? c.ingestion_path}</td><td className="px-3 text-right font-semibold">{count(c.tickets)}</td><td className="pr-4 text-right text-ink-3">{percent(c.tickets / total, 1)}</td></tr>))}</tbody></table>
    </Panel>
  )
}

function Checks({ data }: { data: Data }) {
  const rows = [...data.controles].sort((a, b) => Number(a.reussi) - Number(b.reussi) || b.ecarts - a.ecarts || a.table.localeCompare(b.table))
  const failed = rows.filter((r) => !r.reussi).length
  const [all, setAll] = useState(false)
  const recent = data.historique
  return (
    <Panel title={`Great Expectations : ${rows.length - failed} contrôles réussis sur ${rows.length}`} note={rows[0] && `Dernier lot complet, le ${dateTime(rows[0].le)}`}>
      <div className="overflow-x-auto"><table className="w-full min-w-[520px] text-sm">
        <thead><tr className={HEAD}><Th>Règle</Th><Th>Table</Th><Th right>Lignes en écart</Th><Th>Résultat</Th></tr></thead>
        <tbody>{(all ? rows : rows.slice(0, 10)).map((r) => (
          <tr key={r.table + r.regle + r.colonne} className="border-b border-line"><td className="py-2 pl-4">{words(r.regle)}</td><td className="px-3 text-ink-2">{TABLES[r.table] ?? r.table}</td>
            <td className="px-3 text-right">{count(r.ecarts)} <span className="text-ink-3">sur {count(r.evaluees)}</span></td><td className={`pr-4 pl-3 whitespace-nowrap ${r.reussi ? 'text-ink-2' : 'font-medium text-warn'}`}>{r.reussi ? (r.ecarts ? 'Toléré' : 'Conforme') : 'Écarts isolés'}</td></tr>))}</tbody>
      </table></div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        {rows.length > 10 && <button onClick={() => setAll(!all)} className="font-medium text-brand">{all ? 'Réduire' : `Voir les ${rows.length} contrôles`}</button>}
        <div className="flex items-end gap-3 text-xs text-ink-3"><span>Temps réel, par heure</span>
          <span className="flex h-6 items-end gap-0.5" role="img" aria-label="Part de contrôles réussis par heure sur le flux">
            {recent.filter((h) => h.source === 'streaming').slice(-24).map((h) => <span key={h.heure} title={`${dateTime(h.heure)} : ${h.reussis} réussis sur ${h.controles}, ${h.ecarts} lignes en écart`} className={`w-1.5 rounded-t-[2px] ${h.reussis < h.controles ? 'bg-warn-strong' : 'bg-[#6ab6a9]'}`} style={{ height: `${Math.max(12, (h.reussis / h.controles) * 100)}%` }} />)}
          </span></div>
      </div>
    </Panel>
  )
}

const LAYERS: Record<string, string> = { bronze: 'Bronze', silver: 'Silver', gold: 'Gold', quarantine: 'Quarantaine' }

function Catalogue({ sheets }: { sheets: Sheet[] }) {
  const [text, setText] = useState('')
  const [name, setName] = useState('gold.fact_tickets')
  const found = sheets.filter((s) => `${s.table} ${s.description} ${s.colonnes.map((c) => c.nom).join(' ')}`.toLowerCase().includes(text.trim().toLowerCase()))
  const sheet = found.find((s) => s.table === name) ?? found[0]
  if (!sheets.length) return <Panel title="Catalogue des tables"><p className="px-4 pb-4 text-ink-2">Le catalogue n’est pas encore publié. Il l’est par la commande <code>python -m spark.jobs.catalog</code>.</p></Panel>
  return (
    <Panel title="Catalogue des tables" note={`${sheets.length} tables documentées : grain, origine, sensibilité et durée de conservation`}
      action={<label className="flex h-8 w-56 items-center gap-2 rounded-md border border-line-strong px-2.5 focus-within:border-brand"><Search size={14} className="text-ink-3" aria-hidden="true" />
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Table ou champ" aria-label="Rechercher une table ou un champ" className="w-full bg-transparent outline-none placeholder:text-ink-3" /></label>}>
      <div className="grid border-t border-line md:grid-cols-[260px_minmax(0,1fr)]">
        <ul className="max-h-[420px] overflow-y-auto border-line py-1 max-md:border-b md:border-r">
          {found.map((s) => { const [layer, ...rest] = s.table.split('.'); return (
            <li key={s.table}><button aria-pressed={s === sheet} onClick={() => setName(s.table)} className={`flex w-full items-baseline justify-between gap-2 px-4 py-1.5 text-left text-sm ${s === sheet ? 'bg-brand-wash font-medium text-brand-deep' : 'hover:bg-canvas'}`}>
              <span className="truncate">{rest.join('.') || layer}</span><span className="shrink-0 text-xs text-ink-3">{LAYERS[layer] ?? layer}</span></button></li>) })}
          {!found.length && <li className="px-4 py-3 text-ink-3">Aucune table trouvée</li>}
        </ul>
        {sheet && (
          <div className="max-h-[420px] min-w-0 overflow-y-auto p-4">
            <h3 className="font-semibold">{sheet.table}</h3><p className="text-ink-2">{sheet.description}</p>
            <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-sm lg:grid-cols-4">
              {[['Une ligne', sheet.grain], ['Origine', sheet.source], ['Lignes', count(sheet.lignes)], ['Sensibilité', sheet.classification], ['Conservation', plural(sheet.retention_days, 'jour')], ['Version Delta', String(sheet.version_delta)], ['Modifiée', dateTime(sheet.modifiee_le)]]
                .map(([k, v]) => <div key={k}><dt className="text-ink-3">{k}</dt><dd className="break-words">{v}</dd></div>)}
            </dl>
            <table className="mt-4 w-full text-sm"><thead><tr className="border-b border-line text-left text-xs text-ink-3"><th className="py-1.5 font-medium">Champ</th><th className="font-medium">Type</th><th className="font-medium">Description</th></tr></thead>
              <tbody>{sheet.colonnes.map((c) => <tr key={c.nom} className="border-b border-line last:border-0"><td className="py-1.5 pr-3 font-medium">{c.nom}</td><td className="pr-3 text-ink-3">{c.type}</td><td className="text-ink-2">{c.description || '—'}</td></tr>)}</tbody></table>
          </div>)}
      </div>
    </Panel>
  )
}

const Governance = () => (
  <Panel title="Protection des données">
    <dl className="grid gap-x-8 gap-y-4 px-4 pb-4 text-sm md:grid-cols-2 xl:grid-cols-4">
      {[['Données synthétiques', 'Aucun client réel. Ces mesures montrent comment la plateforme traiterait de vraies données.'],
        ['Minimisation', 'Ni nom, ni e-mail, ni téléphone. Le texte libre s’arrête à Bronze ; seule sa longueur est utilisée ensuite.'],
        ['Pseudonymisation', 'L’identifiant client est remplacé par une empreinte SHA-256 à clé secrète. Cela reste une donnée personnelle, pas une donnée anonyme.'],
        ['Conservation et effacement', 'Une durée par table. Une suppression à la source atteint Silver puis Gold ; une commande dédiée efface aussi Bronze et les anciennes versions. Kafka expire en 7 jours.']]
        .map(([k, v]) => <div key={k}><dt className="font-semibold">{k}</dt><dd className="mt-0.5 text-ink-2">{v}</dd></div>)}
    </dl>
  </Panel>
)
