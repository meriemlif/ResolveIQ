import {
  Activity, BellRing, ChartSpline, Database, FlaskConical, LayoutDashboard, Menu, ShieldAlert, SlidersHorizontal,
  Smile, Users, X, type LucideIcon,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router'
import { useMeta, type Freshness } from '../lib/api'
import { dateTime, setTimezone, time } from '../lib/format'
import { Logo } from './Logo'

interface Item { label: string; icon: LucideIcon; to?: string }
const NAV: { title: string; items: Item[] }[] = [
  { title: 'Pilotage', items: [
    { label: 'Vue d’ensemble', icon: LayoutDashboard, to: '/' },
    { label: 'Centre d’alertes', icon: BellRing, to: '/alertes' },
    { label: 'Analyse des tickets', icon: ChartSpline }] },
  { title: 'Décision', items: [
    { label: 'Risques SLA', icon: ShieldAlert },
    { label: 'Simulateur', icon: SlidersHorizontal },
    { label: 'Équipes', icon: Users },
    { label: 'Satisfaction', icon: Smile }] },
  { title: 'Intelligence et données', items: [
    { label: 'Modèles', icon: FlaskConical },
    { label: 'Qualité des données', icon: Database },
    { label: 'Supervision', icon: Activity }] },
]

const STATES: Record<Freshness['etat'], { label: string; dot: string }> = {
  a_jour: { label: 'Flux actif', dot: 'bg-mint' },
  flux_arrete: { label: 'Flux arrêté', dot: 'bg-[#f0a35c]' },
  obsolete: { label: 'Données obsolètes', dot: 'bg-[#f0776c]' },
}

function Navigation() {
  return (
    <nav aria-label="Navigation principale" className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4">
      {NAV.map(({ title, items }) => (
        <div key={title}>
          <p className="px-2.5 pb-1.5 text-2xs font-medium text-white/55">{title}</p>
          {items.map(({ label, icon: Icon, to }) => to ? (
            <NavLink key={label} to={to} end className={({ isActive }) =>
              `flex h-8 items-center gap-2.5 rounded-md px-2.5 ${
                isActive ? 'bg-night-2 font-medium text-white [&>svg]:text-mint' : 'text-white/75 hover:bg-night-2/60 hover:text-white'}`}>
              <Icon size={16} aria-hidden="true" />{label}
            </NavLink>
          ) : (
            <span key={label} aria-disabled="true" title="Prévu à une prochaine étape"
              className="flex h-8 cursor-default items-center gap-2.5 px-2.5 text-white/40">
              <Icon size={16} aria-hidden="true" />{label}
            </span>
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
    <div className="border-t border-white/10 px-5 py-3.5 text-xs text-white/70">
      <p className="flex items-center gap-2 font-medium text-white">
        <span className={`size-2 rounded-full ${dot}`} aria-hidden="true" />{label}
      </p>
      <p className="mt-0.5">Données du {dateTime(f.donnees_du)}</p>
    </div>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const { data } = useMeta()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => setOpen(false), [pathname])
  if (data) setTimezone(data.produit.timezone)
  const name = data?.produit.name ?? 'ResolveIQ'
  useEffect(() => { document.title = name }, [name])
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
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-56 flex-col bg-night transition-transform lg:visible lg:translate-x-0 ${
        open ? 'translate-x-0' : 'invisible -translate-x-full'}`}>
        <div className="px-4 pt-4 pb-1">{brand}</div>
        <Navigation />
        <Pipeline />
      </aside>
      <main id="contenu" className="mx-auto max-w-[1480px] px-4 py-5 sm:px-6">{children}</main>
    </div>
  )
}

export function PageHeader({ title, updated, children }: { title: string; updated?: number; children?: ReactNode }) {
  const { data } = useMeta()
  const f = data?.fraicheur
  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div className="flex flex-wrap items-baseline gap-x-3">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {!!updated && <p className="text-xs text-ink-3">Calculé à {time(updated)}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">{children}</div>
      </div>
      {f && f.etat !== 'a_jour' && (
        <p role="status" className="mt-3 rounded-md bg-warn-wash px-3 py-2 text-sm text-warn">
          Le flux temps réel est arrêté. Les tickets affichés datent du {dateTime(f.donnees_du)} ; ceux résolus
          ou créés depuis n’apparaissent pas. Le temps restant, lui, est à jour.
        </p>
      )}
    </div>
  )
}
