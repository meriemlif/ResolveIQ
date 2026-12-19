import { CircleOff, Inbox, RotateCw } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Level } from '../lib/api'
import { percent } from '../lib/format'
import { LEVELS } from '../lib/levels'

export function Panel({ title, note, action, children, className = '' }: {
  title?: string; note?: ReactNode; action?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <section className={`min-w-0 rounded-panel border border-line bg-surface ${className}`} aria-label={title}>
      {title && (
        <header className="flex items-start justify-between gap-4 px-4 pt-3.5 pb-2">
          <div className="min-w-0">
            <h2 className="text-base font-semibold">{title}</h2>
            {note && <p className="text-xs text-ink-3">{note}</p>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function LevelBadge({ level }: { level: Level }) {
  const { label, icon: Icon, badge } = LEVELS[level]
  return (
    <span className={`inline-flex h-6 items-center gap-1.5 rounded-md px-2 text-xs font-medium whitespace-nowrap ${badge}`}>
      <Icon size={13} strokeWidth={2.2} aria-hidden="true" />{label}
    </span>
  )
}

/** Trois barres : la priorité se lit sans couleur. */
export function Priority({ name, order }: { name: string; order: string[] }) {
  const strength = order.length - order.indexOf(name)
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className="flex items-end gap-0.5" aria-hidden="true">
        {order.map((_, i) => (
          <span key={i} style={{ height: 5 + i * 3 }}
            className={`w-[3px] rounded-[1px] ${i < strength ? 'bg-ink-2' : 'bg-line-strong'}`} />
        ))}
      </span>
      {name}
    </span>
  )
}

export function Risk({ value, strong = false }: { value: number | null; strong?: boolean }) {
  if (value == null) return <span className="text-ink-3">—</span>
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-1 w-10 overflow-hidden rounded-full bg-sunken" aria-hidden="true">
        <span className={`block h-full rounded-full ${strong ? 'bg-ink' : 'bg-line-strong'}`}
          style={{ width: `${value * 100}%` }} />
      </span>
      <span className={`w-9 text-right ${strong ? 'font-semibold' : 'text-ink-2'}`}>{percent(value)}</span>
    </span>
  )
}

export function Failure({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-3 rounded-panel border border-line bg-surface px-6 py-16 text-center">
      <CircleOff size={22} className="text-critical" aria-hidden="true" />
      <div>
        <p className="font-semibold">Les données ne sont pas accessibles</p>
        <p className="mt-1 max-w-md text-ink-2">{error.message}</p>
      </div>
      <button onClick={retry} className="inline-flex h-8 items-center gap-2 rounded-md border border-line-strong px-3 font-medium hover:bg-sunken">
        <RotateCw size={14} aria-hidden="true" />Réessayer
      </button>
    </div>
  )
}

export const Empty = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
    <Inbox size={20} className="text-ink-3" aria-hidden="true" />
    <p className="font-medium">{title}</p>
    {children && <div className="max-w-md text-ink-3">{children}</div>}
  </div>
)

export const Skeleton = ({ className = '' }: { className?: string }) => (
  <div className={`animate-pulse rounded-panel bg-sunken ${className}`} />
)
