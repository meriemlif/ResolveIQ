import { lazy, Suspense } from 'react'
import { Link, Route, Routes } from 'react-router'
import { Shell } from './components/Shell'
import { Empty, Skeleton } from './components/ui'
import { Alerts } from './pages/Alerts'

const Overview = lazy(() => import('./pages/Overview').then((m) => ({ default: m.Overview })))

export const App = () => (
  <Shell>
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/alertes" element={<Alerts />} />
        <Route path="*" element={
          <Empty title="Cette page n’existe pas">
            <Link to="/" className="font-medium text-brand underline">Revenir à la vue d’ensemble</Link>
          </Empty>} />
      </Routes>
    </Suspense>
  </Shell>
)
