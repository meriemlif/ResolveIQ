import { keepPreviousData, useQuery } from '@tanstack/react-query'

export type Level = 'hors_delai' | 'immediate' | 'eleve' | 'surveiller' | 'normal'
export type Levels = Record<Level, number>

export interface Ticket {
  id: number
  categorie: string
  priorite: string
  priorite_actuelle: string
  statut: string
  canal: string
  conseiller: number | null
  cree_le: string
  echeance: string
  pris_en_charge_le: string | null
  sla_heures: number
  ecoule: number
  heures_restantes: number | null
  risque_initial: number | null
  risque_actualise: number | null
  sla_verdict: 0 | 1 | null
  rouvert: boolean
  niveau: Level
  action: string
  source: string
  modele: string | null
  modele_version: string | null
  evalue_le: string | null
}

export interface Freshness {
  etat: 'a_jour' | 'flux_arrete' | 'obsolete'
  donnees_du: string
  flux_actif: boolean
  dernier_signe_du_flux: string | null
  dernier_evenement: string | null
}

export interface Meta {
  produit: { name: string; tagline: string; timezone: string }
  categories: string[]
  priorites: string[]
  sla_heures: Record<string, number>
  fraicheur: Freshness
  regles: {
    seuil_eleve: number
    seuil_surveillance: number
    fenetre_immediate_heures: number
    precision_cible: number
    rappel_cible: number
  }
  modele: { nom: string; version: string; entraine_le: string }
}

interface Flow { crees: number; resolus: number; echeances: number; depassements: number; taux: number | null }
export type DayPoint = Flow & { jour: string }
export type CategoryRow = Flow & { categorie: string }

export interface Anomaly {
  categorie: string
  mesure: 'volume' | 'depassements'
  jour: string
  valeur: number
  habituel: number
  ecart: number
}

export interface Overview {
  periode: { jours: number; debut: string; fin: string }
  file: { ouverts: number; niveaux: Levels; a_traiter: number; non_affectes: number }
  sla: { taux: number | null; echeances: number; depassements: number; taux_precedent: number | null }
  flux: { crees: number; resolus: number; crees_precedent: number | null; resolus_precedent: number | null }
  series: DayPoint[]
  categories: CategoryRow[]
  echeances: { heure: number; a_risque: number; autres: number }[]
  prioritaires: Ticket[]
  anomalies: Anomaly[]
}

export interface TicketPage { total: number; niveaux: Levels; page: number; taille: number; tickets: Ticket[] }

export interface Account { identifiant: string; role: string; role_libelle: string; permissions: string[] }
export interface Session { produit: { name: string; tagline: string; timezone: string }; compte: Account | null }

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const { signal } = init
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError('Le serveur ne répond pas. Vérifiez que la plateforme est démarrée.', 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new ApiError(
      typeof body?.detail === 'string' ? body.detail : 'La demande n’a pas pu être traitée.', response.status)
  }
  return (response.status === 204 ? undefined : response.json()) as T
}

export const get = <T,>(path: string, signal?: AbortSignal) => request<T>(path, { signal })
export const send = <T = void,>(method: 'POST' | 'PATCH' | 'DELETE', path: string, body?: object) =>
  request<T>(path, { method, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) })

const REFRESH = 30_000

export const useMeta = () =>
  useQuery({ queryKey: ['meta'], queryFn: ({ signal }) => get<Meta>('/meta', signal), refetchInterval: REFRESH })

export const useSession = () =>
  useQuery({ queryKey: ['session'], queryFn: ({ signal }) => get<Session>('/session', signal), staleTime: 300_000 })

/** Lecture périodique. L'ancienne réponse reste affichée pendant qu'une nouvelle arrive. */
export const useLive = <T,>(path: string) =>
  useQuery({
    queryKey: [path], queryFn: ({ signal }) => get<T>(path, signal),
    refetchInterval: REFRESH, placeholderData: keepPreviousData,
  })

export const useOverview = (query: string) => useLive<Overview>(`/overview?${query}`)
export const useTickets = (query: string) => useLive<TicketPage>(`/tickets?${query}`)
