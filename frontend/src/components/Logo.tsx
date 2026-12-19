/** Une file qui s'ordonne : la première ligne est traitée, les suivantes attendent. */
export const Logo = ({ size = 26 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
    <rect width="32" height="32" rx="8" fill="#22302e" />
    <path d="M8 10.5h10.5" stroke="#3ec9b6" strokeWidth="3" strokeLinecap="round" />
    <circle cx="23.4" cy="10.5" r="2.4" fill="#3ec9b6" />
    <path d="M8 16.5h9M8 22.5h5" stroke="#f4f6f3" strokeWidth="3" strokeLinecap="round" />
  </svg>
)
