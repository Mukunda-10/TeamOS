import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Bell, ChevronRight, Search, Menu, FileText, ListTodo, BriefcaseBusiness, Users } from 'lucide-react'
import { Avatar } from '@/components/ui/avatar'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/context/WorkspaceContext'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { initialDocuments } from '@/data/mockData'
import { initials } from '@/lib/utils'

const routeNames: Record<string, string> = { '/': 'Overview', '/teams': 'Teams', '/projects': 'Projects', '/tasks': 'Tasks', '/messages': 'Messages', '/meetings': 'Meetings', '/documents': 'Documents', '/ai-copilot': 'AI Copilot', '/organization-settings': 'Organization settings' }
type WorkspaceNotification = { id: string; notification_type: string; target_type: string; target_id: string | null; payload: Record<string, unknown>; read_at: string | null; created_at: string }
const notificationTitle = (row: WorkspaceNotification) => row.notification_type === 'message.new' ? 'New message' : row.notification_type === 'meeting.invitation' ? 'Meeting invitation' : row.notification_type.replace(/\./g, ' ')

export function Topbar({ onMenuClick }: { onMenuClick: () => void }) {
  const location = useLocation()
  const navigate = useNavigate()
  const { projects, tasks, teams } = useWorkspace()
  const { user, logout, requestAuthenticatedJson } = useAuth()
  const { selectedOrganizationId } = useOrganizationScope()
  const searchInput = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [logoutError, setLogoutError] = useState('')
  const [notifications, setNotifications] = useState<WorkspaceNotification[]>([])
  const [notificationError, setNotificationError] = useState('')
  const [notificationLoading, setNotificationLoading] = useState(false)
  const orgRef = useRef(selectedOrganizationId)
  orgRef.current = selectedOrganizationId
  const title = routeNames[location.pathname] ?? 'Workspace'
  const userInitials = user ? initials(user.full_name) : 'U'
  const results = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return []
    return [
      ...projects.filter((item) => item.name.toLowerCase().includes(q)).map((item) => ({ title: item.name, sub: 'Project', icon: BriefcaseBusiness, to: '/projects' })),
      ...tasks.filter((item) => item.title.toLowerCase().includes(q)).map((item) => ({ title: item.title, sub: `Task · ${projects.find((project) => project.id === item.project_id)?.name ?? 'Project'}`, icon: ListTodo, to: '/tasks' })),
      ...teams.filter((item) => item.name.toLowerCase().includes(q)).map((item) => ({ title: item.name, sub: 'Team', icon: Users, to: '/teams' })),
      ...initialDocuments.filter((item) => item.title.toLowerCase().includes(q)).map((item) => ({ title: item.title, sub: 'Document', icon: FileText, to: '/documents' })),
    ].slice(0, 6)
  }, [projects, tasks, teams, query])

  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        searchInput.current?.focus()
        setSearchOpen(true)
      }
    }
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  }, [])

  const loadNotifications = useCallback(async () => {
    const orgId = orgRef.current
    if (!orgId || !user) { setNotifications([]); return }
    setNotificationLoading(true)
    try {
      const rows = await requestAuthenticatedJson<WorkspaceNotification[]>('GET', `/api/v1/organizations/${orgId}/notifications?limit=20&offset=0`)
      if (orgRef.current === orgId) { setNotifications(rows); setNotificationError('') }
    } catch (cause) {
      if (orgRef.current === orgId) setNotificationError(cause instanceof Error ? cause.message : 'Notifications could not be loaded.')
    } finally { setNotificationLoading(false) }
  }, [requestAuthenticatedJson, user?.id])

  useEffect(() => {
    setNotifications([]); setNotificationError('')
    void loadNotifications()
    const timer = window.setInterval(() => void loadNotifications(), 30000)
    return () => window.clearInterval(timer)
  }, [loadNotifications, selectedOrganizationId, user?.id])

  async function openNotification(row: WorkspaceNotification) {
    if (!selectedOrganizationId) return
    if (!row.read_at) {
      try {
        const updated = await requestAuthenticatedJson<WorkspaceNotification>('PATCH', `/api/v1/organizations/${selectedOrganizationId}/notifications/${row.id}/read`)
        setNotifications((items) => items.map((item) => item.id === updated.id ? updated : item))
      } catch (cause) { setNotificationError(cause instanceof Error ? cause.message : 'Notification could not be marked as read.') }
    }
    setNotificationsOpen(false)
    if (row.target_type === 'meeting' && row.target_id) navigate('/meetings', { state: { meetingId: row.target_id } })
    else if (row.target_type === 'conversation' && row.target_id) navigate('/messages', { state: { conversationId: row.target_id } })
    else navigate('/organization-settings')
  }

  return <header className="sticky top-0 z-30 flex h-[72px] items-center justify-between border-b border-slate-200/70 bg-[#f7f8fc]/90 px-4 backdrop-blur-xl sm:px-7 lg:px-9">
    <div className="flex items-center gap-3">
      <button onClick={onMenuClick} className="rounded-lg p-2 text-slate-600 hover:bg-white lg:hidden" aria-label="Open navigation"><Menu size={20} /></button>
      <div className="hidden items-center gap-2 text-sm sm:flex"><span className="text-slate-400">TeamOS</span><ChevronRight size={14} className="text-slate-300" /><span className="font-semibold text-slate-700">{title}</span></div>
      <div className="sm:hidden text-sm font-semibold text-slate-700">{title}</div>
    </div>
    <div className="flex items-center gap-2 sm:gap-3">
      <div className="relative hidden w-[250px] lg:block">
        <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
        <Input ref={searchInput} value={query} onChange={(e) => { setQuery(e.target.value); setSearchOpen(true) }} onFocus={() => setSearchOpen(true)} onKeyDown={(e) => { if (e.key === 'Escape') setSearchOpen(false); if (e.key === 'Enter' && results[0]) { navigate(results[0].to); setSearchOpen(false); setQuery('') } }} placeholder="Search anything..." className="h-9 border-slate-200/80 bg-white/80 pl-9 pr-14 text-xs shadow-none" aria-label="Search workspace" />
        <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-slate-200 bg-slate-50 px-1 py-0.5 text-[9px] font-medium text-slate-400">⌘ K</span>
        {searchOpen && query && <div className="absolute left-0 right-0 top-[calc(100%+8px)] z-50 overflow-hidden rounded-xl border border-slate-200 bg-white p-1.5 shadow-xl">
          {results.length ? results.map((result, i) => <button key={`${result.sub}-${i}`} onClick={() => { navigate(result.to); setSearchOpen(false); setQuery('') }} className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-slate-50"><span className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600"><result.icon size={14} /></span><span className="min-w-0 flex-1 truncate text-xs font-medium text-slate-700">{result.title}</span><span className="text-[10px] text-slate-400">{result.sub}</span></button>) : <p className="px-3 py-4 text-center text-xs text-slate-400">No matches in this workspace</p>}
        </div>}
      </div>
      <div className="relative">
        <Button variant="ghost" size="icon" className="relative h-9 w-9 text-slate-500" aria-label="Notifications" aria-expanded={notificationsOpen} onClick={() => { const opening = !notificationsOpen; setNotificationsOpen(opening); setProfileOpen(false); if (opening) void loadNotifications() }}><Bell size={18} />{notifications.some((item) => !item.read_at) && <span className="absolute right-[7px] top-[7px] h-2 w-2 rounded-full border-2 border-[#f7f8fc] bg-rose-500" />}</Button>
        {notificationsOpen && <div className="absolute right-0 top-[calc(100%+12px)] z-50 w-[310px] rounded-xl border border-slate-200 bg-white p-4 shadow-xl"><div className="flex items-center justify-between"><p className="text-sm font-semibold text-slate-800">Notifications</p><span className="text-[10px] font-semibold text-indigo-600">{notifications.filter((item) => !item.read_at).length} unread</span></div>{notificationError && <p role="alert" className="mt-2 text-[10px] text-rose-600">{notificationError}</p>}<div className="mt-3 max-h-80 space-y-1 overflow-y-auto">{notificationLoading && !notifications.length ? <p className="py-4 text-center text-xs text-slate-400">Loading notifications…</p> : notifications.length ? notifications.map((item) => <button key={item.id} data-testid={`notification-${item.id}`} onClick={() => void openNotification(item)} className={`w-full rounded-lg p-2.5 text-left hover:bg-slate-50 ${item.read_at ? 'opacity-70' : 'bg-indigo-50/50'}`}><span className="block text-xs font-semibold text-slate-800">{notificationTitle(item)}</span><span className="mt-1 block truncate text-[10px] text-slate-500">{String(item.payload.title ?? (item.target_type === 'meeting' ? 'Open meeting invitation' : 'Open private conversation'))}</span><span className="mt-1 block text-[9px] text-slate-400">{new Date(item.created_at).toLocaleString()}</span></button>) : <p className="py-4 text-center text-xs text-slate-400">No notifications yet.</p>}</div></div>}
      </div>
      <div className="relative border-l border-slate-200 pl-3">
        <button onClick={() => { setProfileOpen((open) => !open); setNotificationsOpen(false); setLogoutError('') }} className="flex items-center gap-2 rounded-full p-0.5 pr-1 transition hover:bg-white" aria-label="Open user profile" aria-expanded={profileOpen}><Avatar initials={userInitials} color="violet" size="sm" /><span className="hidden text-left sm:block"><span className="block max-w-36 truncate text-[11px] font-semibold leading-4 text-slate-700">{user?.full_name ?? 'TeamOS member'}</span><span className="block text-[10px] leading-3 text-slate-400">My account</span></span></button>
        {profileOpen && <div className="absolute right-0 top-[calc(100%+13px)] z-50 w-60 rounded-xl border border-slate-200 bg-white p-3 shadow-xl"><div className="flex items-center gap-3 border-b border-slate-100 pb-3"><Avatar initials={userInitials} color="violet" /><div className="min-w-0"><p className="truncate text-sm font-semibold text-slate-800">{user?.full_name}</p><p className="truncate text-xs text-slate-400">{user?.email}</p></div></div><div className="pt-3"><p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Account</p><p className="mt-1 text-xs font-medium text-slate-600">Active TeamOS session</p></div>{logoutError && <p className="mt-3 text-xs text-rose-600" role="alert">{logoutError}</p>}<button disabled={logoutError === 'Signing out…'} onClick={async () => { setLogoutError('Signing out…'); try { await logout(); navigate('/login', { replace: true }) } catch (error) { setLogoutError(error instanceof Error ? error.message : 'Could not sign out. Try again.') } }} className="mt-3 w-full rounded-lg bg-slate-50 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 disabled:opacity-60">Sign out</button></div>}
      </div>
    </div>
    {(searchOpen && !query) && <button aria-label="Close search results" onClick={() => setSearchOpen(false)} className="fixed inset-0 z-20 cursor-default" />}
  </header>
}
