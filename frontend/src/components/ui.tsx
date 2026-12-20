import { CircleOff, Inbox, RotateCw } from 'lucide-react'
import type { CSSProperties, ReactNode } from 'react'
import type { Level } from '../lib/api'
import { percent } from '../lib/format'
import { LEVELS } from '../lib/levels'

/** `stack` : sur mobile, les commandes passent sous le titre au lieu de l'écraser. */
export function Panel({ title, note, action, children, className = '', stack }: {
  title?: string; note?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; stack?: boolean
}) {
  return (
    <section className={`min-w-0 rounded-panel border border-line bg-surface ${className}`} aria-label={title}>
      {title && (
        <header className={`flex items-start justify-between gap-x-4 gap-y-2 px-4 pt-3.5 pb-2 ${stack ? 'max-sm:flex-col' : ''}`}>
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

/** Niveau en texte, sans pastille : une colonne entière de badges identiques ne dit plus rien. */
export function LevelText({ level }: { level: Level }) {
  const { label, icon: Icon, text } = LEVELS[level]
  return (
    <span className={`inline-flex items-center gap-1.5 font-medium whitespace-nowrap ${text}`}>
      <Icon size={14} strokeWidth={2.2} aria-hidden="true" />{label}
    </span>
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

const Bone = ({ className = '', style }: { className?: string; style?: CSSProperties }) =>
  <span className={`block rounded bg-sunken ${className}`} style={style} />

const HEIGHTS = [38, 55, 47, 70, 62, 81, 58, 74, 66, 88, 52, 43]

/** Attente : même cadre, même titre et même structure que le contenu à venir. */
export function Waiting({ title, kind = 'chart', rows = 6, height = 220, className }: {
  title?: string; kind?: 'chart' | 'table' | 'text'; rows?: number; height?: number; className?: string
}) {
  return (
    <Panel title={title} className={className}>
      <div className="animate-pulse px-4 pb-4" aria-hidden="true">
        {kind === 'chart' && (
          <div className="flex items-end gap-[3%] border-b border-line px-2" style={{ height }}>
            {HEIGHTS.map((h, i) => <Bone key={i} className="flex-1 rounded-b-none" style={{ height: `${h}%` }} />)}
          </div>
        )}
        {kind === 'table' && Array.from({ length: rows }, (_, i) => (
          <div key={i} className="flex h-10 items-center gap-6 border-b border-line last:border-0">
            {[16, 12, 20, 14, 10].map((w, j) => <Bone key={j} className="h-2.5" style={{ width: `${w + ((i * 3 + j) % 4)}%` }} />)}
          </div>
        ))}
        {kind === 'text' && (
          <div className="space-y-3 pt-3">
            {Array.from({ length: rows }, (_, i) => <Bone key={i} className="h-2.5" style={{ width: `${88 - (i % 3) * 17}%` }} />)}
          </div>
        )}
      </div>
    </Panel>
  )
}

export const Choice = ({ label, options, value, onChange, all }: {
  label: string; options: (readonly [string, string])[]; value: string | null; onChange: (v: string | null) => void; all?: string
}) => (
  <select aria-label={label} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)}
    className={`h-8 cursor-pointer rounded-md border px-2 font-medium ${value && all !== undefined
      ? 'border-brand bg-brand-wash text-brand-deep' : 'border-line-strong bg-surface text-ink-2 hover:text-ink'}`}>
    {all !== undefined && <option value="">{all}</option>}
    {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
  </select>
)

/** Mesure compacte, avec son contexte. */
export const Figure = ({ label, value, children, className = '' }: {
  label: string; value: ReactNode; children?: ReactNode; className?: string
}) => (
  <div className={className}>
    <p className="text-sm text-ink-2">{label}</p>
    <p className="mt-0.5 text-xl font-semibold tracking-tight">{value}</p>
    {children && <p className="text-xs text-ink-3">{children}</p>}
  </div>
)

export const Th = ({ children, right, className = '' }: { children?: ReactNode; right?: boolean; className?: string }) => (
  <th scope="col" className={`px-3 py-2 font-medium whitespace-nowrap first:pl-4 last:pr-4 ${right ? 'text-right' : ''} ${className}`}>{children}</th>
)
export const HEAD = 'border-y border-line bg-canvas text-left text-xs text-ink-3'
export const ROW = 'border-b border-line last:border-0 hover:bg-canvas'
export const TD = 'px-3 py-2 first:pl-4 last:pr-4'
