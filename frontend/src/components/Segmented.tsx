export function Segmented<T extends string | number>({ label, options, value, onChange }: {
  label: string; options: { value: T; label: string }[]; value: T; onChange: (value: T) => void
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex h-8 rounded-md border border-line-strong bg-surface p-0.5">
      {options.map((o) => (
        <button key={o.value} aria-pressed={o.value === value} onClick={() => onChange(o.value)}
          className={`rounded-[5px] px-2.5 font-medium whitespace-nowrap ${
            o.value === value ? 'bg-ink text-white' : 'text-ink-2 hover:text-ink'}`}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
