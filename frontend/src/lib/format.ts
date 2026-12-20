// Espaces insécables et virgule décimale : un seul endroit met en forme les nombres et les dates.
const integer = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const NONE = '—'
let zone = 'Africa/Casablanca'

export const setTimezone = (name: string) => { zone = name }

export const count = (n: number | null | undefined) => (n == null ? NONE : integer.format(n))

export const decimal = (x: number | null | undefined, digits = 1) =>
  x == null ? NONE : new Intl.NumberFormat('fr-FR', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(x)

/** « 2026-11 » → « nov. 2026 ». */
export const month = (key: string, long = false) =>
  new Intl.DateTimeFormat('fr-FR', { month: long ? 'long' : 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${key}-01`))

export const percent = (x: number | null | undefined, digits = 0) =>
  x == null ? NONE : new Intl.NumberFormat('fr-FR', {
    style: 'percent', minimumFractionDigits: digits, maximumFractionDigits: digits }).format(x)

export const points = (delta: number) =>
  `${delta > 0 ? '+' : delta < 0 ? '−' : ''}${Math.abs(delta * 100).toFixed(1).replace('.', ',')} pt`

/** Durée lisible : « 45 min », « 2 h 05 », « 3 j 4 h ». Le signe est porté par le libellé appelant. */
export function duration(hours: number): string {
  const minutes = Math.round(Math.abs(hours) * 60)
  if (minutes < 60) return `${minutes} min`
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`
  return `${Math.floor(minutes / 1440)} j ${Math.floor((minutes % 1440) / 60)} h`
}

export const dateTime = (iso: string) =>
  new Intl.DateTimeFormat('fr-FR', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: zone }).format(new Date(iso))

export const time = (at: string | number | Date) =>
  new Intl.DateTimeFormat('fr-FR', { hour: '2-digit', minute: '2-digit', timeZone: zone }).format(new Date(at))

// Un jour « 2026-12-18 » n'a pas d'heure : il est lu en UTC pour ne jamais glisser d'un jour.
export const day = (iso: string, weekday = false) =>
  new Intl.DateTimeFormat('fr-FR', {
    day: 'numeric', month: 'short', timeZone: 'UTC', ...(weekday && { weekday: 'short' }) }).format(new Date(iso))

export const plural = (n: number, one: string, many = `${one}s`) => `${count(n)} ${Math.abs(n) < 2 ? one : many}`
