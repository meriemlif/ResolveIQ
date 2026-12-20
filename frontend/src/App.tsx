import { lazy, Suspense, type ComponentType, type ReactNode } from 'react'
import { Link, Route, Routes } from 'react-router'
import { NAV, Shell } from './components/Shell'
import { TicketSheet } from './components/TicketSheet'
import { Empty, Failure, Waiting } from './components/ui'
import { useSession } from './lib/api'
import { setTimezone } from './lib/format'
import { Alerts } from './pages/Alerts'
import { Login } from './pages/Login'

const page = <K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) =>
  lazy(() => load().then((m) => ({ default: m[name] })))

const PAGES: Record<string, ComponentType> = {
  '/': page(() => import('./pages/Overview'), 'Overview'),
  '/alertes': Alerts,
  '/analyse': page(() => import('./pages/Analysis'), 'Analysis'),
  '/prevision': page(() => import('./pages/Forecast'), 'Forecast'),
  '/risques': page(() => import('./pages/Risks'), 'Risks'),
  '/simulateur': page(() => import('./pages/Simulator'), 'Simulator'),
  '/equipes': page(() => import('./pages/Teams'), 'Teams'),
  '/satisfaction': page(() => import('./pages/Satisfaction'), 'Satisfaction'),
  '/modeles': page(() => import('./pages/Models'), 'Models'),
  '/qualite': page(() => import('./pages/Quality'), 'Quality'),
  '/supervision': page(() => import('./pages/Supervision'), 'Supervision'),
  '/comptes': page(() => import('./pages/Accounts'), 'Accounts'),
}

const back = <Link to="/" className="font-medium text-brand underline">Revenir à la vue d’ensemble</Link>

export function App() {
  const { data, error, refetch } = useSession()
  if (!data) return error ? <Centered><Failure error={error} retry={refetch} /></Centered> : null
  setTimezone(data.produit.timezone)
  if (!data.compte) return <Login product={data.produit} />
  const { permissions } = data.compte
  return (
    <Shell>
      <Suspense fallback={<Waiting kind="text" rows={8} />}>
        <Routes>
          {NAV.flatMap((g) => g.items).map(({ to, need, label }) => {
            const Page = PAGES[to]
            return <Route key={to} path={to} element={permissions.includes(need) ? <Page /> : (
              <Empty title={`« ${label} » n’est pas ouvert à votre rôle`}>
                {data.compte!.role_libelle}. Un administrateur peut modifier votre accès. <br />{back}
              </Empty>)} />
          })}
          <Route path="*" element={<Empty title="Cette page n’existe pas">{back}</Empty>} />
        </Routes>
      </Suspense>
      <TicketSheet />
    </Shell>
  )
}

const Centered = ({ children }: { children: ReactNode }) => <div className="mx-auto mt-24 max-w-lg px-4">{children}</div>
