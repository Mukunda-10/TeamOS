import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, CalendarDays, CheckCheck, Sparkles, Target, TrendingUp } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { StatCard } from '@/components/shared/StatCard'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { ProjectOverview } from './ProjectOverview'
import { TaskSummary } from './TaskSummary'
import { ActivityFeed } from './ActivityFeed'
import { UpcomingMeetings } from './UpcomingMeetings'
import { dueThisLocalWeek, loadDashboardData, type DashboardData } from './dashboardApi'

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
}

function LoadingDashboard() {
  return <div className="flex min-h-64 items-center justify-center" role="status" aria-live="polite">
    <div className="text-center"><div className="mx-auto h-8 w-8 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" /><p className="mt-3 text-sm text-slate-500">Loading your workspace dashboard…</p></div>
  </div>
}

export function DashboardPage() {
  const navigate = useNavigate()
  const { user, getAuthenticatedJson } = useAuth()
  const { organizations, selectedOrganization, selectedOrganizationId, status: organizationStatus, error: organizationError, retry: retryOrganizations } = useOrganizationScope()
  const [data, setData] = useState<DashboardData | null>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const getRef = useRef(getAuthenticatedJson)
  useEffect(() => { getRef.current = getAuthenticatedJson }, [getAuthenticatedJson])

  useEffect(() => {
    let cancelled = false
    setData(null)
    setError(null)
    if (organizationStatus === 'loading') {
      setStatus('loading')
      return () => { cancelled = true }
    }
    if (organizationStatus === 'error') {
      setStatus('error')
      setError(organizationError || 'Unable to load organizations.')
      return () => { cancelled = true }
    }
    if (!selectedOrganization) {
      setStatus('ready')
      return () => { cancelled = true }
    }

    setStatus('loading')
    void loadDashboardData((path) => getRef.current(path), selectedOrganization).then((result) => {
      if (!cancelled) {
        setData(result)
        setStatus('ready')
      }
    }).catch((cause: unknown) => {
      if (cancelled) return
      setError(cause instanceof Error ? cause.message : 'Unable to load dashboard data.')
      setStatus('error')
    })
    return () => { cancelled = true }
  }, [user?.id, selectedOrganizationId, organizationStatus, organizationError, attempt])

  if (status === 'loading') return <LoadingDashboard />
  if (status === 'error') return <div className="animate-fade-in rounded-2xl border border-rose-200 bg-white p-8 text-center" role="alert">
    <h1 className="font-display text-lg font-bold text-slate-900">Dashboard data is unavailable</h1>
    <p className="mx-auto mt-2 max-w-lg text-sm text-slate-500">{error}</p>
    <Button className="mt-5" onClick={() => organizationStatus === 'error' ? retryOrganizations() : setAttempt((value) => value + 1)}>Try again</Button>
  </div>

  const projects = data?.projects ?? []
  const tasks = data?.tasks ?? []
  const activeProjects = projects.filter((project) => project.status === 'active').length
  const completed = tasks.filter((task) => task.status === 'completed').length
  const inProgress = tasks.filter((task) => task.status === 'in_progress').length
  const openTasks = tasks.filter((task) => task.status !== 'completed' && task.status !== 'cancelled').length
  const completionRate = tasks.length ? Math.round((completed / tasks.length) * 100) : 0
  const firstName = user?.full_name.trim().split(/\s+/)[0] || 'there'
  const date = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).format(new Date())
  const noOrganizations = organizationStatus === 'ready' && organizations.length === 0

  return <div className="animate-fade-in">
    <PageHeading eyebrow={date} title={`${greeting()}, ${firstName}`} description="Here’s what’s happening across your workspace today." action={<><Button variant="outline" onClick={() => navigate('/meetings')} className="hidden sm:inline-flex"><CalendarDays size={15} /> My schedule</Button><Button onClick={() => navigate('/tasks')}>View tasks <ArrowRight size={15} /></Button></>} />
    <div className="relative mb-6 overflow-hidden rounded-2xl bg-gradient-to-r from-[#312e81] via-[#4338a5] to-[#6158d8] px-5 py-5 text-white shadow-soft sm:px-7 sm:py-6">
      <div className="absolute -right-4 -top-20 h-64 w-64 rounded-full border border-white/10" /><div className="absolute -right-10 -top-10 h-48 w-48 rounded-full border border-white/10" /><div className="absolute right-48 top-5 h-24 w-24 rounded-full bg-indigo-300/10 blur-2xl" />
      <div className="relative flex flex-col justify-between gap-5 sm:flex-row sm:items-center"><div className="max-w-xl"><div className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/10 px-2.5 py-1 text-[9px] font-semibold uppercase tracking-[0.12em] text-indigo-100"><Sparkles size={11} /> Workspace progress</div><h2 className="text-[18px] font-semibold tracking-[-0.03em] sm:text-xl">Your work is moving forward.</h2><p className="mt-1.5 text-xs leading-5 text-indigo-100/80">You have completed <strong className="font-semibold text-white">{completed} of {tasks.length} tasks you can access</strong>.</p><p className="mt-1 text-[10px] text-indigo-100/70">Weekly completion history is unavailable until the API records task completion time.</p></div><div className="flex shrink-0 items-center gap-4 sm:pr-4"><div><p className="text-[10px] text-indigo-100/70">Accessible task completion</p><div className="mt-1 flex items-center gap-2"><div className="h-1.5 w-28 overflow-hidden rounded-full bg-white/20"><div className="h-full rounded-full bg-white transition-all" style={{ width: `${completionRate}%` }} /></div><span className="text-xs font-semibold">{completionRate}%</span></div></div></div></div>
    </div>
    {noOrganizations && <div className="mb-5 rounded-xl border border-indigo-100 bg-white p-4 text-sm text-slate-600">You are not a member of an organization yet. Create or join a workspace to see projects and tasks.</div>}
    <section aria-label="Workspace statistics" className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Active projects" value={String(activeProjects).padStart(2, '0')} change="Accessible" detail="in this workspace" icon={Target} tone="indigo" />
      <StatCard label="Tasks completed" value={String(completed)} change={`${completionRate}%`} detail="of accessible tasks" icon={CheckCheck} tone="emerald" />
      <StatCard label="Tasks in progress" value={String(inProgress)} change={`${openTasks} open`} detail="in your task scope" icon={TrendingUp} tone="amber" />
      <StatCard label="Tasks due this week" value={String(dueThisLocalWeek(tasks))} change="This week" detail="your local timezone" icon={CalendarDays} tone="rose" />
    </section>
    <section className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.65fr)_minmax(280px,0.8fr)]"><ProjectOverview projects={projects} tasks={tasks} /><TaskSummary tasks={tasks} dueThisWeek={dueThisLocalWeek(tasks)} /></section>
    <section className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-2"><ActivityFeed activity={data?.activity ?? []} /><UpcomingMeetings meetings={data?.meetings ?? []} /></section>
    <div className="mt-4 flex items-center justify-between rounded-xl border border-indigo-100 bg-white px-4 py-3 shadow-panel sm:px-5"><div className="flex items-center gap-3"><span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-violet-100 to-indigo-100 text-indigo-600"><Sparkles size={17} /></span><div><p className="text-xs font-semibold text-slate-800">Need a hand with your work?</p><p className="text-[10px] text-slate-400">Ask TeamOS Copilot to find answers and summarize your workspace.</p></div></div><button onClick={() => navigate('/ai-copilot')} className="flex shrink-0 items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700">Ask Copilot <ArrowRight size={14} /></button></div>
  </div>
}
