import { useQueryClient } from '@tanstack/react-query'
import { Eye, EyeOff } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Logo } from '../components/Logo'
import { send, type Session } from '../lib/api'

const FIELD = 'h-10 w-full rounded-md border border-line-strong bg-surface px-3 outline-offset-0'

export function Login({ product }: { product: Session['produit'] }) {
  const client = useQueryClient()
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError(undefined)
    try {
      client.setQueryData(['session'], await send<Session>('POST', '/session', Object.fromEntries(form)))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <main className="grid min-h-dvh place-items-center bg-night px-4 py-10">
      <div className="w-full max-w-[360px]">
        <p className="flex items-center gap-2.5 text-lg font-semibold tracking-tight text-white"><Logo />{product.name}</p>
        <p className="mt-1 text-white/75">{product.tagline}</p>
        <form onSubmit={submit} className="mt-6 space-y-4 rounded-panel bg-surface p-5">
          <h1 className="text-lg font-semibold">Connexion</h1>
          <label className="block space-y-1.5 font-medium">
            <span>Identifiant</span>
            <input name="identifiant" required maxLength={60} autoComplete="username" autoCapitalize="none" autoFocus className={FIELD} />
          </label>
          <div className="space-y-1.5">
            <label htmlFor="mot_de_passe" className="block font-medium">Mot de passe</label>
            <div className="relative">
              <input id="mot_de_passe" name="mot_de_passe" type={visible ? 'text' : 'password'} required maxLength={200}
                autoComplete="current-password" className={`${FIELD} pr-11`} />
              <button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? 'Masquer le mot de passe' : 'Afficher le mot de passe'}
                className="absolute inset-y-0 right-0 grid w-10 place-items-center text-ink-3 hover:text-ink">
                {visible ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>
          {error && <p role="alert" className="text-sm text-critical">{error}</p>}
          <button disabled={busy} className="h-10 w-full rounded-md bg-brand font-medium text-white hover:bg-brand-deep disabled:opacity-60">
            {busy ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>
        <p className="mt-4 text-xs text-white/75">Projet académique. Toutes les données affichées sont synthétiques.</p>
      </div>
    </main>
  )
}
