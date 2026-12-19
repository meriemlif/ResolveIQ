import { Check, ChevronDown } from 'lucide-react'
import { Popover } from 'radix-ui'

/** Filtre à choix multiples. Aucun choix = tout afficher. */
export function FilterMenu({ label, options, value, onChange }: {
  label: string; options: string[]; value: string[]; onChange: (next: string[]) => void
}) {
  const active = value.length > 0
  return (
    <Popover.Root>
      <Popover.Trigger className={`inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 font-medium whitespace-nowrap ${
        active ? 'border-brand bg-brand-wash text-brand-deep' : 'border-line-strong bg-surface text-ink-2 hover:text-ink'}`}>
        {active ? `${label} : ${value.length === 1 ? value[0] : value.length}` : label}
        <ChevronDown size={14} aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="start" sideOffset={4} aria-label={label}
          className="z-50 min-w-44 rounded-lg border border-line bg-surface p-1 shadow-lg shadow-ink/10">
          {options.map((option) => {
            const on = value.includes(option)
            return (
              <button key={option} role="checkbox" aria-checked={on}
                onClick={() => onChange(on ? value.filter((v) => v !== option) : [...value, option])}
                className="flex h-8 w-full items-center gap-2.5 rounded-md px-2 text-left hover:bg-canvas">
                <span className={`grid size-4 place-items-center rounded-[4px] border ${
                  on ? 'border-brand bg-brand text-white' : 'border-line-strong'}`}>
                  {on && <Check size={12} strokeWidth={3} aria-hidden="true" />}
                </span>
                {option}
              </button>
            )
          })}
          {active && (
            <button onClick={() => onChange([])}
              className="mt-1 h-8 w-full rounded-md border-t border-line px-2 text-left text-ink-2 hover:bg-canvas">
              Tout afficher
            </button>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
