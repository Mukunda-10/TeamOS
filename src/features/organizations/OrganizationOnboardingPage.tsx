import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, Building2, CheckCircle2, Clock3, Search, UsersRound, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { AuthApiError } from '@/features/auth/authApi'
import { useOrganizationScope, type OwnJoinRequest } from '@/context/OrganizationContext'
import { useAuth } from '@/context/AuthContext'

type Action = 'create' | 'join' | 'lookup' | 'join-request'
function errorMessage(error: unknown, action: Action) {
  if (error instanceof AuthApiError) {
    if (error.status === 401) return 'Your session expired. Sign in again to continue.'
    if (error.status === 409) return action === 'join-request' ? 'You already belong to this organization or have a pending request.' : 'This invitation was already accepted or the account is already a member.'
    if (error.status === 410) return 'This invitation is invalid or has expired. Ask the organization owner for a new invitation.'
    if (error.status === 422) return action === 'create' ? 'Enter an organization name between 2 and 200 characters.' : 'Enter a valid invitation token or organization code.'
    if (error.status === 403) return 'This invitation belongs to a different email address. Sign in with the invited account.'
    if (error.status === 404) return 'The organization is unavailable. Check the code or ask an owner for help.'
    if (error.status === 429) return 'Too many attempts. Wait a little while before trying again.'
    return error.message
  }
  return error instanceof Error ? error.message : 'The request could not be completed. Try again.'
}
function statusStyle(status: OwnJoinRequest['status']) {
  return status === 'approved' ? 'bg-emerald-50 text-emerald-700' : status === 'rejected' ? 'bg-rose-50 text-rose-700' : status === 'cancelled' ? 'bg-slate-100 text-slate-600' : 'bg-amber-50 text-amber-700'
}

