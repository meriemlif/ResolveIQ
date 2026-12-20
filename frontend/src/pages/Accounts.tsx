import { useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { NAV, PageHeader } from '../components/Shell'
import { Choice, Failure, HEAD, Panel, ROW, TD, Th, Waiting } from '../components/ui'
import { send, useLive, useSession } from '../lib/api'
import { dateTime } from '../lib/format'

interface Data {
  comptes: { identifiant: string; role: string; actif: boolean; derniere_connexion: string | null; sessions: number }[]
  connexions: { le: string; identifiant: string; reussie: boolean }[]
  roles: { role: string; libelle: string; permissions: string[] }[]
}
const FIELD = 'h-9 w-full rounded-md border border-line-strong bg-surface px-2.5'

export function Accounts() {
  const { data, error, refetch } = useLive<Data>('/comptes')
  const me = useSession().data?.compte?.identifiant
  const client = useQueryClient()
  const [message, setMessage] = useState<string>()
  if (error && !data) return <Failure error={error} retry={refetch} />
  const run = async (work: Promise<unknown>, done?: () => void) => {
    setMessage(undefined)
    try { await work; done?.(); await client.invalidateQueries({ queryKey: ['/comptes'] }) } catch (e) { setMessage((e as Error).message) }
  }
  const create = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = event.currentTarget
    void run(send('POST', '/comptes', Object.fromEntries(new FormData(form))), () => form.reset())
  }
  const pages = NAV.flatMap((g) => g.items)
  return (
    <>
      <PageHeader title="Comptes et accès" lead="Comptes propres à ResolveIQ. Chaque demande est vérifiée par le serveur ; masquer une page dans le menu ne suffit pas à la protéger." />
      {!data ? <Waiting title="Comptes" kind="table" rows={3} /> : (
        <div className="space-y-4">
          {message && <p role="alert" className="rounded-md bg-warn-wash px-3 py-2 text-warn">{message}</p>}
          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Panel title="Comptes" note="Changer un rôle ou désactiver un compte ferme aussitôt ses sessions">
              <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-sm">
                <thead><tr className={HEAD}><Th>Identifiant</Th><Th>Rôle</Th><Th>Dernière connexion</Th><Th right>Accès</Th></tr></thead>
                <tbody>{data.comptes.map((c) => { const own = c.identifiant === me; return (
                  <tr key={c.identifiant} className={ROW}>
                    <td className={`${TD} font-medium ${c.actif ? '' : 'text-ink-3 line-through'}`}>{c.identifiant}</td>
                    <td className={TD}>{own ? data.roles.find((r) => r.role === c.role)?.libelle : <Choice label={`Rôle de ${c.identifiant}`} value={c.role} onChange={(role) => void run(send('PATCH', `/comptes/${encodeURIComponent(c.identifiant)}`, { role }))} options={data.roles.map((r) => [r.role, r.libelle] as const)} />}</td>
                    <td className={`${TD} text-ink-2`}>{c.derniere_connexion ? dateTime(c.derniere_connexion) : 'Jamais'}</td>
                    <td className={`${TD} text-right`}>{own ? <span className="text-ink-3">Votre compte</span>
                      : <button onClick={() => void run(send('PATCH', `/comptes/${encodeURIComponent(c.identifiant)}`, { actif: !c.actif }))} className="font-medium text-brand hover:underline">{c.actif ? 'Désactiver' : 'Réactiver'}</button>}</td>
                  </tr>) })}</tbody>
              </table></div>
            </Panel>
            <Panel title="Nouveau compte">
              <form onSubmit={create} className="space-y-3 px-4 pb-4">
                <label className="block space-y-1 text-sm"><span>Identifiant</span><input name="identifiant" required pattern="[a-z][a-z0-9._\-]{2,39}" title="3 à 40 caractères : lettres minuscules, chiffres, point, tiret" autoComplete="off" className={FIELD} /></label>
                <label className="block space-y-1 text-sm"><span>Mot de passe, 12 caractères au moins</span><input name="mot_de_passe" type="password" required minLength={12} maxLength={200} autoComplete="new-password" className={FIELD} /></label>
                <label className="block space-y-1 text-sm"><span>Rôle</span><select name="role" className={FIELD}>{data.roles.map((r) => <option key={r.role} value={r.role}>{r.libelle}</option>)}</select></label>
                <button className="h-9 w-full rounded-md bg-brand font-medium text-white hover:bg-brand-deep">Créer le compte</button>
              </form>
            </Panel>
          </div>
          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Panel title="Ce que chaque rôle peut ouvrir">
              <div className="overflow-x-auto"><table className="w-full min-w-[520px] text-sm">
                <thead><tr className={HEAD}><Th>Page</Th>{data.roles.map((r) => <Th key={r.role}>{r.libelle}</Th>)}</tr></thead>
                <tbody>{pages.map((p) => <tr key={p.to} className={ROW}><td className={TD}>{p.label}</td>{data.roles.map((r) => <td key={r.role} className={TD}>{r.permissions.includes(p.need) ? 'Oui' : <span className="text-ink-3">Non</span>}</td>)}</tr>)}</tbody>
              </table></div>
            </Panel>
            <Panel title="Dernières connexions">
              <ul className="max-h-[420px] overflow-y-auto px-4 pb-3 text-sm">{data.connexions.map((c, i) => <li key={i} className="flex justify-between gap-3 border-t border-line py-1.5 first:border-0"><span className="truncate">{c.identifiant}{!c.reussie && <span className="text-warn"> refusée</span>}</span><span className="shrink-0 text-ink-3">{dateTime(c.le)}</span></li>)}</ul>
            </Panel>
          </div>
        </div>
      )}
    </>
  )
}
