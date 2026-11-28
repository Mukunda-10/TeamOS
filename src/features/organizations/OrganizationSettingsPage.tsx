import { useCallback, useEffect, useState } from 'react'
import { Copy, RefreshCw, Settings2, UsersRound } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { useToast } from '@/context/ToastContext'

type JoinSettings = {
  organization_id: string
  organization_name: string
  organization_code: string
  allow_join_requests: boolean
  can_manage: boolean
  can_review: boolean
}
type JoinRequest = {
  id: string
  organization_id: string
  status: 'pending' | 'approved' | 'rejected' | 'cancelled'
  requested_at: string
  applicant_name: string
  applicant_email: string
  reviewed_at: string | null
}

export function OrganizationSettingsPage() {
  const { selectedOrganizationId } = useOrganizationScope()
  const { requestAuthenticatedJson } = useAuth()
  const toast = useToast()
  const [settings, setSettings] = useState<JoinSettings | null>(null)
  const [requests, setRequests] = useState<JoinRequest[]>([])
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [error, setError] = useState('')
  const [reviewError, setReviewError] = useState('')
  const [busyId, setBusyId] = useState('')
  const [copied, setCopied] = useState(false)

  const load = useCallback(async () => {
    if (!selectedOrganizationId) { setSettings(null); setRequests([]); setStatus('ready'); return }
    const root = `/api/v1/organizations/${encodeURIComponent(selectedOrganizationId)}`
    setStatus('loading'); setError(''); setReviewError('')
    try {
      const loaded = await requestAuthenticatedJson<JoinSettings>('GET', `${root}/join-settings`)
      setSettings(loaded)
      setStatus('ready')
      if (loaded.can_review) {
        try { setRequests(await requestAuthenticatedJson<JoinRequest[]>('GET', `${root}/join-requests?status=pending`)) }
        catch (cause) { setReviewError(cause instanceof Error ? cause.message : 'Unable to load join requests.') }
      } else setRequests([])
    } catch (cause) {
      setSettings(null); setRequests([]); setStatus('error')
      setError(cause instanceof Error ? cause.message : 'Unable to load organization settings.')
    }
  }, [requestAuthenticatedJson, selectedOrganizationId])

  useEffect(() => { void load() }, [load])

  async function toggleRequests() {
    if (!settings) return
    setBusyId('settings'); setError('')
    try {
      const enabled = !settings.allow_join_requests
      await requestAuthenticatedJson<unknown>('PATCH', `/api/v1/organizations/${encodeURIComponent(settings.organization_id)}`, { allow_join_requests: enabled })
      await load(); toast(enabled ? 'Join requests enabled' : 'Join requests disabled')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to update join-request settings.') }
    finally { setBusyId('') }
  }

  async function regenerateCode() {
    if (!settings || !window.confirm('Regenerate the organization code? The current code will stop working immediately.')) return
    setBusyId('code'); setError('')
    try {
      await requestAuthenticatedJson<unknown>('POST', `/api/v1/organizations/${encodeURIComponent(settings.organization_id)}/join-code/regenerate`)
      await load(); setCopied(false); toast('Organization code regenerated')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to regenerate the organization code.') }
    finally { setBusyId('') }
  }

  async function copyCode() {
    if (!settings) return
    try { await navigator.clipboard.writeText(settings.organization_code); setCopied(true); toast('Organization code copied') }
    catch { setError('Clipboard access is unavailable. Select and copy the code manually.') }
  }

  async function decide(row: JoinRequest, decision: 'approve' | 'reject') {
    if (!settings) return
    if (decision === 'reject' && !window.confirm(`Reject ${row.applicant_name}’s request?`)) return
    setBusyId(row.id); setReviewError('')
    try {
      await requestAuthenticatedJson<{ status: 'approved' | 'rejected' }>(
        'POST', `/api/v1/organizations/${encodeURIComponent(settings.organization_id)}/join-requests/${encodeURIComponent(row.id)}/${decision}`)
      toast(decision === 'approve' ? 'Join request approved' : 'Join request rejected')
      await load()
    } catch (cause) { setReviewError(cause instanceof Error ? cause.message : 'Unable to review this request.') }
    finally { setBusyId('') }
  }

  return <div className="animate-fade-in">
    <PageHeading title="Organization settings" description={settings?.organization_name ?? 'Manage organization discovery and membership requests.'} />
    {status === 'loading' && <Card className="py-12 text-center text-sm text-slate-500">Loading organization settings…</Card>}
    {status === 'error' && <Card className="p-5"><p role="alert" className="text-sm text-rose-700">{error}</p><Button className="mt-3" variant="outline" onClick={() => void load()}>Retry</Button></Card>}
    {status === 'ready' && settings && <div className="space-y-5">
      <Card className="p-5 sm:p-6"><div className="flex flex-wrap items-start justify-between gap-4"><div><div className="flex items-center gap-2"><Settings2 size={17} className="text-indigo-600" /><h2 className="text-sm font-semibold text-slate-800">Organization join code</h2></div><p className="mt-1 text-xs text-slate-500">Share this code with employees who should request access.</p></div><Badge variant={settings.allow_join_requests ? 'success' : 'neutral'}>{settings.allow_join_requests ? 'Requests enabled' : 'Requests disabled'}</Badge></div><div className="mt-5 flex flex-wrap items-center gap-2"><code className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 font-mono text-lg font-semibold tracking-wider text-slate-800">{settings.organization_code}</code><Button variant="outline" size="sm" onClick={() => void copyCode()}><Copy size={14} />{copied ? 'Copied' : 'Copy code'}</Button>{settings.can_manage && <Button variant="outline" size="sm" disabled={busyId !== ''} onClick={() => void regenerateCode()}><RefreshCw size={14} />{busyId === 'code' ? 'Regenerating…' : 'Regenerate'}</Button>}</div><p className="mt-2 text-[10px] text-slate-400">Regenerating invalidates the previous code. Shareable codes are not organization database IDs.</p>
        {settings.can_manage && <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 pt-4"><div><p className="text-xs font-semibold text-slate-700">Allow join requests</p><p className="mt-1 text-[11px] text-slate-500">Turning this off blocks new requests without changing current members or pending requests.</p></div><Button variant={settings.allow_join_requests ? 'outline' : 'default'} size="sm" disabled={busyId !== ''} onClick={() => void toggleRequests()}>{busyId === 'settings' ? 'Saving…' : settings.allow_join_requests ? 'Disable requests' : 'Enable requests'}</Button></div>}
      </Card>

      {settings.can_review && <Card className="overflow-hidden"><div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div className="flex items-center gap-2"><UsersRound size={16} className="text-indigo-600" /><div><h2 className="text-sm font-semibold text-slate-800">Pending join requests</h2><p className="mt-0.5 text-[10px] text-slate-400">Applicants become Employees after approval.</p></div></div><Button variant="ghost" size="sm" onClick={() => void load()}>Refresh</Button></div>{reviewError && <p role="alert" className="mx-5 mt-4 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{reviewError}</p>}{requests.length ? <div className="divide-y divide-slate-100">{requests.map((row) => <div key={row.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center"><div className="min-w-0 flex-1"><p className="truncate text-sm font-semibold text-slate-800">{row.applicant_name}</p><p className="mt-0.5 truncate text-xs text-slate-500">{row.applicant_email}</p><p className="mt-1 text-[10px] text-slate-400">Requested {new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(row.requested_at))}</p></div><div className="flex gap-2"><Button size="sm" disabled={busyId !== ''} onClick={() => void decide(row, 'approve')}>{busyId === row.id ? 'Working…' : 'Approve'}</Button><Button size="sm" variant="outline" disabled={busyId !== ''} onClick={() => void decide(row, 'reject')}>Reject</Button></div></div>)}</div> : <div className="px-5 py-12 text-center"><p className="text-sm font-medium text-slate-700">No pending requests</p><p className="mt-1 text-xs text-slate-400">New requests will appear here.</p></div>}</Card>}
      {!settings.can_review && <Card className="p-5"><p className="text-sm font-semibold text-slate-800">Join requests</p><p className="mt-1 text-xs text-slate-500">Request review is limited to organization owners and authorized administrators.</p></Card>}
      <p className="text-[10px] text-slate-400">Applicant addresses are shown as stored account email. TeamOS currently has no email-verification state.</p>
      {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
    </div>}
  </div>
}
