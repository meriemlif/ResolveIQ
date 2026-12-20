import { useSearchParams } from 'react-router'

/** Fiche ticket ouverte par l'adresse (?ticket=123) : partageable, et « Précédent » la referme. */
export function useSheet() {
  const [params, setParams] = useSearchParams()
  const set = (id: number | null) => setParams((current) => {
    const next = new URLSearchParams(current)
    if (id) next.set('ticket', String(id)); else next.delete('ticket')
    return next
  })
  return { id: Number(params.get('ticket')) || null, open: set, close: () => set(null) }
}

/** Filtres conservés dans l'adresse : une vue filtrée se partage et survit au rechargement. */
export function useFilters() {
  const [params, setParams] = useSearchParams()
  const set = (changes: Record<string, string | string[] | null>) =>
    setParams((current) => {
      const next = new URLSearchParams(current)
      next.delete('page')   // tout changement de filtre ramène à la première page
      for (const [key, value] of Object.entries(changes)) {
        next.delete(key)
        if (Array.isArray(value)) value.forEach((v) => next.append(key, v))
        else if (value) next.set(key, value)
      }
      return next
    }, { replace: true })
  return { params, set }
}
