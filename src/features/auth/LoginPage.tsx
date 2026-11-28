import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { AuthApiError } from '@/features/auth/authApi'
import { AuthPageLayout } from '@/features/auth/AuthPageLayout'
import { useAuth } from '@/context/AuthContext'

export function LoginPage() {
  const { login } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const state = location.state as { from?: { pathname?: string; search?: string }; registered?: boolean } | null
  const destination = state?.from ? `${state.from.pathname || '/'}${state.from.search || ''}` : '/'

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      await login({ email: email.trim(), password })
      navigate(destination, { replace: true })
    } catch (cause) {
      const message = cause instanceof AuthApiError ? cause.message : 'Unable to sign in. Try again.'
      setError(cause instanceof AuthApiError && cause.status === 429 && cause.retryAfter
        ? `${message} Retry in ${cause.retryAfter} seconds.`
        : message)
    } finally {
      setSubmitting(false)
    }
  }

  return <AuthPageLayout>
    <h1 className="font-display text-[22px] font-bold tracking-[-0.035em] text-slate-900">Welcome back</h1>
    <p className="mt-1.5 text-sm text-slate-500">Sign in to continue to your workspace.</p>
    {state?.registered && <div className="mt-5 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm text-emerald-800" role="status">Your account is ready. Sign in to continue.</div>}
    {error && <div className="mt-5 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-700" role="alert">{error}</div>}
    <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
      <label className="block text-sm font-medium text-slate-700">
        Work email
        <Input className="mt-1.5" type="email" name="email" autoComplete="email" required maxLength={254}
          value={email} onChange={(event) => setEmail(event.target.value)} />
      </label>
      <label className="block text-sm font-medium text-slate-700">
        Password
        <Input className="mt-1.5" type="password" name="password" autoComplete="current-password" required
          value={password} onChange={(event) => setPassword(event.target.value)} />
      </label>
      <Button type="submit" className="w-full" disabled={submitting}>
        {submitting ? 'Signing in…' : 'Sign in'}
      </Button>
    </form>
    <p className="mt-6 text-center text-sm text-slate-500">
      New to TeamOS? <Link className="font-semibold text-indigo-600 hover:text-indigo-700" to="/register">Create an account</Link>
    </p>
  </AuthPageLayout>
}
