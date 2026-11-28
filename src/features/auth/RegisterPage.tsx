import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { AuthApiError } from '@/features/auth/authApi'
import { AuthPageLayout } from '@/features/auth/AuthPageLayout'
import { useAuth } from '@/context/AuthContext'

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      await register({ full_name: fullName.trim(), email: email.trim(), password })
      navigate('/login', { replace: true, state: { registered: true } })
    } catch (cause) {
      const message = cause instanceof AuthApiError ? cause.message : 'Unable to create your account. Try again.'
      setError(cause instanceof AuthApiError && cause.status === 429 && cause.retryAfter
        ? `${message} Retry in ${cause.retryAfter} seconds.`
        : message)
    } finally {
      setSubmitting(false)
    }
  }

  return <AuthPageLayout>
    <h1 className="font-display text-[22px] font-bold tracking-[-0.035em] text-slate-900">Create your account</h1>
    <p className="mt-1.5 text-sm text-slate-500">Set up your TeamOS sign-in to get started.</p>
    {error && <div className="mt-5 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-700" role="alert">{error}</div>}
    <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
      <label className="block text-sm font-medium text-slate-700">
        Full name
        <Input className="mt-1.5" type="text" name="full_name" autoComplete="name" required maxLength={200}
          value={fullName} onChange={(event) => setFullName(event.target.value)} />
      </label>
      <label className="block text-sm font-medium text-slate-700">
        Work email
        <Input className="mt-1.5" type="email" name="email" autoComplete="email" required maxLength={254}
          value={email} onChange={(event) => setEmail(event.target.value)} />
      </label>
      <label className="block text-sm font-medium text-slate-700">
        Password
        <Input className="mt-1.5" type="password" name="new-password" autoComplete="new-password" required minLength={12} maxLength={128}
          value={password} onChange={(event) => setPassword(event.target.value)} />
        <span className="mt-1.5 block text-xs font-normal text-slate-400">Use 12–128 characters.</span>
      </label>
      <Button type="submit" className="w-full" disabled={submitting}>
        {submitting ? 'Creating account…' : 'Create account'}
      </Button>
    </form>
    <p className="mt-6 text-center text-sm text-slate-500">
      Already have an account? <Link className="font-semibold text-indigo-600 hover:text-indigo-700" to="/login">Sign in</Link>
    </p>
  </AuthPageLayout>
}
