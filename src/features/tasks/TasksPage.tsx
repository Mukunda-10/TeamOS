import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { CalendarDays, Check, Circle, ListFilter, Pencil, Plus, Search, Trash2 } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Modal } from '@/components/ui/modal'
import { useWorkspace } from '@/context/WorkspaceContext'
import { useToast } from '@/context/ToastContext'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { API_TASK_STATUSES, getTaskStatusCounts } from '@/lib/workspaceSelectors'
import { assigneeOptionLabel, loadAssignableMembers, type AssignableOrganizationMember } from '@/lib/organizationMembers'
import type { Task, TaskCreateInput, TaskPriority, TaskStatus, TaskUpdateInput } from './tasksApi'

const statusLabels: Record<TaskStatus, string> = { todo: 'To do', in_progress: 'In progress', blocked: 'Blocked', completed: 'Completed', cancelled: 'Cancelled' }
const priorityLabels: Record<TaskPriority, string> = { low: 'Low', normal: 'Normal', high: 'High', urgent: 'Urgent' }
const statusVariants: Record<TaskStatus, 'neutral' | 'blue' | 'warning' | 'success' | 'danger'> = { todo: 'neutral', in_progress: 'blue', blocked: 'warning', completed: 'success', cancelled: 'danger' }
const priorityVariants: Record<TaskPriority, 'neutral' | 'warning' | 'danger'> = { low: 'neutral', normal: 'neutral', high: 'warning', urgent: 'danger' }
const statuses: TaskStatus[] = API_TASK_STATUSES
const priorities: TaskPriority[] = ['low', 'normal', 'high', 'urgent']
function formatDue(value: string | null) {
  if (!value) return 'No due date'
  const date = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? 'No due date' : new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric' }).format(date)
}

