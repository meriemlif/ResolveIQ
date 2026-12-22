import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeAll, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'
import { day, duration, percent, points } from './lib/format'

// Le dessin des graphiques demande un vrai navigateur ; leurs options, elles, sont bien calculées.
vi.mock('./components/Chart', async (original) => ({
  ...(await original<object>()), ChartPanel: ({ title }: { title: string }) => <h2>{title}</h2>,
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
const session = (role_libelle: string, ...permissions: string[]) => ({
  produit: meta.produit, compte: { identifiant: 'essai', role: 'r', role_libelle, permissions },
})
const manager = session('Responsable du support', 'pilotage', 'analyse', 'decision', 'equipes', 'satisfaction', 'modeles', 'qualite')
// Le mock partiel conserve les options réelles. Charger ECharts hors du délai
// d'attente du DOM, sans précharger la route ni simuler ses données calculées.
beforeAll(async () => { await import('./components/Chart') })
configure({ asyncUtilTimeout: 5000 })
let calls: string[]
let bodies: unknown[]
let routes: Record<string, unknown>

beforeEach(() => {
  calls = []
  bodies = []
  routes = { session: manager, meta, overview, tickets: { total: 60, niveaux, page: 1, taille: 25,
    tickets: [ticket(1, { niveau: 'hors_delai', heures_restantes: -3.5, risque_actualise: null }), ticket(2)] } }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(url)
    if (init?.body) bodies.push(JSON.parse(String(init.body)))
    if (init?.method === 'DELETE') { routes.session = { produit: meta.produit, compte: null }; return new Response(null, { status: 204 }) }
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

test('un calcul ancien est distingué d’un arrêt du flux', async () => {
  routes.meta = { ...meta, fraicheur: { ...meta.fraicheur, etat: 'obsolete' } }
  open('/alertes')
  expect(await screen.findByText(/Le flux répond mais les indicateurs sont anciens/)).toBeTruthy()
  expect(screen.queryByText(/Le flux temps réel est arrêté/)).toBeNull()
})

test('un flux arrêté est signalé', async () => {
  routes.meta = { ...meta, fraicheur: { ...meta.fraicheur, etat: 'flux_arrete', flux_actif: false } }
  open('/')
  expect(await screen.findByText(/Le flux temps réel est arrêté/)).toBeTruthy()
})

test('sans compte, seule la connexion est affichée, puis l’application s’ouvre', async () => {
  const user = userEvent.setup()
  routes.session = { produit: meta.produit, compte: null }
  open('/alertes')
  expect(await screen.findByRole('heading', { name: 'Connexion' })).toBeTruthy()
  expect(calls.some((c) => c.includes('/tickets'))).toBe(false)
  await user.type(screen.getByLabelText('Identifiant'), 'essai')
  await user.type(screen.getByLabelText('Mot de passe'), 'un-mot-de-passe')
  routes.session = manager
  await user.click(screen.getByRole('button', { name: 'Se connecter' }))
  expect(await screen.findByRole('heading', { name: 'Centre d’alertes' })).toBeTruthy()
  expect(bodies).toEqual([{ identifiant: 'essai', mot_de_passe: 'un-mot-de-passe' }])
})

test('le menu et les pages suivent les permissions du rôle', async () => {
  routes.session = session('Administrateur technique', 'pilotage', 'modeles', 'qualite', 'supervision', 'comptes')
  open('/equipes')
  expect(await screen.findByText('« Équipes » n’est pas ouvert à votre rôle')).toBeTruthy()
  expect(calls.some((c) => c.includes('/equipes'))).toBe(false)
  expect(screen.queryByRole('link', { name: 'Équipes' })).toBeNull()
  expect(screen.getByRole('link', { name: 'Comptes' })).toBeTruthy()
})

test('la déconnexion ramène à la page de connexion', async () => {
  open('/alertes')
  await userEvent.click(await screen.findByRole('button', { name: /déconnecter/i }))
  expect(await screen.findByRole('heading', { name: 'Connexion' })).toBeTruthy()
})

test('un ticket ouvre sa fiche : risque, facteurs, calcul vérifiable', async () => {
  const user = userEvent.setup()
  open('/alertes')
  await screen.findByText('Dépassé de 3 h 30')
  // 1 / (1 + exp(−(−1 + 1,5 − 0,9))) = 40,1 %
  routes.tickets = { ticket: ticket(2, { risque_initial: .4013 }), evenements: [{ action: 'créé', date: '2026-12-19T08:00:00Z', source: 'streaming' }],
    explication: { facteurs: [
      { facteur: 'file', log_odds: 1.5, risque_sans: .13, valeur: 500, moyenne: 150 },
      { facteur: 'categorie', log_odds: -.9, risque_sans: .62, valeur: null, moyenne: null }],
    risque_moyen: .269, log_odds: -.4, log_odds_moyen: -1, ecart: 0, variables: { hour: 8, weekday: 6, description_length: 80, description_missing: 0 } } }
  await user.click(screen.getByRole('button', { name: 'Ouvrir la fiche du ticket 2' }))
  const sheet = await screen.findByRole('dialog', { name: 'Ticket 2' })
  expect(await within(sheet).findByText(/Ce qui pèse le plus à la hausse : tickets ouverts à la création/)).toBeTruthy()
  expect(within(sheet).getByText(/À la baisse : catégorie/)).toBeTruthy()
  expect(within(sheet).getByText(/^[−-]0,4000$/)).toBeTruthy()
  await user.keyboard('{Escape}')
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})

test('le simulateur montre les deux erreurs et n’écrit rien', async () => {
  const point = (seuil: number, extra = {}) => ({ seuil, vp: 80, fp: 30, fn: 20, vn: 70, accuracy: .75, precision: .727, recall: .8, f1: .76, signales: 110, signales_par_jour: 11, cout: 90, tient_dans_capacite: true, ...extra })
  const projection = { en_attente: 50, signales: 30, depassements_attendus_signales: 20, depassements_attendus_total: 25 }
  const low = { vp: 95, fp: 60, fn: 5, vn: 40, precision: .613, recall: .95, signales: 155 }
  routes.simulateur = {
    modele: { nom: 'm', version: '4' }, jeux: ['test', 'réserve'], seuil_actuel: .48, seuil_simule: .48,
    hypotheses: { capacite: 24, cout_fn: 3, cout_fp: 1, rappel_cible: .9, precision_cible: .7 },
    historique: { jeu: 'réserve', jours: 10, tickets: 200, actuel: point(.48),
      courbe: Array.from({ length: 101 }, (_, i) => point(i / 100, i <= 30 ? low : {})), scenarios: [{ ...point(.25, low), scenario: 'rappel' }] },
    projection: { actuel: projection, simule: projection }, priorisation: [],
  }
  routes.modeles = { jeux: [], evaluation: [] }
  open('/simulateur')
  expect(await screen.findByText(/Le seuil en service détecte 80/)).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: /Manquer moins de/ }))
  expect(await screen.findByText(/15 dépassements détectés en plus, 30 fausses alertes en plus/)).toBeTruthy()
  await waitFor(() => expect(calls.at(-1)).toContain('seuil=0.25'))
  expect(bodies).toEqual([])
})