export function OrganizationOnboardingPage({ invitationOnly = false }: { invitationOnly?: boolean }) {
  const { user, logout } = useAuth()
  const { createOrganization, acceptInvitation, lookupOrganization, submitJoinRequest,
    listMyJoinRequests, cancelJoinRequest, refreshOrganizations } = useOrganizationScope()
  const location = useLocation()
  const navigate = useNavigate()
  const [organizationName, setOrganizationName] = useState('')
  const [invitationToken, setInvitationToken] = useState('')
  const [joinCode, setJoinCode] = useState('')
  const [foundOrganization, setFoundOrganization] = useState<{ name: string; organization_code: string } | null>(null)
  const [myRequests, setMyRequests] = useState<OwnJoinRequest[]>([])
  const [createError, setCreateError] = useState('')
  const [joinError, setJoinError] = useState('')
  const [requestError, setRequestError] = useState('')
  const [requestsError, setRequestsError] = useState('')
  const [logoutError, setLogoutError] = useState('')
  const [pending, setPending] = useState<Action | null>(null)
  const pendingRef = useRef(false)

  const refreshOwnRequests = useCallback(async () => {
    try {
      const rows = await listMyJoinRequests()
      setMyRequests(rows)
      setRequestsError('')
      if (rows.some((row) => row.status === 'approved')) {
        const organizations = await refreshOrganizations()
        if (organizations.length) navigate('/', { replace: true })
      }
    } catch (cause) {
      setRequestsError(cause instanceof Error ? cause.message : 'Unable to load your join-request status.')
    }
  }, [listMyJoinRequests, navigate, refreshOrganizations])

  useEffect(() => {
    const token = new URLSearchParams(location.search).get('token')
    if (!token) return
    setInvitationToken(token)
    navigate(location.pathname, { replace: true })
  }, [location.pathname, location.search, navigate])

  useEffect(() => {
    void refreshOwnRequests()
    const timer = window.setInterval(() => void refreshOwnRequests(), 15_000)
    return () => window.clearInterval(timer)
  }, [refreshOwnRequests])

  async function submitCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (pendingRef.current) return
    const normalizedName = organizationName.trim()
    if (normalizedName.length < 2 || normalizedName.length > 200) { setCreateError('Enter an organization name between 2 and 200 characters.'); return }
    pendingRef.current = true; setPending('create'); setCreateError('')
    try { await createOrganization(normalizedName); navigate('/', { replace: true }) }
    catch (error) { setCreateError(errorMessage(error, 'create')) }
    finally { pendingRef.current = false; setPending(null) }
  }

  async function lookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (pendingRef.current) return
    pendingRef.current = true; setPending('lookup'); setRequestError(''); setFoundOrganization(null)
    try { setFoundOrganization(await lookupOrganization(joinCode)) }
    catch (error) { setRequestError(errorMessage(error, 'lookup')) }
    finally { pendingRef.current = false; setPending(null) }
  }

  async function requestAccess() {
    if (pendingRef.current || !foundOrganization) return
    pendingRef.current = true; setPending('join-request'); setRequestError('')
    try {
      await submitJoinRequest(foundOrganization.organization_code)
      setJoinCode('')
      setFoundOrganization(null)
      await refreshOwnRequests()
    } catch (error) { setRequestError(errorMessage(error, 'join-request')) }
    finally { pendingRef.current = false; setPending(null) }
  }

  async function submitInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (pendingRef.current) return
    const token = invitationToken.trim()
    if (!token) { setJoinError('Enter the invitation token from your organization invitation.'); return }
    pendingRef.current = true; setPending('join'); setJoinError('')
    try { await acceptInvitation(token); setInvitationToken(''); navigate('/', { replace: true }) }
    catch (error) { setJoinError(errorMessage(error, 'join')) }
    finally { pendingRef.current = false; setPending(null) }
  }

  async function cancelRequest(row: OwnJoinRequest) {
    try { await cancelJoinRequest(row.id); await refreshOwnRequests() }
    catch (error) { setRequestsError(error instanceof Error ? error.message : 'Unable to cancel the request.') }
  }

  return <main className="min-h-screen bg-[#f7f8fc] px-4 py-10 sm:px-6">
    <div className="mx-auto max-w-4xl">
      <div className="mb-8 flex items-center justify-between"><div className="flex items-center gap-3"><span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-violet-400 to-indigo-500 text-white shadow-md"><Building2 size={19} /></span><span className="text-xl font-bold tracking-[-0.045em] text-slate-900">team<span className="font-medium text-indigo-500">OS</span></span></div>
        <div className="flex items-center gap-3"><span className="hidden text-xs text-slate-500 sm:inline">Signed in as {user?.email}</span><button onClick={async () => { setLogoutError(''); try { await logout(); navigate('/login', { replace: true }) } catch (error) { setLogoutError(error instanceof Error ? error.message : 'Unable to sign out.') } }} className="text-xs font-semibold text-slate-500 hover:text-indigo-600">Sign out</button></div>
      </div>
      {logoutError && <p className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">{logoutError}</p>}
      <div className="mb-7 max-w-2xl"><p className="text-[10px] font-bold uppercase tracking-[0.16em] text-indigo-500">Workspace setup</p><h1 className="mt-2 font-display text-3xl font-bold tracking-[-0.04em] text-slate-900">{invitationOnly ? 'Join your organization' : 'Create or join a workspace'}</h1><p className="mt-2 text-sm leading-6 text-slate-500">{invitationOnly ? 'Join with an organization code or use the invitation provided by your organization.' : 'Your TeamOS account is ready. Create a workspace, request to join, or accept an invitation.'}</p></div>
      <div className={`grid gap-5 ${invitationOnly ? 'mx-auto max-w-xl grid-cols-1' : 'grid-cols-1 lg:grid-cols-2'}`}>
        {!invitationOnly && <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-panel sm:p-7"><span className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><Building2 size={20} /></span><h2 className="mt-5 text-lg font-semibold tracking-tight text-slate-900">Create an organization</h2><p className="mt-1 text-sm leading-5 text-slate-500">Set up a shared workspace. You’ll become its owner.</p>
          {createError && <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-700" role="alert">{createError}</p>}
          <form className="mt-5 space-y-4" onSubmit={submitCreate}><label className="block text-xs font-semibold text-slate-700">Organization name<Input className="mt-1.5" name="organization_name" autoComplete="organization" required minLength={2} maxLength={200} value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} placeholder="e.g. Northstar Studio" disabled={pending !== null} /></label><Button className="w-full" type="submit" disabled={pending !== null}>{pending === 'create' ? 'Creating workspace…' : <>Create organization <ArrowRight size={15} /></>}</Button></form>
        </section>}
        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-panel sm:p-7"><span className="flex h-11 w-11 items-center justify-center rounded-xl bg-violet-50 text-violet-600"><UsersRound size={20} /></span><h2 className="mt-5 text-lg font-semibold tracking-tight text-slate-900">Join an organization</h2><p className="mt-1 text-sm leading-5 text-slate-500">Find a workspace using its shareable organization code, or accept an invitation.</p>
          <form className="mt-5 space-y-3" onSubmit={lookup}><label className="block text-xs font-semibold text-slate-700">Organization code<Input className="mt-1.5 font-mono uppercase" autoComplete="off" required minLength={15} maxLength={15} value={joinCode} onChange={(event) => { setJoinCode(event.target.value.toUpperCase()); setFoundOrganization(null) }} placeholder="TM-XXXXXXXXXXXX" disabled={pending !== null} /></label><Button className="w-full" type="submit" variant="outline" disabled={pending !== null}>{pending === 'lookup' ? 'Looking up…' : <><Search size={15} /> Find organization</>}</Button></form>
          {foundOrganization && <div className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50/60 p-4"><p className="text-[10px] font-semibold uppercase tracking-wider text-indigo-500">Organization found</p><p className="mt-1 text-sm font-semibold text-slate-800">{foundOrganization.name}</p><p className="mt-1 font-mono text-[11px] text-slate-500">{foundOrganization.organization_code}</p><Button className="mt-3 w-full" disabled={pending !== null} onClick={() => void requestAccess()}>{pending === 'join-request' ? 'Submitting…' : 'Request to join'}</Button><p className="mt-2 text-[10px] leading-4 text-slate-500">An organization owner or authorized administrator must approve your request.</p></div>}
          {requestError && <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-700" role="alert">{requestError}</p>}
          <div className="my-5 flex items-center gap-3 text-[10px] font-semibold uppercase tracking-wider text-slate-300"><span className="h-px flex-1 bg-slate-100" />Or use an invitation<span className="h-px flex-1 bg-slate-100" /></div>
          {joinError && <p className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-700" role="alert">{joinError}</p>}
          <form className="space-y-3" onSubmit={submitInvitation}><label className="block text-xs font-semibold text-slate-700">Invitation token<Input className="mt-1.5 font-mono text-xs" name="invitation_token" autoComplete="off" required value={invitationToken} onChange={(event) => setInvitationToken(event.target.value)} placeholder="Paste your invitation token" disabled={pending !== null} /></label><Button className="w-full" type="submit" variant={invitationOnly ? 'default' : 'outline'} disabled={pending !== null}>{pending === 'join' ? 'Accepting invitation…' : <>Accept invitation <CheckCircle2 size={15} /></>}</Button><p className="text-[11px] leading-5 text-slate-400">Invitations expire after seven days and are valid only for the email address they were sent to.</p></form>
        </section>
      </div>
      <section className="mt-6 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-panel sm:p-7"><div className="flex items-center justify-between"><div><h2 className="text-base font-semibold text-slate-900">Your join requests</h2><p className="mt-1 text-xs text-slate-500">Only your requests are shown here. Status is refreshed automatically.</p></div><button onClick={() => void refreshOwnRequests()} className="text-xs font-semibold text-indigo-600 hover:text-indigo-700">Refresh</button></div>
        {requestsError && <p role="alert" className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{requestsError}</p>}
        {myRequests.length ? <div className="mt-4 divide-y divide-slate-100">{myRequests.map((row) => <div key={row.id} className="flex flex-wrap items-center gap-3 py-3"><span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium text-slate-800">{row.organization_name}</span><span className="text-[10px] text-slate-400">Requested {new Intl.DateTimeFormat('en', { dateStyle: 'medium' }).format(new Date(row.requested_at))}</span></span><span className={`rounded-full px-2.5 py-1 text-[10px] font-semibold capitalize ${statusStyle(row.status)}`}>{row.status}</span>{row.status === 'pending' && <button aria-label={`Cancel request for ${row.organization_name}`} onClick={() => void cancelRequest(row)} className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"><XCircle size={16} /></button>}{row.status === 'pending' && <Clock3 size={14} className="text-amber-500" />}</div>)}</div> : <p className="mt-4 text-xs text-slate-400">No join requests yet.</p>}
      </section>
      {!invitationOnly && <p className="mt-6 text-center text-xs text-slate-400">Already have an invitation? Paste its token above or open the invitation link.</p>}
    </div>
  </main>
}