export function TasksPage() {
  const { tasks, projects, status, error, refresh, createTask, updateTask, deleteTask } = useWorkspace()
  const { user, requestAuthenticatedJson } = useAuth()
  const { selectedOrganizationId } = useOrganizationScope()
  const toast = useToast()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All tasks')
  const [editorOpen, setEditorOpen] = useState(false)
  const [editing, setEditing] = useState<Task | null>(null)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [projectId, setProjectId] = useState('')
  const [assigneeId, setAssigneeId] = useState('')
  const [dueAt, setDueAt] = useState('')
  const [priority, setPriority] = useState<TaskPriority>('normal')
  const [taskStatus, setTaskStatus] = useState<TaskStatus>('todo')
  const [inheritProjectAccess, setInheritProjectAccess] = useState(true)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({})
  const [directory, setDirectory] = useState<{ organizationId: string | null; rows: AssignableOrganizationMember[]; status: 'loading' | 'ready' | 'error'; error: string }>({ organizationId: null, rows: [], status: 'loading', error: '' })
  const [directoryAttempt, setDirectoryAttempt] = useState(0)
  const [editorOrganizationId, setEditorOrganizationId] = useState<string | null>(null)
  const directoryMatchesOrganization = directory.organizationId === selectedOrganizationId
  const assignableMembers = directoryMatchesOrganization ? directory.rows : []
  const directoryStatus = !selectedOrganizationId ? 'ready' : directoryMatchesOrganization ? directory.status : 'loading'
  const counts = getTaskStatusCounts(tasks)
  const filtered = useMemo(() => tasks.filter((task) => {
    const projectName = projects.find((project) => project.id === task.project_id)?.name ?? ''
    const assignment = task.assignee_membership_id ?? ''
    return `${task.title} ${projectName} ${assignment}`.toLowerCase().includes(query.toLowerCase()) && (filter === 'All tasks' || statusLabels[task.status] === filter)
  }), [tasks, projects, query, filter])

  useEffect(() => {
    let cancelled = false
    const organizationId = selectedOrganizationId
    setDirectory({ organizationId, rows: [], status: organizationId ? 'loading' : 'ready', error: '' })
    if (!organizationId) return () => { cancelled = true }
    void loadAssignableMembers(organizationId, (path) => requestAuthenticatedJson<AssignableOrganizationMember[]>('GET', path))
      .then((rows) => { if (!cancelled) setDirectory({ organizationId, rows, status: 'ready', error: '' }) })
      .catch((cause: unknown) => { if (!cancelled) setDirectory({ organizationId, rows: [], status: 'error', error: cause instanceof Error ? cause.message : 'Unable to load organization members.' }) })
    return () => { cancelled = true }
  }, [selectedOrganizationId, user?.id, requestAuthenticatedJson, directoryAttempt])

  useEffect(() => {
    setEditorOpen(false)
    setEditing(null)
    setAssigneeId('')
  }, [selectedOrganizationId])

  function openEditor(task?: Task) {
    setEditorOrganizationId(selectedOrganizationId)
    setEditing(task ?? null); setTitle(task?.title ?? ''); setDescription(task?.description ?? '')
    setProjectId(task?.project_id ?? ''); setAssigneeId(task?.assignee_membership_id ?? '')
    setDueAt(task?.due_at ? new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(task.due_at) ? task.due_at : `${task.due_at}Z`).toISOString().slice(0, 16) : '')
    setPriority(task?.priority ?? 'normal'); setTaskStatus(task?.status ?? 'todo')
    setInheritProjectAccess(task?.inherit_project_access ?? true); setFormError(''); setEditorOpen(true)
  }
  async function submit(event: FormEvent) {
    event.preventDefault(); setSaving(true); setFormError('')
    if (!selectedOrganizationId || editorOrganizationId !== selectedOrganizationId) {
      setFormError('The selected organization changed. Reopen the task form and try again.')
      setSaving(false)
      return
    }
    const common = { title: title.trim(), description: description.trim() || null, due_at: dueAt ? new Date(dueAt).toISOString() : null, priority, status: taskStatus }
    try {
      if (editing) {
        const payload: TaskUpdateInput = { ...common }
        if (projectId !== (editing.project_id ?? '')) payload.project_id = projectId || null
        if (assigneeId.trim() !== (editing.assignee_membership_id ?? '')) payload.assignee_membership_id = assigneeId.trim() || null
        if (inheritProjectAccess !== editing.inherit_project_access) payload.inherit_project_access = inheritProjectAccess
        await updateTask(editing.id, payload)
      } else {
        const payload: TaskCreateInput = { ...common, project_id: projectId || null, assignee_membership_id: assigneeId.trim() || null, inherit_project_access: inheritProjectAccess }
        await createTask(payload)
      }
      setEditorOpen(false); toast(editing ? 'Task updated' : 'Task created')
    } catch (cause) { setFormError(cause instanceof Error ? cause.message : 'Unable to save task.') }
    finally { setSaving(false) }
  }
  async function toggle(task: Task) {
    if (!task.can_manage) return
    try {
      await updateTask(task.id, { status: task.status === 'completed' ? 'todo' : 'completed' })
      setRowErrors((current) => { const next = { ...current }; delete next[task.id]; return next })
      toast(task.status === 'completed' ? 'Task reopened' : 'Task completed')
    } catch (cause) {
      setRowErrors((current) => ({ ...current, [task.id]: cause instanceof Error ? cause.message : 'Unable to update task.' }))
    }
  }
  async function remove(task: Task) {
    if (!window.confirm(`Delete “${task.title}”?`)) return
    try { await deleteTask(task.id); toast('Task deleted') }
    catch (cause) { setRowErrors((current) => ({ ...current, [task.id]: cause instanceof Error ? cause.message : 'Unable to delete task.' })) }
  }

  const filters = ['All tasks', ...statuses.map((value) => statusLabels[value])]
  return <div className="animate-fade-in">
    <PageHeading title="Tasks" description="Stay focused on what needs to get done next." action={<Button onClick={() => openEditor()}><Plus size={16} /> New task</Button>} />
    {status === 'error' && <div role="alert" className="mb-4 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">{error}<Button size="sm" variant="outline" onClick={() => void refresh()}>Retry</Button></div>}
    <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-5">{statuses.map((value) => <Card key={value} className="p-4"><p className="text-[10px] font-medium text-slate-400">{statusLabels[value]}</p><p className="mt-1 text-2xl font-semibold tracking-tight text-slate-800">{counts[value]}</p></Card>)}</div>
    <Card className="overflow-hidden"><div className="flex flex-col justify-between gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center"><div className="relative w-full sm:max-w-xs"><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search tasks..." className="h-9 pl-9 text-xs" /></div><div className="flex gap-1 overflow-x-auto">{filters.map((value) => <button key={value} onClick={() => setFilter(value)} className={`whitespace-nowrap rounded-lg px-3 py-2 text-[10px] font-semibold transition ${filter === value ? 'bg-indigo-50 text-indigo-700' : 'text-slate-500 hover:bg-slate-50'}`}>{value}</button>)}</div></div>
      {status === 'loading' ? <div className="py-12 text-center text-sm text-slate-500">Loading tasks…</div> : <div className="overflow-x-auto"><table className="w-full min-w-[850px] text-left"><thead className="bg-slate-50/80 text-[9px] font-bold uppercase tracking-[0.13em] text-slate-400"><tr><th className="px-5 py-3">Task</th><th className="px-4 py-3">Project</th><th className="px-4 py-3">Assignee</th><th className="px-4 py-3">Due date</th><th className="px-4 py-3">Priority</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Actions</th></tr></thead><tbody>{filtered.map((task) => <tr key={task.id} className="border-t border-slate-100 transition hover:bg-slate-50/70">
        <td className="px-5 py-3.5"><div className="flex items-center gap-2.5"><button disabled={!task.can_manage} onClick={() => void toggle(task)} aria-label={task.status === 'completed' ? `Reopen ${task.title}` : `Complete ${task.title}`} aria-pressed={task.status === 'completed'} title={!task.can_manage ? 'You have read access only' : undefined} className={`flex h-[18px] w-[18px] items-center justify-center rounded-full border transition disabled:cursor-not-allowed disabled:opacity-50 ${task.status === 'completed' ? 'border-emerald-500 bg-emerald-500 text-white' : 'border-slate-300 text-transparent hover:border-indigo-400 hover:text-indigo-400'}`}>{task.status === 'completed' ? <Check size={11} /> : <Circle size={8} />}</button><span className={`text-xs font-medium ${task.status === 'completed' ? 'text-slate-400 line-through' : 'text-slate-700'}`}>{task.title}</span></div>{rowErrors[task.id] && <p role="alert" className="mt-1 text-[10px] text-rose-600">{rowErrors[task.id]}</p>}</td>
        <td className="px-4 py-3.5"><select disabled={!task.can_manage} aria-label={`Project for ${task.title}`} value={task.project_id ?? ''} onChange={(event) => void updateTask(task.id, { project_id: event.target.value || null }).then(() => { setRowErrors((current) => { const next = { ...current }; delete next[task.id]; return next }); toast('Task project updated') }).catch((cause) => setRowErrors((current) => ({ ...current, [task.id]: cause instanceof Error ? cause.message : 'Unable to update project.' })))} className="max-w-[170px] cursor-pointer truncate rounded-md border-0 bg-transparent py-1 pr-5 text-[11px] text-slate-600 outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:cursor-default disabled:opacity-100">{task.project_id && !projects.some((project) => project.id === task.project_id) && <option value={task.project_id} disabled>Project unavailable</option>}<option value="">No project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></td>
        <td className="px-4 py-3.5"><span className="text-[11px] text-slate-500">{task.assignee_membership_id ? assignableMembers.find((member) => member.membership_id === task.assignee_membership_id)?.user_name ?? 'Unavailable member' : 'Unassigned'}</span></td>
        <td className="px-4 py-3.5"><span className="flex items-center gap-1.5 text-[11px] text-slate-500"><CalendarDays size={12} />{formatDue(task.due_at)}</span></td>
        <td className="px-4 py-3.5"><Badge variant={priorityVariants[task.priority]}>{priorityLabels[task.priority]}</Badge></td><td className="px-4 py-3.5"><Badge variant={statusVariants[task.status]}>{statusLabels[task.status]}</Badge></td>
        <td className="px-4 py-3.5">{task.can_manage ? <div className="flex items-center"><Button variant="ghost" size="icon" className="h-8 w-8 text-slate-400" aria-label={`Edit ${task.title}`} onClick={() => openEditor(task)}><Pencil size={14} /></Button><Button variant="ghost" size="icon" className="h-8 w-8 text-slate-400 hover:bg-rose-50 hover:text-rose-600" aria-label={`Delete ${task.title}`} onClick={() => void remove(task)}><Trash2 size={14} /></Button></div> : <span className="text-[10px] text-slate-400">View only</span>}</td>
      </tr>)}</tbody></table></div>}
      {filtered.length === 0 && status === 'ready' && <div className="py-14 text-center"><ListFilter className="mx-auto text-slate-300" size={28} /><p className="mt-3 text-sm font-semibold text-slate-700">{tasks.length ? 'No tasks match this view' : 'No tasks yet'}</p><p className="mt-1 text-xs text-slate-400">{tasks.length ? 'Try another filter or search phrase.' : 'Create a task to get work moving.'}</p></div>}
      <div className="border-t border-slate-100 px-5 py-3 text-[10px] text-slate-400">Showing {filtered.length} of {tasks.length} tasks accessible to you</div>
    </Card>
    <Modal open={editorOpen} onClose={() => setEditorOpen(false)} title={editing ? 'Edit task' : 'Create a task'} description="Changes are saved to your organization workspace."><form onSubmit={submit} className="space-y-3"><label className="block text-xs font-semibold text-slate-700">Task title<Input required maxLength={300} className="mt-1.5" value={title} onChange={(event) => setTitle(event.target.value)} /></label><label className="block text-xs font-semibold text-slate-700">Description<Input maxLength={20000} className="mt-1.5" value={description} onChange={(event) => setDescription(event.target.value)} /></label><div className="grid grid-cols-2 gap-3"><label className="block text-xs font-semibold text-slate-700">Project<select value={projectId} onChange={(event) => setProjectId(event.target.value)} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm"><option value="">No project</option>{editing?.project_id && !projects.some((project) => project.id === editing.project_id) && <option value={editing.project_id} disabled>Project unavailable</option>}{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label><label className="block text-xs font-semibold text-slate-700">Status<select value={taskStatus} onChange={(event) => setTaskStatus(event.target.value as TaskStatus)} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm">{statuses.map((value) => <option key={value} value={value}>{statusLabels[value]}</option>)}</select></label><label className="block text-xs font-semibold text-slate-700">Priority<select value={priority} onChange={(event) => setPriority(event.target.value as TaskPriority)} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm">{priorities.map((value) => <option key={value} value={value}>{priorityLabels[value]}</option>)}</select></label><label className="block text-xs font-semibold text-slate-700">Due date<Input type="datetime-local" className="mt-1.5" value={dueAt} onChange={(event) => setDueAt(event.target.value)} /></label></div><label className="flex cursor-pointer items-start gap-2 text-xs text-slate-700"><input type="checkbox" checked={inheritProjectAccess} onChange={(event) => setInheritProjectAccess(event.target.checked)} className="mt-0.5 accent-indigo-600" /><span><span className="font-semibold">Share with project readers</span><span className="mt-0.5 block text-[10px] leading-4 text-slate-500">Members who can read the associated project can read this task. Task-specific grants or removals still take precedence.</span></span></label><label className="block text-xs font-semibold text-slate-700">Assign task to<select aria-label="Assign task to" value={assigneeId} onChange={(event) => setAssigneeId(event.target.value)} disabled={directoryStatus === 'loading' || !selectedOrganizationId} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm disabled:bg-slate-50"><option value="">Unassigned</option>{editing?.assignee_membership_id && !assignableMembers.some((member) => member.membership_id === editing.assignee_membership_id) && <option value={editing.assignee_membership_id}>Current assignee unavailable</option>}{assignableMembers.map((member) => <option key={member.membership_id} value={member.membership_id}>{assigneeOptionLabel(member)}</option>)}</select></label>{directoryStatus === 'loading' && <p className="text-[11px] text-slate-500" role="status">Loading active employees…</p>}{directoryStatus === 'ready' && assignableMembers.length === 0 && <p className="text-[11px] text-slate-500">No active employees are available in this organization.</p>}{directoryStatus === 'error' && <p className="text-[11px] text-rose-600" role="alert">Could not load employees: {directory.error} <button type="button" className="font-semibold underline" onClick={() => setDirectoryAttempt((value) => value + 1)}>Retry</button></p>}{formError && <p role="alert" className="text-xs text-rose-600">{formError}</p>}<div className="flex justify-end gap-2 border-t border-slate-100 pt-3"><Button type="button" variant="outline" onClick={() => setEditorOpen(false)}>Cancel</Button><Button disabled={saving || directoryStatus === 'loading'}>{saving ? 'Saving…' : editing ? 'Save changes' : 'Create task'}</Button></div></form></Modal>
  </div>
}
