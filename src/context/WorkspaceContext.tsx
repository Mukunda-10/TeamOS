import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import type { Team, TeamCreateInput, TeamMember, TeamUpdateInput } from '@/features/teams/teamsApi'
import type { Project, ProjectCreateInput, ProjectUpdateInput } from '@/features/projects/projectsApi'
import type { Task, TaskCreateInput, TaskUpdateInput } from '@/features/tasks/tasksApi'

type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
type WorkspaceValue = {
  projects: Project[]
  tasks: Task[]
  teams: Team[]
  teamMembers: Record<string, TeamMember[]>
  teamMemberListsAvailable: Record<string, boolean>
  status: 'loading' | 'ready' | 'error'
  error: string | null
  refresh: () => Promise<void>
  createTeam: (input: TeamCreateInput) => Promise<void>
  updateTeam: (id: string, input: TeamUpdateInput) => Promise<void>
  addTeamMember: (id: string, membershipId: string, isLead?: boolean) => Promise<void>
  removeTeamMember: (id: string, membershipId: string) => Promise<void>
  createProject: (input: ProjectCreateInput) => Promise<void>
  updateProject: (id: string, input: ProjectUpdateInput) => Promise<void>
  addProjectMember: (id: string, membershipId: string) => Promise<void>
  createTask: (input: TaskCreateInput) => Promise<void>
  updateTask: (id: string, input: TaskUpdateInput) => Promise<void>
  deleteTask: (id: string) => Promise<void>
}
const WorkspaceContext = createContext<WorkspaceValue | null>(null)

