import { useEffect, useState, type FormEvent } from 'react'
import { Modal } from '@/components/ui/modal'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { useToast } from '@/context/ToastContext'
import { useWorkspace } from '@/context/WorkspaceContext'

export type CreateKind = 'task' | 'project' | 'team' | 'meeting'
export type CreatePayload = { title: string; detail: string; date: string; priority: 'High' | 'Medium' | 'Low'; projectId?: string }
const labels: Record<CreateKind, { title: string; description: string; item: string; detail: string; date: string }> = {
  task: { title: 'Create a task', description: 'Add a task to your workspace.', item: 'Task name', detail: 'Project', date: 'Due date' },
  project: { title: 'Create a project', description: 'Bring your team together around a shared goal.', item: 'Project name', detail: 'Project description', date: 'Target date' },
  team: { title: 'Create a team', description: 'Create a space for people to work together.', item: 'Team name', detail: 'What is this team focused on?', date: 'Start date' },
  meeting: { title: 'Schedule a meeting', description: 'Add a meeting to the team calendar.', item: 'Meeting title', detail: 'Location or video link', date: 'Date and time' },
}

export function CreateDialog({ kind, open, onClose, onCreate }: { kind: CreateKind; open: boolean; onClose: () => void; onCreate: (payload: CreatePayload) => void }) {
  const [title, setTitle] = useState('')
  const [detail, setDetail] = useState('')
  const [date, setDate] = useState('')
  const [priority, setPriority] = useState<CreatePayload['priority']>('Medium')
  const [projectId, setProjectId] = useState('')
  const toast = useToast()
  const { projects } = useWorkspace()
  const copy = labels[kind]
  useEffect(() => {
    if (open && kind === 'task' && !projects.some((project) => project.id === projectId)) {
      setProjectId(projects[0]?.id ?? '')
    }
  }, [open, kind, projectId, projects])

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!title.trim() || (kind === 'task' && !projects.some((project) => project.id === projectId))) return
    onCreate({ title: title.trim(), detail: detail.trim(), date, priority, projectId: kind === 'task' ? projectId : undefined })
    toast(`${copy.item} added to your workspace`)
    setTitle(''); setDetail(''); setDate(''); setPriority('Medium'); onClose()
  }
  return <Modal open={open} onClose={onClose} title={copy.title} description={copy.description}>
    <form onSubmit={submit} className="space-y-4">
      <label className="block"><span className="mb-1.5 block text-xs font-semibold text-slate-700">{copy.item}<span className="text-rose-500"> *</span></span><Input autoFocus required value={title} onChange={(e) => setTitle(e.target.value)} placeholder={`e.g. ${kind === 'task' ? 'Review homepage copy' : kind === 'project' ? 'Customer portal refresh' : kind === 'team' ? 'Customer success' : 'Weekly project sync'}`} /></label>
      {kind === 'task' ? <label className="block"><span className="mb-1.5 block text-xs font-semibold text-slate-700">Project<span className="text-rose-500"> *</span></span><select required value={projectId} onChange={(e) => setProjectId(e.target.value)} disabled={!projects.length} className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/20 disabled:bg-slate-50"><option value="" disabled>{projects.length ? 'Choose a project' : 'Create a project first'}</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select>{!projects.length && <span className="mt-1 block text-[10px] text-amber-600">Create a project before adding a task.</span>}</label> : <label className="block"><span className="mb-1.5 block text-xs font-semibold text-slate-700">{copy.detail}</span><Input value={detail} onChange={(e) => setDetail(e.target.value)} placeholder={kind === 'project' ? 'A short summary...' : kind === 'team' ? 'Describe the team...' : 'Add a room or link'} /></label>}
      <div className="grid grid-cols-2 gap-3"><label className="block"><span className="mb-1.5 block text-xs font-semibold text-slate-700">{copy.date}</span><Input type={kind === 'meeting' ? 'datetime-local' : 'date'} value={date} onChange={(e) => setDate(e.target.value)} /></label>
        {kind === 'task' && <label className="block"><span className="mb-1.5 block text-xs font-semibold text-slate-700">Priority</span><select value={priority} onChange={(e) => setPriority(e.target.value as CreatePayload['priority'])} className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-500/20"><option>Low</option><option>Medium</option><option>High</option></select></label>}
      </div>
      <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={kind === 'task' && !projectId}>{kind === 'meeting' ? 'Schedule meeting' : `Create ${kind}`}</Button></div>
    </form>
  </Modal>
}
