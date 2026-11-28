import { Navigate, useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'

function SessionLoading() {
  return <main className="flex min-h-screen items-center justify-center bg-[#f7f8fc] px-4">
    <div className="text-center" role="status" aria-live="polite">
      <div className="mx-auto h-8 w-8 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" />
      <p className="mt-4 text-sm font-medium text-slate-600">Restoring your TeamOS session…</p>
    </div>
  </main>
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { status, restoreError, retryRestore } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <SessionLoading />
  if (status === 'error') return <main className="flex min-h-screen items-center justify-center bg-[#f7f8fc] px-4">
    <section className="max-w-md rounded-2xl border border-slate-200 bg-white p-7 text-center shadow-sm" role="alert">
      <h1 className="font-display text-lg font-bold text-slate-900">We couldn’t verify your session</h1>
      <p className="mt-2 text-sm leading-6 text-slate-500">{restoreError || 'Check that TeamOS is available, then try again.'}</p>
      <Button className="mt-5" onClick={() => void retryRestore()}>Try again</Button>
    </section>
  </main>
  if (status !== 'authenticated') {
    return <Navigate to="/login" replace state={{ from: location }} />
  }
  return <>{children}</>
}

export function GuestOnly({ children }: { children: ReactNode }) {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'loading') return <SessionLoading />
  if (status === 'authenticated') {
    const from = (location.state as { from?: { pathname?: string; search?: string } } | null)?.from
    const destination = from ? `${from.pathname || '/'}${from.search || ''}` : '/'
    return <Navigate to={destination} replace />
  }
  return <>{children}</>
}

function OrganizationLoading() {
  return <main className="flex min-h-screen items-center justify-center bg-[#f7f8fc] px-4"><div className="text-center" role="status" aria-live="polite"><div className="mx-auto h-8 w-8 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" /><p className="mt-4 text-sm font-medium text-slate-600">Loading your organizations…</p></div></main>
}

export function RequireOrganization({ children }: { children: ReactNode }) {
  const { organizations, status, error, retry } = useOrganizationStatus()
  if (status === 'loading') return <OrganizationLoading />
  if (status === 'error') return <main className="flex min-h-screen items-center justify-center bg-[#f7f8fc] px-4"><section className="max-w-md rounded-2xl border border-slate-200 bg-white p-7 text-center shadow-sm" role="alert"><h1 className="font-display text-lg font-bold text-slate-900">Your workspaces are unavailable</h1><p className="mt-2 text-sm text-slate-500">{error}</p><Button className="mt-5" onClick={retry}>Try again</Button></section></main>
  if (!organizations.length) return <Navigate to="/onboarding" replace />
  return <>{children}</>
}

export function RequireNoOrganization({ children }: { children: ReactNode }) {
  const { organizations, status } = useOrganizationStatus()
  if (status === 'loading') return <OrganizationLoading />
  if (status === 'error') return <RequireOrganization>{children}</RequireOrganization>
  if (organizations.length) return <Navigate to="/" replace />
  return <>{children}</>
}

function useOrganizationStatus() {
  const { organizations, status, error, retry } = useOrganizationScope()
  return { organizations, status, error, retry }
}
