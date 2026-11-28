import { ArrowRight, FileText, MessageSquare, MoreHorizontal, Plus, CheckCircle2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Avatar } from '@/components/ui/avatar'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { parseApiUtc, type DashboardActivity } from './dashboardApi'

const activityIcon = { task: CheckCircle2, project: Plus, comment: MessageSquare, document: FileText }
const activityTone = { task: 'text-emerald-500 bg-emerald-50', project: 'text-indigo-500 bg-indigo-50', comment: 'text-amber-600 bg-amber-50', document: 'text-sky-500 bg-sky-50' }

function activityLabel(action: string) {
  const parts = action.split('.')
  const verb = (parts[parts.length - 1] ?? 'updated').replace(/[_-]/g, ' ')
  return verb === 'created' ? 'created' : verb === 'updated' ? 'updated' : verb
}

function relativeTime(value: string) {
  const seconds = Math.round((parseApiUtc(value).getTime() - Date.now()) / 1000)
  const absolute = Math.abs(seconds)
  const unit: Intl.RelativeTimeFormatUnit = absolute < 60 ? 'second' : absolute < 3600 ? 'minute' : absolute < 86400 ? 'hour' : 'day'
  const amount = unit === 'second' ? seconds : unit === 'minute' ? Math.round(seconds / 60) : unit === 'hour' ? Math.round(seconds / 3600) : Math.round(seconds / 86400)
  return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }).format(amount, unit)
}

export function ActivityFeed({ activity }: { activity: DashboardActivity[] }) {
  return <Card className="h-full">
    <CardHeader className="flex-row items-center justify-between pb-2"><div><CardTitle>Recent activity</CardTitle><p className="mt-1 text-xs text-slate-400">What’s happening across your team</p></div><span aria-hidden="true" className="rounded-lg p-1.5 text-slate-300"><MoreHorizontal size={17} /></span></CardHeader>
    <CardContent className="pt-3"><div className="relative space-y-0 before:absolute before:bottom-5 before:left-[15px] before:top-5 before:w-px before:bg-slate-100">{activity.slice(0, 4).map((item) => { const kind = item.target_type === 'project' ? 'project' : item.target_type === 'document' || item.target_type === 'meeting_note' ? 'document' : item.target_type === 'conversation' ? 'comment' : 'task'; const Icon = activityIcon[kind]; const displayType = item.target_type.replace(/_/g, ' '); const target = item.target_id ? `${displayType} · ${item.target_id.slice(0, 8)}` : displayType; return <div key={item.id} className="relative flex gap-3 pb-5 last:pb-1"><Avatar initials="TM" color="violet" size="sm" className="z-10" /><div className="min-w-0 flex-1 pt-0.5"><p className="text-[11px] leading-[1.6] text-slate-600"><span className="font-semibold text-slate-800">A teammate</span> {activityLabel(item.action)} <span className="font-semibold text-slate-700">{target}</span></p><p className="mt-1 text-[9px] text-slate-400">{relativeTime(item.created_at)}</p></div><span className={`mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg ${activityTone[kind]}`}><Icon size={12} /></span></div> })}{activity.length === 0 && <p className="py-8 text-center text-xs text-slate-400">No recent activity.</p>}</div><Link to="/tasks" className="mt-3 flex items-center justify-center gap-1 border-t border-slate-100 pt-3 text-[11px] font-semibold text-slate-500 hover:text-indigo-600">View tasks <ArrowRight size={13} /></Link></CardContent>
  </Card>
}
