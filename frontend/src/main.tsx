import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { App } from './App'
import './index.css'
import { ApiError, type Session } from './lib/api'

const client: QueryClient = new QueryClient({
  // Session expirée : retour à l'écran de connexion, sans perdre la page demandée.
  queryCache: new QueryCache({ onError: (error) => {
    if (error instanceof ApiError && error.status === 401) {
      client.setQueryData<Session>(['session'], (s) => s && { ...s, compte: null })
    }
  } }),
  defaultOptions: { queries: {
    staleTime: 10_000,
    // Une demande refusée (4xx) ne réussira pas mieux au second essai.
    retry: (n, error) => n < 1 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
  } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter><App /></BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
