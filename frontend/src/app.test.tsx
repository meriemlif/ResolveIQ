import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { day, duration, percent, points } from './lib/format'

vi.mock('./components/Chart', () => ({
  baseOption: {}, SERIES: {}, tooltip: {}, xAxis: {}, yAxis: {}, ChartPanel: ({ title }: { title: string }) => <h2>{title}</h2>,
}))

const ticket = (id: number, extra = {}) => ({
  id, categorie: 'Retour', priorite: 'Élevée', priorite_actuelle: 'Élevée', statut: 'Ouvert', canal: 'web',
  conseiller: null, cree_le: '2026-12-19T08:00:00Z', echeance: '2026-12-19T16:00:00Z', pris_en_charge_le: null,
  sla_heures: 8, ecoule: .7, heures_restantes: 2.4, risque_initial: .4, risque_actualise: .82, sla_verdict: null,
  rouvert: false, niveau: 'immediate', action: 'Affecter maintenant', source: 'streaming', modele: 'm',
  modele_version: '3', evalue_le: null, ...extra,
})
const niveaux = { hors_delai: 1, immediate: 1, eleve: 0, surveiller: 0, normal: 58 }
const meta = {
  produit: { name: 'ResolveIQ', tagline: '', timezone: 'Africa/Casablanca' },
  categories: ['Livraison', 'Retour'], priorites: ['Élevée', 'Normale', 'Basse'], sla_heures: {},
  fraicheur: { etat: 'a_jour', donnees_du: '2026-12-19T12:00:00Z', flux_actif: true },
  regles: { seuil_eleve: .6, seuil_surveillance: .2, fenetre_immediate_heures: 4, precision_cible: .7, rappel_cible: .9 },
  modele: { nom: 'm', version: '3', entraine_le: '' },
}
const overview = {
  periode: { jours: 30, debut: '2026-11-19', fin: '2026-12-18' },
  file: { ouverts: 60, niveaux, a_traiter: 1, non_affectes: 20 },
  sla: { taux: .5, echeances: 100, depassements: 50, taux_precedent: .6 },
  flux: { crees: 10, resolus: 12, crees_precedent: null, resolus_precedent: null },
  series: [], categories: [], echeances: [], prioritaires: [ticket(7)], anomalies: [],
}
let calls: string[]
let routes: Record<string, unknown>

beforeEach(() => {
  calls = []
  routes = { meta, overview, tickets: { total: 60, niveaux, page: 1, taille: 25,
    tickets: [ticket(1, { niveau: 'hors_delai', heures_restantes: -3.5, risque_actualise: null }), ticket(2)] } }
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    calls.push(url)
    const body = routes[url.split('/')[2].split('?')[0]]
    if (body instanceof Error) throw body
    return new Response(JSON.stringify(body ?? { detail: 'La base analytique ne répond pas.' }), { status: body ? 200 : 503 })
  }))
})

const open = (path: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
  </QueryClientProvider>)

test('formats français', () => {
  expect([duration(.75), duration(-2.0833), duration(52)]).toEqual(['45 min', '2 h 05', '2 j 4 h'])
  expect(points(-.1)).toBe('−10,0 pt')
  expect(percent(null)).toBe('—')
  expect(day('2026-12-18')).toBe('18 déc.')
})

test('la vue d’ensemble montre la situation et la file prioritaire', async () => {
  open('/')
  expect(await screen.findByText('1 immédiat')).toBeTruthy()
  expect(screen.getByText(/−10,0 pt, contre 60,0.% avant/)).toBeTruthy()
  expect(screen.getByText('Affecter maintenant')).toBeTruthy()
  expect(screen.getByRole('link', { name: /Hors délai/ }).getAttribute('href')).toBe('/alertes?level=hors_delai')
})

test('onglets, filtres, tri et pagination sont demandés au serveur', async () => {
  const user = userEvent.setup()
  open('/alertes')
  expect(await screen.findByText('Dépassé de 3 h 30')).toBeTruthy()
  await user.click(screen.getByRole('button', { name: 'Page suivante' }))
  await waitFor(() => expect(calls.at(-1)).toContain('page=2'))
  await user.click(screen.getByRole('button', { name: /^Immédiat/ }))
  await waitFor(() => expect(calls.at(-1)).toContain('level=immediate'))
  expect(calls.at(-1)).not.toContain('page=')
  await user.click(screen.getByRole('button', { name: /Catégorie/ }))
  await user.click(await screen.findByRole('checkbox', { name: 'Retour' }))
  await waitFor(() => expect(calls.at(-1)).toContain('category=Retour'))
  await user.keyboard('{Escape}')
  await user.click(screen.getByRole('button', { name: /Temps restant/ }))
  await waitFor(() => expect(calls.at(-1)).toContain('sort=echeance'))
  await user.type(screen.getByRole('searchbox'), 'a12b')
  await waitFor(() => expect(calls.at(-1)).toContain('q=12'))
})

test('état vide et retour aux données', async () => {
  routes.tickets = { total: 0, niveaux, page: 1, taille: 25, tickets: [] }
  open('/alertes?category=Retour')
  const empty = await screen.findByText('Aucun ticket ne correspond à ces filtres')
  await userEvent.click(within(empty.parentElement!).getByRole('button', { name: 'Effacer les filtres' }))
  await waitFor(() => expect(calls.at(-1)).not.toContain('category'))
})

test('panne de la base et coupure réseau sont expliquées', async () => {
  delete routes.overview
  const { unmount } = open('/')
  expect(await screen.findByText('La base analytique ne répond pas.')).toBeTruthy()
  unmount()
  routes.overview = new TypeError('Failed to fetch')
  open('/')
  expect(await screen.findByText(/Le serveur ne répond pas/)).toBeTruthy()
})

test('un flux arrêté est signalé', async () => {
  routes.meta = { ...meta, fraicheur: { ...meta.fraicheur, etat: 'flux_arrete', flux_actif: false } }
  open('/')
  expect(await screen.findByText(/Le flux temps réel est arrêté/)).toBeTruthy()
})
