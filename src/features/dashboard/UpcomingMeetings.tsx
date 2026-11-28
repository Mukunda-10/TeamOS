import { ArrowRight, CalendarDays, Clock3, MapPin, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { parseApiUtc, type DashboardMeeting } from './dashboardApi'

function localMeetingTime(value: string) {
  return parseApiUtc(value).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
}

function meetingDuration(meeting: DashboardMeeting) {
  const minutes = Math.max(0, Math.round((parseApiUtc(meeting.ends_at).getTime() - parseApiUtc(meeting.starts_at).getTime()) / 60000))
  return minutes >= 60 ? `${Math.floor(minutes / 60)} hr${minutes >= 120 ? 's' : ''}${minutes % 60 ? ` ${minutes % 60} min` : ''}` : `${minutes} min`
}

export function UpcomingMeetings({ meetings }: { meetings: DashboardMeeting[] }) {
  const upcoming = meetings.filter((meeting) => parseApiUtc(meeting.starts_at).getTime() >= Date.now()).slice(0, 3)
  return <Card>
    <CardHeader className="flex-row items-center justify-between pb-2"><div><CardTitle>Upcoming meetings</CardTitle><p className="mt-1 text-xs text-slate-400">Meetings you’re invited to attend</p></div><Link to="/meetings" className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><ArrowRight size={15} /></Link></CardHeader>
    <CardContent className="pt-2"><div className="space-y-2.5">{upcoming.map((meeting, index) => <div key={meeting.id} className="flex gap-3 rounded-xl border border-slate-100 p-3 transition hover:border-slate-200 hover:bg-slate-50/70">
      <div className="flex w-[50px] shrink-0 flex-col items-center justify-center rounded-lg bg-slate-50 py-2"><span className="text-[10px] font-semibold text-slate-700">{localMeetingTime(meeting.starts_at)}</span><span className="text-[8px] font-medium text-slate-400">{parseApiUtc(meeting.starts_at).toLocaleDateString([], { month: 'short', day: 'numeric' })}</span></div>
      <div className="min-w-0 flex-1"><p className="truncate text-xs font-semibold text-slate-800">{meeting.title}</p><p className="mt-1 flex items-center gap-1 text-[9px] text-slate-400"><Clock3 size={10} />{meetingDuration(meeting)}<span className="px-0.5">·</span><MapPin size={10} />Scheduled meeting</p></div>
      <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${['bg-violet-400', 'bg-amber-400', 'bg-sky-400'][index]}`} />
    </div>)}</div>{upcoming.length === 0 && <p className="py-8 text-center text-xs text-slate-400">No upcoming meetings.</p>}<Link to="/meetings" className="mt-3 flex h-9 w-full items-center gap-2 rounded-lg border border-dashed border-slate-200 px-3 text-xs font-medium text-slate-500 transition hover:border-indigo-200 hover:bg-indigo-50/40 hover:text-indigo-600"><CalendarDays size={14} /> View calendar <Plus size={13} className="ml-auto" /></Link></CardContent>
  </Card>
}
