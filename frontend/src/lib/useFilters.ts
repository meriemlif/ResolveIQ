import { useSearchParams } from 'react-router'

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
