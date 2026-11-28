import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { ArrowUpRight, CalendarDays, Check, Filter, Plus, Search, SlidersHorizontal, Users } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Modal } from '@/components/ui/modal'
import { Progress } from '@/components/ui/progress'
import { useWorkspace } from '@/context/WorkspaceContext'
import { useToast } from '@/context/ToastContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { useAuth } from '@/context/AuthContext'
import { getProjectTaskMetrics } from '@/lib/workspaceSelectors'
import { assigneeOptionLabel, loadAssignableMembers, type AssignableOrganizationMember } from '@/lib/organizationMembers'
import type { Project } from './projectsApi'

const colors = ['from-violet-500 to-indigo-500', 'from-sky-400 to-blue-600', 'from-amber-400 to-orange-500', 'from-teal-400 to-emerald-600']
const progressColors = ['bg-violet-500', 'bg-sky-500', 'bg-amber-500', 'bg-teal-500']
type Filter = 'All projects' | 'In progress' | 'Completed'

export function ProjectsPage() {
  const { projects, tasks, teams, status, error, refresh, createProject, updateProject, addProjectMember } = useWorkspace()
  const { selectedOrganizationId } = useOrganizationScope()
  const { user, requestAuthenticatedJson } = useAuth()
  const toast = useToast()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('All projects')
  const [createOpen, setCreateOpen] = useState(false)
  const [selected, setSelected] = useState<Project | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [teamId, setTeamId] = useState('')
  const [editName, setEditName] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [membershipId, setMembershipId] = useState('')
  const [directory, setDirectory] = useState<{ organizationId: string | null; rows: AssignableOrganizationMember[]; status: 'loading' | 'ready' | 'error'; error: string }>({ organizationId: null, rows: [], status: 'loading', error: '' })
  const [directoryAttempt, setDirectoryAttempt] = useState(0)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  useEffect(() => {
    setSelected(null)
    setCreateOpen(false)
    setMembershipId('')
    setFormError('')
  }, [selectedOrganizationId])
  const directoryMatchesOrganization = directory.organizationId === selectedOrganizationId
  const activeMembers = directoryMatchesOrganization ? directory.rows : []
  const directoryStatus = !selectedOrganizationId ? 'ready' : directoryMatchesOrganization ? directory.status : 'loading'
  useEffect(() => {
    let cancelled = false
    const organizationId = selectedOrganizationId
    setMembershipId('')
    setDirectory({ organizationId, rows: [], status: organizationId ? 'loading' : 'ready', error: '' })
    if (!organizationId) return () => { cancelled = true }
    void loadAssignableMembers(organizationId, (path) => requestAuthenticatedJson<AssignableOrganizationMember[]>('GET', path))
      .then((rows) => { if (!cancelled) setDirectory({ organizationId, rows, status: 'ready', error: '' }) })
      .catch((cause: unknown) => { if (!cancelled) setDirectory({ organizationId, rows: [], status: 'error', error: cause instanceof Error ? cause.message : 'Unable to load organization members.' }) })
    return () => { cancelled = true }
  }, [selectedOrganizationId, user?.id, requestAuthenticatedJson, directoryAttempt])
  const metrics = (id: string) => getProjectTaskMetrics(id, tasks)
  const projectIsComplete = (project: Project) => metrics(project.id).total > 0 && metrics(project.id).completed === metrics(project.id).total
  const filtered = useMemo(() => projects.filter((project) => `${project.name} ${project.description ?? ''}`.toLowerCase().includes(query.toLowerCase()) && (filter === 'All projects' || (filter === 'Completed' ? projectIsComplete(project) : !projectIsComplete(project)))), [projects, tasks, query, filter])
  const selectedMetrics = selected?.organization_id === selectedOrganizationId ? metrics(selected.id) : null

  async function submitCreate(event: FormEvent) {
    event.preventDefault(); setSaving(true); setFormError('')
    try { await createProject({ name: name.trim(), description: description.trim() || null, team_id: teamId || null }); setCreateOpen(false); setName(''); setDescription(''); setTeamId(''); toast('Project created') }
    catch (cause) { setFormError(cause instanceof Error ? cause.message : 'Unable to create project.') }
    finally { setSaving(false) }
  }
  async function archive(project: Project) {
    if (!window.confirm(`Archive “${project.name}”?`)) return
    try { await updateProject(project.id, { status: 'archived' }); setSelected(null); toast('Project archived') }
    catch (cause) { setFormError(cause instanceof Error ? cause.message : 'Unable to archive project.') }
  }
  async function saveProject(event: FormEvent) {
    event.preventDefault(); if (!selected) return
    setSaving(true); setFormError('')
    try { await updateProject(selected.id, { name: editName.trim(), description: editDescription.trim() || null }); setSelected(null); toast('Project updated') }
    catch (cause) { setFormError(cause instanceof Error ? cause.message : 'Unable to update project.') }
    finally { setSaving(false) }
  }
  async function grantProjectAccess(event: FormEvent) {
    event.preventDefault(); if (!selected) return
    if (!selectedOrganizationId || selected.organization_id !== selectedOrganizationId || directoryStatus !== 'ready' || !activeMembers.some((member) => member.membership_id === membershipId)) {
      setFormError(directoryStatus === 'error' ? 'The employee directory could not be loaded. Retry before granting access.' : 'Select an active employee in the current organization.')
      return
    }
    setSaving(true); setFormError('')
    try { await addProjectMember(selected.id, membershipId.trim()); setMembershipId(''); toast('Project read access granted') }
    catch (cause) { setFormError(cause instanceof Error ? cause.message : 'Unable to grant project access.') }
    finally { setSaving(false) }
  }

  return <div className="animate-fade-in">
    <PageHeading title="Projects" description="Plan, track and deliver your team’s most important work." action={<Button onClick={() => { setFormError(''); setCreateOpen(true) }}><Plus size={16} /> New project</Button>} />
    {status === 'error' && <div role="alert" className="mb-4 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">{error}<Button size="sm" variant="outline" onClick={() => void refresh()}>Retry</Button></div>}
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div className="relative w-full sm:max-w-xs"><Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a project..." className="pl-9" /></div><div className="flex items-center gap-1 overflow-x-auto rounded-lg border border-slate-200 bg-white p-1">{(['All projects', 'In progress', 'Completed'] as Filter[]).map((item) => <button key={item} onClick={() => setFilter(item)} className={`whitespace-nowrap rounded-md px-3 py-1.5 text-[11px] font-semibold transition ${filter === item ? 'bg-indigo-50 text-indigo-700' : 'text-slate-500 hover:bg-slate-50'}`}>{item}</button>)}</div></div>
    <div className="mb-4 flex items-center justify-between"><p className="text-xs text-slate-400">Showing <strong className="font-semibold text-slate-600">{filtered.length}</strong> of {projects.length} accessible projects</p><button onClick={() => { setQuery(''); setFilter('All projects') }} className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 hover:text-indigo-600"><SlidersHorizontal size={13} /> Reset filters</button></div>
    {status === 'loading' ? <Card className="py-14 text-center text-sm text-slate-500">Loading projects…</Card> : <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{filtered.map((project, index) => { const stat = metrics(project.id); const team = teams.find((item) => item.id === project.team_id); const complete = projectIsComplete(project); const openDetails = () => { setSelected(project); setEditName(project.name); setEditDescription(project.description ?? ''); setFormError('') }; return <Card key={project.id} className="overflow-hidden transition hover:-translate-y-0.5 hover:shadow-soft"><div className={`h-1 bg-gradient-to-r ${colors[index % colors.length]}`} /><div className="p-5"><div className="flex items-start justify-between"><Badge variant={complete ? 'success' : 'blue'}><span className="mr-1.5 h-1.5 w-1.5 rounded-full bg-current" />{complete ? 'Completed' : 'In progress'}</Badge><button onClick={openDetails} aria-label={`Open ${project.name} details`} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><ArrowUpRight size={16} /></button></div><p className="mt-4 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400">{team?.name ?? 'Project'}</p><h2 className="mt-1 text-[16px] font-semibold tracking-tight text-slate-900">{project.name}</h2><p className="mt-1 min-h-9 text-xs leading-5 text-slate-500">{project.description || 'No description provided.'}</p><div className="mt-4 flex items-center justify-between"><span className="text-[11px] font-semibold text-slate-600">Progress</span><span className="text-[11px] font-semibold text-slate-700">{stat.progress}%</span></div><Progress value={stat.progress} color={progressColors[index % progressColors.length]} className="mt-2 h-2" /><div className="mt-2 flex justify-between text-[10px] text-slate-400"><span>{stat.completed} of {stat.total} accessible tasks complete</span><span className="flex items-center gap-1"><CalendarDays size={11} />No due date</span></div><div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4"><span className="flex items-center gap-1.5 text-[10px] text-slate-400"><Users size={13} />{team?.name ?? 'No team assigned'}</span><button onClick={openDetails} className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-semibold text-indigo-600 hover:bg-indigo-50"><Check size={13} /> View details</button></div></div></Card>})}</div>}
    {!filtered.length && status === 'ready' && <Card className="mt-4 py-14 text-center"><Filter className="mx-auto text-slate-300" size={28} /><p className="mt-3 text-sm font-semibold text-slate-700">{projects.length ? 'No projects found' : 'No projects yet'}</p><p className="mt-1 text-xs text-slate-400">{projects.length ? 'Adjust your filters or search.' : 'Create a project to start organizing work.'}</p></Card>}

    <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create a project" description="Bring your team together around a shared goal."><form onSubmit={submitCreate} className="space-y-4"><label className="block text-xs font-semibold text-slate-700">Project name<Input required maxLength={200} className="mt-1.5" value={name} onChange={(event) => setName(event.target.value)} /></label><label className="block text-xs font-semibold text-slate-700">Description<Input maxLength={10000} className="mt-1.5" value={description} onChange={(event) => setDescription(event.target.value)} /></label><label className="block text-xs font-semibold text-slate-700">Team (optional)<select value={teamId} onChange={(event) => setTeamId(event.target.value)} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700"><option value="">No team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label>{formError && <p role="alert" className="text-xs text-rose-600">{formError}</p>}<div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>Cancel</Button><Button disabled={saving}>{saving ? 'Creating…' : 'Create project'}</Button></div></form></Modal>
    <Modal open={selected?.organization_id === selectedOrganizationId} onClose={() => setSelected(null)} title={selected?.name ?? 'Project'} description={selected?.description ?? 'Project details'}><div className="space-y-4"><form onSubmit={saveProject} className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1.4fr_auto]"><Input required maxLength={200} aria-label="Project name" value={editName} onChange={(event) => setEditName(event.target.value)} /><Input maxLength={10000} aria-label="Project description" value={editDescription} onChange={(event) => setEditDescription(event.target.value)} placeholder="Description" /><Button size="sm" disabled={saving}>Save</Button></form><div className="grid grid-cols-3 gap-2"><div className="rounded-xl bg-slate-50 p-3"><p className="text-[10px] text-slate-400">Progress</p><p className="mt-1 text-lg font-semibold text-slate-800">{selectedMetrics?.progress ?? 0}%</p></div><div className="rounded-xl bg-slate-50 p-3"><p className="text-[10px] text-slate-400">Tasks complete</p><p className="mt-1 text-lg font-semibold text-slate-800">{selectedMetrics?.completed ?? 0}/{selectedMetrics?.total ?? 0}</p></div><div className="rounded-xl bg-slate-50 p-3"><p className="text-[10px] text-slate-400">Status</p><p className="mt-1 text-sm font-semibold text-slate-800">{selected && projectIsComplete(selected) ? 'Completed' : 'In progress'}</p></div></div><p className="text-xs text-slate-500">Progress uses tasks returned to your account by the permission-filtered task API.</p><form onSubmit={grantProjectAccess} className="space-y-2 border-t border-slate-100 pt-3"><label className="block text-xs font-semibold text-slate-700">Grant read access to employee<select aria-label="Grant read access to employee" required value={membershipId} onChange={(event) => setMembershipId(event.target.value)} disabled={directoryStatus !== 'ready' || !activeMembers.length} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm disabled:bg-slate-50"><option value="">{directoryStatus === 'loading' ? 'Loading employees…' : activeMembers.length ? 'Choose an employee' : 'No active employees available'}</option>{activeMembers.map((member) => <option key={member.membership_id} value={member.membership_id}>{assigneeOptionLabel(member)}</option>)}</select></label>{directoryStatus === 'loading' && <p role="status" className="text-[11px] text-slate-500">Loading active organization members…</p>}{directoryStatus === 'ready' && activeMembers.length === 0 && <p className="text-[11px] text-slate-500">There are no active organization members to grant.</p>}{directoryStatus === 'error' && <p role="alert" className="text-[11px] text-rose-600">Could not load employees: {directory.error} <button type="button" className="font-semibold underline" onClick={() => setDirectoryAttempt((value) => value + 1)}>Retry</button></p>}<Button size="sm" disabled={saving || directoryStatus !== 'ready' || !membershipId}>{saving ? 'Saving…' : 'Grant access'}</Button></form>{formError && <p role="alert" className="text-xs text-rose-600">{formError}</p>}<Button variant="destructive" size="sm" onClick={() => selected && void archive(selected)}>Archive project</Button></div></Modal>
  </div>
}
