import { ArrowRight, Clock3 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import type { DashboardTask } from './dashboardApi'

const stages = [
  { key: 'todo', status: 'To do', color: 'bg-slate-300', text: 'text-slate-600' },
  { key: 'in_progress', status: 'In progress', color: 'bg-indigo-500', text: 'text-indigo-600' },
  { key: 'blocked', status: 'Blocked', color: 'bg-amber-400', text: 'text-amber-600' },
  { key: 'completed', status: 'Completed', color: 'bg-emerald-500', text: 'text-emerald-600' },
  { key: 'cancelled', status: 'Cancelled', color: 'bg-slate-200', text: 'text-slate-500' },
] as const

export function TaskSummary({ tasks, dueThisWeek }: { tasks: DashboardTask[]; dueThisWeek: number }) {
  const counts = Object.fromEntries(stages.map((stage) => [stage.key, tasks.filter((task) => task.status === stage.key).length])) as Record<(typeof stages)[number]['key'], number>
  const total = tasks.length
  return <Card>
    <CardHeader className="flex-row items-center justify-between pb-3"><div><CardTitle>Task summary</CardTitle><p className="mt-1 text-xs text-slate-400">Tasks you can access</p></div><Link to="/tasks" className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><ArrowRight size={15} /></Link></CardHeader>
    <CardContent className="pt-1">
      <div className="flex items-baseline gap-2"><span className="text-[32px] font-semibold tracking-[-0.06em] text-slate-900">{total}</span><span className="text-xs text-slate-400">tracked tasks</span></div>
      <div className="mt-3 flex h-2 overflow-hidden rounded-full bg-slate-100">{stages.map((stage) => <div key={stage.key} className={cn(stage.color, 'transition-all')} style={{ width: `${total ? (counts[stage.key] / total) * 100 : 0}%` }} />)}</div>
      <div className="mt-4 space-y-3">{stages.map((stage) => <div key={stage.key} className="flex items-center justify-between"><div className="flex items-center gap-2"><span className={cn('h-2 w-2 rounded-full', stage.color)} /><span className="text-xs text-slate-500">{stage.status}</span></div><span className={cn('text-xs font-semibold', stage.text)}>{counts[stage.key]}</span></div>)}</div>
      <div className="mt-5 flex items-center justify-between rounded-xl bg-indigo-50/80 p-3"><div className="flex items-center gap-2"><span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white text-indigo-600 shadow-sm"><Clock3 size={14} /></span><div><p className="text-[10px] font-semibold text-slate-700">Due this week</p><p className="text-[9px] text-slate-500">Open tasks in your local week</p></div></div><span className="text-sm font-bold text-indigo-600">{dueThisWeek}</span></div>
    </CardContent>
  </Card>
}