async function getAllPages<T>(get: <R>(method: Method, path: string, body?: unknown) => Promise<R>, path: string): Promise<T[]> {
  const pageSize = 100
  const rows: T[] = []
  for (let offset = 0; ; offset += pageSize) {
    const page = await get<T[]>('GET', `${path}?limit=${pageSize}&offset=${offset}`)
    rows.push(...page)
    if (page.length < pageSize) return rows
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { user, requestAuthenticatedJson } = useAuth()
  const { selectedOrganizationId } = useOrganizationScope()
  const [projects, setProjects] = useState<Project[]>([])
  const [tasks, setTasks] = useState<Task[]>([])
  const [teams, setTeams] = useState<Team[]>([])
  const [teamMembers, setTeamMembers] = useState<Record<string, TeamMember[]>>({})
  const [teamMemberListsAvailable, setTeamMemberListsAvailable] = useState<Record<string, boolean>>({})
  const [status, setStatus] = useState<WorkspaceValue['status']>('loading')
  const [error, setError] = useState<string | null>(null)
  const [loadedScope, setLoadedScope] = useState<string | null>(null)
  const requestRef = useRef(requestAuthenticatedJson)
  const orgRef = useRef(selectedOrganizationId)
  const identityRef = useRef({ organizationId: selectedOrganizationId, userId: user?.id ?? null })
  useEffect(() => { requestRef.current = requestAuthenticatedJson }, [requestAuthenticatedJson])
  useEffect(() => { orgRef.current = selectedOrganizationId; identityRef.current = { organizationId: selectedOrganizationId, userId: user?.id ?? null } }, [selectedOrganizationId, user?.id])

  const request = useCallback(<T,>(method: Method, path: string, body?: unknown) => requestRef.current<T>(method, path, body), [])
  const base = useCallback(() => {
    if (!orgRef.current) throw new Error('Select an organization before working with teams, projects or tasks.')
    return `/api/v1/organizations/${encodeURIComponent(orgRef.current)}`
  }, [])

  const refresh = useCallback(async () => {
    const orgId = orgRef.current
    if (!orgId || !user) {
      setProjects([]); setTasks([]); setTeams([]); setTeamMembers({}); setTeamMemberListsAvailable({}); setStatus('ready'); setError(null)
      setLoadedScope(`${user?.id ?? 'anonymous'}:none`)
      return
    }
    const scopeKey = `${user.id}:${orgId}`
    const isCurrentScope = () => identityRef.current.organizationId === orgId && identityRef.current.userId === user.id
    const root = `/api/v1/organizations/${encodeURIComponent(orgId)}`
    setStatus('loading'); setError(null)
    try {
      const [nextTeams, nextProjects, nextTasks] = await Promise.all([
        getAllPages<Team>(request, `${root}/teams`),
        getAllPages<Project>(request, `${root}/projects`),
        getAllPages<Task>(request, `${root}/tasks`),
      ])
      if (!isCurrentScope()) return
      setTeams(nextTeams)
      setProjects(nextProjects)
      setTasks(nextTasks)
      const memberEntries = await Promise.all(nextTeams.map(async (team) => {
        try { return { id: team.id, rows: await request<TeamMember[]>('GET', `${root}/teams/${encodeURIComponent(team.id)}/members`), available: true } }
        catch { return { id: team.id, rows: [], available: false } }
      }))
      if (!isCurrentScope()) return
      setTeamMembers(Object.fromEntries(memberEntries.map((entry) => [entry.id, entry.rows])))
      setTeamMemberListsAvailable(Object.fromEntries(memberEntries.map((entry) => [entry.id, entry.available])))
      setStatus('ready')
      setLoadedScope(scopeKey)
    } catch (cause) {
      if (!isCurrentScope()) return
      setProjects([]); setTasks([]); setTeams([]); setTeamMembers({}); setTeamMemberListsAvailable({})
      setStatus('error')
      setError(cause instanceof Error ? cause.message : 'Unable to load workspace data.')
      setLoadedScope(scopeKey)
    }
  }, [request, user])

  useEffect(() => {
    setProjects([]); setTasks([]); setTeams([]); setTeamMembers({}); setTeamMemberListsAvailable({})
    void refresh()
  }, [selectedOrganizationId, user?.id, refresh])

  const mutate = useCallback(async (method: Method, suffix: string, body?: unknown) => {
    const root = base()
    await request<unknown>(method, `${root}${suffix}`, body)
    await refresh()
  }, [base, refresh, request])

  const scopeMatches = loadedScope === (selectedOrganizationId && user ? `${user.id}:${selectedOrganizationId}` : `${user?.id ?? 'anonymous'}:none`)
  const value = useMemo<WorkspaceValue>(() => ({
    projects: scopeMatches ? projects : [], tasks: scopeMatches ? tasks : [], teams: scopeMatches ? teams : [], teamMembers: scopeMatches ? teamMembers : {}, teamMemberListsAvailable: scopeMatches ? teamMemberListsAvailable : {},
    status: scopeMatches ? status : 'loading', error: scopeMatches ? error : null, refresh,
    createTeam: (input) => mutate('POST', '/teams', input),
    updateTeam: (id, input) => mutate('PATCH', `/teams/${encodeURIComponent(id)}`, input),
    addTeamMember: (id, membershipId, isLead = false) => mutate('POST', `/teams/${encodeURIComponent(id)}/members`, {
      organization_membership_id: membershipId, is_lead: isLead,
      permissions: isLead ? ['teams.read', 'teams.manage'] : ['teams.read'],
    }),
    removeTeamMember: (id, membershipId) => mutate('DELETE', `/teams/${encodeURIComponent(id)}/members/${encodeURIComponent(membershipId)}`),
    createProject: (input) => mutate('POST', '/projects', input),
    updateProject: (id, input) => mutate('PATCH', `/projects/${encodeURIComponent(id)}`, input),
    addProjectMember: (id, membershipId) => mutate('POST', `/projects/${encodeURIComponent(id)}/members`, { organization_membership_id: membershipId, permissions: ['projects.read'] }),
    createTask: (input) => mutate('POST', '/tasks', input),
    updateTask: (id, input) => mutate('PATCH', `/tasks/${encodeURIComponent(id)}`, input),
    deleteTask: (id) => mutate('DELETE', `/tasks/${encodeURIComponent(id)}`),
  }), [projects, tasks, teams, teamMembers, teamMemberListsAvailable, status, error, refresh, mutate, scopeMatches])

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
}

export function useWorkspace() {
  const value = useContext(WorkspaceContext)
  if (!value) throw new Error('useWorkspace must be used inside WorkspaceProvider')
  return value
}
