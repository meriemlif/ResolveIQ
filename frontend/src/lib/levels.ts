import { AlarmClock, CircleAlert, CircleCheck, Eye, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { Level } from './api'

interface LevelStyle { label: string; icon: LucideIcon; badge: string; fill: string; text: string }

// Ordre de traitement. Chaque niveau a une icône et un libellé : la couleur n'est jamais seule.
export const LEVELS: Record<Level, LevelStyle> = {
  hors_delai: { label: 'Hors délai', icon: CircleAlert, badge: 'bg-critical-wash text-critical', fill: 'bg-critical', text: 'text-critical' },
  immediate: { label: 'Immédiat', icon: AlarmClock, badge: 'bg-warn-strong text-white', fill: 'bg-warn-strong', text: 'text-warn' },
  eleve: { label: 'Risque élevé', icon: TriangleAlert, badge: 'bg-warn-wash text-warn', fill: 'bg-[#eba25f]', text: 'text-ink' },
  surveiller: { label: 'À surveiller', icon: Eye, badge: 'bg-sunken text-ink-2', fill: 'bg-[#93a39d]', text: 'text-ink-2' },
  normal: { label: 'Normal', icon: CircleCheck, badge: 'text-ink-3 ring-1 ring-inset ring-line', fill: 'bg-[#d3dad4]', text: 'text-ink-3' },
}
export const LEVEL_ORDER = Object.keys(LEVELS) as Level[]
