import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import { getProjectTaskMetrics } from '@/lib/workspaceSelectors'
import { formatDate } from '@/lib/utils'
import type { DashboardProject, DashboardTask } from './dashboardApi'

const statusVariant = { Active: 'success', Archived: 'warning', Completed: 'neutral' } as const
const progressTone: Record<string, string> = { violet: 'bg-violet-500', blue: 'bg-sky-500', amber: 'bg-amber-500', teal: 'bg-teal-500' }
const projectAccent: Record<string, string> = { violet: 'bg-violet-400', blue: 'bg-sky-400', amber: 'bg-amber-400', teal: 'bg-teal-400' }

export function ProjectOverview({ projects, tasks }: { projects: DashboardProject[]; tasks: DashboardTask[] }) {
  return <Card className="h-full overflow-hidden">
    <CardHeader className="flex-row items-center justify-between pb-4"><div><CardTitle>Project overview</CardTitle><p className="mt-1 text-xs text-slate-400">Progress within tasks you can access</p></div><Link to="/projects" className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700">All projects <ArrowRight size={14} /></Link></CardHeader>
    <CardContent className="p-0 pt-0">
      <div className="grid grid-cols-[minmax(0,1.45fr)_minmax(100px,1fr)_85px_82px] gap-3 border-y border-slate-100 bg-slate-50/70 px-5 py-2.5 text-[9px] font-bold uppercase tracking-[0.12em] text-slate-400 max-sm:grid-cols-[minmax(0,1fr)_80px]">
        <span>Project</span><span className="max-sm:hidden">Progress</span><span className="max-sm:hidden">Due date</span><span>Status</span>
      </div>
      {projects.slice(0, 4).map((project, index) => { const metrics = getProjectTaskMetrics(project.id, tasks); const progress = metrics.progress; const projectStatus = project.status === 'archived' ? 'Archived' : 'Active'; const color = ['violet', 'blue', 'amber', 'teal'][index % 4]; return <div key={project.id} className="grid grid-cols-[minmax(0,1.45fr)_minmax(100px,1fr)_85px_82px] items-center gap-3 border-b border-slate-100 px-5 py-3.5 last:border-0 max-sm:grid-cols-[minmax(0,1fr)_80px]">
        <div className="flex min-w-0 items-center gap-3"><span className={`h-9 w-1 shrink-0 rounded-full ${projectAccent[color]}`} /><div className="min-w-0"><p className="truncate text-xs font-semibold text-slate-800">{project.name}</p><p className="mt-0.5 truncate text-[10px] text-slate-400">{project.description || 'Project workspace'}</p><div className="mt-1.5 flex sm:hidden"><div className="w-24"><Progress value={progress} color={progressTone[color]} className="h-1.5" /></div><span className="ml-2 text-[9px] font-semibold text-slate-500">{progress}%</span></div></div></div>
        <div className="max-sm:hidden"><div className="flex items-center justify-between text-[10px]"><span className="font-semibold text-slate-600">{progress}%</span><span className="text-slate-400">{metrics.completed}/{metrics.total}</span></div><Progress value={progress} color={progressTone[color]} className="mt-1.5 h-1.5" /></div>
        <div className="max-sm:hidden"><p className="text-[11px] font-medium text-slate-600">{project.due_at ? formatDate(project.due_at.slice(0, 10)) : 'Not set'}</p></div>
        <Badge variant={statusVariant[projectStatus]} className="justify-center px-2 py-1 text-[9px]">{projectStatus}</Badge>
      </div>})}
      {projects.length === 0 && <p className="px-5 py-10 text-center text-xs text-slate-400">No projects are available in this workspace yet.</p>}
      <Link to="/projects" className="flex items-center justify-center gap-1 border-t border-slate-100 py-3 text-[11px] font-semibold text-slate-500 transition hover:bg-slate-50 hover:text-indigo-600">See all projects <ArrowRight size={13} /></Link>
    </CardContent>
  </Card>
}
