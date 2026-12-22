import { useQueryClient } from '@tanstack/react-query'
import {
  Activity, BellRing, CalendarRange, ChartSpline, Database, FlaskConical, KeyRound, LayoutDashboard, LogOut, Menu, ShieldAlert,
  SlidersHorizontal, Smile, Users, X, type LucideIcon,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router'
import { send, useMeta, useSession, type Freshness, type Session } from '../lib/api'
import { dateTime, time } from '../lib/format'
import { Logo } from './Logo'

interface Item { label: string; icon: LucideIcon; to: string; need: string }
export const NAV: { title: string; items: Item[] }[] = [
  { title: 'Pilotage', items: [
    { label: 'Vue d’ensemble', icon: LayoutDashboard, to: '/', need: 'pilotage' },
    { label: 'Centre d’alertes', icon: BellRing, to: '/alertes', need: 'pilotage' },
    { label: 'Analyse des tickets', icon: ChartSpline, to: '/analyse', need: 'analyse' },
    { label: 'Prévision de charge', icon: CalendarRange, to: '/prevision', need: 'pilotage' }] },
  { title: 'Décision', items: [
    { label: 'Risques SLA', icon: ShieldAlert, to: '/risques', need: 'decision' },
    { label: 'Simulateur', icon: SlidersHorizontal, to: '/simulateur', need: 'decision' },
    { label: 'Équipes', icon: Users, to: '/equipes', need: 'equipes' },
    { label: 'Satisfaction', icon: Smile, to: '/satisfaction', need: 'satisfaction' }] },
  { title: 'Intelligence et données', items: [
    { label: 'Modèles', icon: FlaskConical, to: '/modeles', need: 'modeles' },
    { label: 'Qualité des données', icon: Database, to: '/qualite', need: 'qualite' },
    { label: 'Supervision', icon: Activity, to: '/supervision', need: 'supervision' },
    { label: 'Comptes', icon: KeyRound, to: '/comptes', need: 'comptes' }] },
]

const STATES: Record<Freshness['etat'], { label: string; dot: string }> = {
  a_jour: { label: 'Flux actif', dot: 'bg-mint' },
  flux_arrete: { label: 'Flux arrêté', dot: 'bg-[#f0a35c]' },
  obsolete: { label: 'Données obsolètes', dot: 'bg-[#f0776c]' },
}

function Navigation() {
  const allowed = useSession().data?.compte?.permissions ?? []
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((i) => allowed.includes(i.need)) })).filter((g) => g.items.length)
  return (
    <nav aria-label="Navigation principale" className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4">
      {groups.map(({ title, items }) => (
        <div key={title}>
          <p className="px-2.5 pb-1.5 text-2xs font-medium text-white/65">{title}</p>
          {items.map(({ label, icon: Icon, to }) => (
            <NavLink key={label} to={to} end className={({ isActive }) =>
              `flex h-8 items-center gap-2.5 rounded-md px-2.5 ${
                isActive ? 'bg-night-2 font-medium text-white [&>svg]:text-mint' : 'text-white/75 hover:bg-night-2/60 hover:text-white'}`}>
              <Icon size={16} aria-hidden="true" />{label}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  )
}

function Pipeline() {
  const { data } = useMeta()
  if (!data) return null
  const f = data.fraicheur
  const { label, dot } = STATES[f.etat]
  return (
    <div className="border-t border-white/10 px-5 py-3.5 text-xs text-white/75">
      <p className="flex items-center gap-2 font-medium text-white">
        <span className={`size-2 rounded-full ${dot}`} aria-hidden="true" />{label}
      </p>
      <p className="mt-0.5">Indicateurs globaux du {dateTime(f.donnees_du)}</p>
      <p>Données synthétiques</p>
    </div>
  )
}

function User() {
  const account = useSession().data?.compte
  const client = useQueryClient()
  if (!account) return null
  const leave = async () => {
    await send('DELETE', '/session')
    client.setQueryData<Session>(['session'], (s) => s && { ...s, compte: null })
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'session' })
  }
  return (
    <div className="flex items-center justify-between gap-2 border-t border-white/10 py-3 pr-3 pl-5">
      <div className="min-w-0 text-xs">
        <p className="truncate font-medium text-white">{account.identifiant}</p>
        <p className="truncate text-white/75">{account.role_libelle}</p>
      </div>
      <button onClick={leave} aria-label="Se déconnecter" title="Se déconnecter"
        className="grid size-8 shrink-0 place-items-center rounded-md text-white/75 hover:bg-night-2 hover:text-white">
        <LogOut size={16} aria-hidden="true" />
      </button>
    </div>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const { data } = useSession()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => setOpen(false), [pathname])
  const name = data?.produit.name ?? 'ResolveIQ'
  const page = NAV.flatMap((g) => g.items).find((i) => i.to === pathname)?.label
  useEffect(() => { document.title = page ? `${page} · ${name}` : name }, [page, name])
  const brand = <span className="flex items-center gap-2.5 text-[15px] font-semibold tracking-tight text-white"><Logo />{name}</span>
  return (
    <div className="min-h-dvh lg:pl-56">
      <a href="#contenu" className="sr-only z-50 rounded-md bg-surface px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        Aller au contenu
      </a>
      <header className="sticky top-0 z-30 flex h-13 items-center justify-between bg-night px-4 lg:hidden">
        {brand}
        <button onClick={() => setOpen(!open)} aria-expanded={open} aria-label={open ? 'Fermer le menu' : 'Ouvrir le menu'}
          className="grid size-9 place-items-center rounded-md text-white hover:bg-night-2">
          {open ? <X size={18} /> : <Menu size={18} />}
        </button>
      </header>
      {open && <button aria-label="Fermer le menu" onClick={() => setOpen(false)} className="fixed inset-0 z-30 bg-ink/40 lg:hidden" />}
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-56 flex-col bg-night max-lg:transition-transform lg:visible lg:translate-x-0 ${
        open ? 'translate-x-0' : 'invisible -translate-x-full'}`}>
        <div className="px-4 pt-4 pb-1">{brand}</div>
        <Navigation />
        <Pipeline />
        <User />
      </aside>
      <main id="contenu" className="mx-auto max-w-[1480px] px-4 py-5 sm:px-6">{children}</main>
    </div>
  )
}

export function PageHeader({ title, lead, updated, children }: { title: string; lead?: ReactNode; updated?: number; children?: ReactNode }) {
  const { data } = useMeta()
  const f = data?.fraicheur
  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div className="flex flex-wrap items-baseline gap-x-3">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {!!updated && <p className="text-xs text-ink-3">Lu à {time(updated)}{f && <> · Indicateurs globaux du {dateTime(f.donnees_du)}</>}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">{children}</div>
      </div>
      {lead && <p className="mt-1 max-w-3xl text-ink-2">{lead}</p>}
      {f && f.etat !== 'a_jour' && (
        <p role="status" className="mt-3 rounded-md bg-warn-wash px-3 py-2 text-sm text-warn">
          {f.flux_actif ? 'Le flux répond mais les indicateurs sont anciens.' : 'Le flux temps réel est arrêté.'}
          {' '}Dernier calcul global le {dateTime(f.donnees_du)}. Des créations ou résolutions récentes peuvent manquer.
        </p>
      )}
    </div>
  )
}
