import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useAuth } from '@/context/AuthContext'

export type Organization = {
  id: string
  name: string
  status: string
  owner_membership_id: string | null
  created_at: string
}

export type JoinRequestStatus = 'pending' | 'approved' | 'rejected' | 'cancelled'
export type OwnJoinRequest = {
  id: string
  status: JoinRequestStatus
  requested_at: string
  reviewed_at: string | null
  organization_name: string
  organization_code: string
}

type OrganizationContextValue = {
  organizations: Organization[]
  selectedOrganization: Organization | null
  selectedOrganizationId: string | null
  selectOrganization: (id: string) => void
  status: 'loading' | 'ready' | 'error'
  error: string | null
  retry: () => void
  createOrganization: (name: string) => Promise<Organization>
  acceptInvitation: (token: string) => Promise<Organization>
  lookupOrganization: (code: string) => Promise<{ name: string; organization_code: string }>
  submitJoinRequest: (code: string) => Promise<OwnJoinRequest>
  listMyJoinRequests: () => Promise<OwnJoinRequest[]>
  cancelJoinRequest: (requestId: string) => Promise<void>
  refreshOrganizations: () => Promise<Organization[]>
}

const OrganizationContext = createContext<OrganizationContextValue | null>(null)

export function OrganizationProvider({ children }: { children: ReactNode }) {
  const { user, getAuthenticatedJson, postAuthenticatedJson, requestAuthenticatedJson } = useAuth()
  const [organizations, setOrganizations] = useState<Organization[]>([])
  const [selectedOrganizationId, setSelectedOrganizationId] = useState<string | null>(null)
  const [status, setStatus] = useState<OrganizationContextValue['status']>('loading')
  const [loadedUserId, setLoadedUserId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const requestRef = useRef(getAuthenticatedJson)
  const postRef = useRef(postAuthenticatedJson)
  const apiRef = useRef(requestAuthenticatedJson)

  useEffect(() => { requestRef.current = getAuthenticatedJson }, [getAuthenticatedJson])
  useEffect(() => { postRef.current = postAuthenticatedJson }, [postAuthenticatedJson])
  useEffect(() => { apiRef.current = requestAuthenticatedJson }, [requestAuthenticatedJson])
  useEffect(() => {
    let cancelled = false
    setOrganizations([])
    setSelectedOrganizationId(null)
    setError(null)
    if (!user) {
      setLoadedUserId(null)
      setStatus('ready')
      return
    }
    setStatus('loading')
    void requestRef.current<Organization[]>('/api/v1/organizations').then((rows) => {
      if (cancelled) return
      setOrganizations(rows)
      setSelectedOrganizationId(rows[0]?.id ?? null)
      setLoadedUserId(user.id)
      setStatus('ready')
    }).catch((cause: unknown) => {
      if (cancelled) return
      setStatus('error')
      setLoadedUserId(user.id)
      setError(cause instanceof Error ? cause.message : 'Unable to load your organizations.')
    })
    return () => { cancelled = true }
  }, [user?.id, attempt])

  const selectOrganization = useCallback((id: string) => {
    if (organizations.some((organization) => organization.id === id)) setSelectedOrganizationId(id)
  }, [organizations])
  const createOrganization = useCallback(async (name: string) => {
    const created = await postRef.current<Organization>('/api/v1/organizations', { name })
    setOrganizations((rows) => [...rows.filter((row) => row.id !== created.id), created].sort((a, b) => a.name.localeCompare(b.name)))
    setSelectedOrganizationId(created.id)
    setStatus('ready')
    setError(null)
    return created
  }, [])
  const acceptInvitation = useCallback(async (token: string) => {
    const membership = await postRef.current<{ organization_id: string }>('/api/v1/organizations/invitations/accept', { token })
    setStatus('loading')
    const rows = await requestRef.current<Organization[]>('/api/v1/organizations')
    const joined = rows.find((row) => row.id === membership.organization_id)
    if (!joined) throw new Error('The invitation was accepted, but the organization list could not be refreshed. Retry to continue.')
    setOrganizations(rows)
    setSelectedOrganizationId(joined.id)
    setStatus('ready')
    setError(null)
    return joined
  }, [])
  const refreshOrganizations = useCallback(async () => {
    const rows = await requestRef.current<Organization[]>('/api/v1/organizations')
    setOrganizations(rows)
    setSelectedOrganizationId((current) => rows.some((row) => row.id === current) ? current : rows[0]?.id ?? null)
    setLoadedUserId(user?.id ?? null)
    setStatus('ready')
    setError(null)
    return rows
  }, [user?.id])
  const lookupOrganization = useCallback((code: string) =>
    requestRef.current<{ name: string; organization_code: string }>(`/api/v1/organizations/lookup/${encodeURIComponent(code.trim())}`), [])
  const submitJoinRequest = useCallback((code: string) =>
    postRef.current<OwnJoinRequest>('/api/v1/organizations/join-requests', { organization_code: code.trim() }), [])
  const listMyJoinRequests = useCallback(() =>
    requestRef.current<OwnJoinRequest[]>('/api/v1/organizations/join-requests/mine'), [])
  const cancelJoinRequest = useCallback(async (requestId: string) => {
    await apiRef.current<undefined>('DELETE', `/api/v1/organizations/join-requests/${encodeURIComponent(requestId)}`)
  }, [])
  const retry = useCallback(() => setAttempt((value) => value + 1), [])
  const currentUserLoaded = !user || loadedUserId === user.id
  const visibleOrganizations = currentUserLoaded ? organizations : []
  const visibleStatus = currentUserLoaded ? status : 'loading'
  const value: OrganizationContextValue = {
    organizations: visibleOrganizations,
    selectedOrganization: visibleOrganizations.find((row) => row.id === selectedOrganizationId) ?? null,
    selectedOrganizationId: visibleOrganizations.some((row) => row.id === selectedOrganizationId) ? selectedOrganizationId : null,
    selectOrganization,
    status: visibleStatus,
    error: currentUserLoaded ? error : null,
    retry,
    createOrganization,
    acceptInvitation,
    lookupOrganization,
    submitJoinRequest,
    listMyJoinRequests,
    cancelJoinRequest,
    refreshOrganizations,
  }

  return <OrganizationContext.Provider value={value}>{children}</OrganizationContext.Provider>
}

export function useOrganizationScope() {
  const value = useContext(OrganizationContext)
  if (!value) throw new Error('useOrganizationScope must be used inside OrganizationProvider.')
  return value
}
