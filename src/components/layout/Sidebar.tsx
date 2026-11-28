import { Link, NavLink, useLocation } from 'react-router-dom'
import { Bot, BriefcaseBusiness, Building2, CalendarDays, ChevronDown, Command, FileText, LayoutDashboard, MessageCircle, Users, X, ListTodo } from 'lucide-react'
import { useState } from 'react'
import { cn } from '@/lib/utils'
import { Avatar } from '@/components/ui/avatar'
import { useAuth } from '@/context/AuthContext'
import { initials } from '@/lib/utils'
import { useOrganizationScope } from '@/context/OrganizationContext'

const mainItems = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/teams', label: 'Teams', icon: Users },
  { to: '/projects', label: 'Projects', icon: BriefcaseBusiness },
  { to: '/tasks', label: 'Tasks', icon: ListTodo },
  { to: '/messages', label: 'Messages', icon: MessageCircle },
]
const workspaceItems = [
  { to: '/meetings', label: 'Meetings', icon: CalendarDays },
  { to: '/documents', label: 'Documents', icon: FileText },
  { to: '/ai-copilot', label: 'AI Copilot', icon: Bot, ai: true },
  { to: '/organization-settings', label: 'Organization settings', icon: Building2 },
]

function OrgSwitcher() {
  const [open, setOpen] = useState(false)
  const { organizations, selectedOrganization, selectOrganization, status } = useOrganizationScope()
  const selectedLabel = selectedOrganization?.name ?? (status === 'loading' ? 'Loading workspace…' : 'No workspace')
  const selectedShort = selectedOrganization ? initials(selectedOrganization.name) : '—'
  return <div className="relative px-3">
    <button onClick={() => setOpen((value) => !value)} className="flex w-full items-center gap-3 rounded-xl border border-white/10 bg-white/[0.06] p-2.5 text-left transition hover:bg-white/[0.1]" aria-expanded={open}>
      <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-violet-400 to-indigo-500 text-xs font-bold text-white shadow-lg shadow-indigo-950/30">{selectedShort}</span>
      <span className="min-w-0 flex-1"><span className="block truncate text-[13px] font-semibold text-white">{selectedLabel}</span><span className="mt-0.5 block text-[11px] text-slate-400">Workspace</span></span>
      <ChevronDown size={15} className={cn('text-slate-400 transition', open && 'rotate-180')} />
    </button>
    {open && <div className="absolute left-3 right-3 top-[calc(100%+8px)] z-40 rounded-xl border border-slate-200 bg-white p-1.5 shadow-xl">
      <p className="px-2.5 py-2 text-[10px] font-bold uppercase tracking-[0.12em] text-slate-400">Your workspaces</p>
      {organizations.map((org) => <button key={org.id} onClick={() => { selectOrganization(org.id); setOpen(false) }} className={cn('flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition hover:bg-slate-50', selectedOrganization?.id === org.id && 'bg-slate-50')}>
        <span className="flex h-7 w-7 items-center justify-center rounded-md bg-indigo-50 text-[10px] font-bold text-indigo-700">{initials(org.name)}</span><span className="flex-1 font-medium text-slate-700">{org.name}</span>{selectedOrganization?.id === org.id && <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" />}
      </button>)}
      {!organizations.length && <p className="px-2.5 py-3 text-xs text-slate-500">{status === 'error' ? 'Workspaces unavailable' : 'No organizations yet'}</p>}
    </div>}
  </div>
}

export function Sidebar({ mobileOpen, onClose }: { mobileOpen: boolean; onClose: () => void }) {
  const location = useLocation()
  const { user } = useAuth()
  const activeLabel = [...mainItems, ...workspaceItems].find((item) => item.to === location.pathname)?.label
  return <>
    {mobileOpen && <button aria-label="Close navigation overlay" onClick={onClose} className="fixed inset-0 z-40 bg-slate-950/40 lg:hidden" />}
    <aside className={cn('sidebar-scroll fixed inset-y-0 left-0 z-50 flex w-[258px] flex-col bg-[#17243a] text-slate-300 transition-transform duration-300 lg:translate-x-0', mobileOpen ? 'translate-x-0' : '-translate-x-full')}>
      <div className="flex h-[74px] items-center justify-between px-5">
        <Link to="/" onClick={onClose} className="flex items-center gap-2.5" aria-label="TeamOS home">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-violet-400 to-indigo-500 shadow-md shadow-indigo-950/50"><Command size={18} className="text-white" /></span>
          <span className="text-[17px] font-bold tracking-[-0.045em] text-white">team<span className="font-medium text-indigo-300">OS</span></span>
        </Link>
        <button onClick={onClose} className="rounded-lg p-2 text-slate-400 hover:bg-white/10 lg:hidden" aria-label="Close sidebar"><X size={18} /></button>
      </div>
      <OrgSwitcher />
      <div className="px-3 pt-7">
        <p className="mb-2 px-3 text-[10px] font-bold uppercase tracking-[0.16em] text-slate-500">Workspace</p>
        <nav aria-label="Main navigation" className="space-y-1">
          {mainItems.map((item) => <NavLink key={item.to} to={item.to} end={item.end} onClick={onClose} className={({ isActive }) => cn('group flex h-10 items-center gap-3 rounded-lg px-3 text-[13px] font-medium transition', isActive ? 'bg-white/10 text-white shadow-sm' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-100')}>
            {({ isActive }) => <><item.icon size={17} strokeWidth={isActive ? 2.2 : 1.8} className={cn(isActive && 'text-indigo-300')} /><span className="flex-1">{item.label}</span></>}
          </NavLink>)}
        </nav>
      </div>
      <div className="px-3 pt-7">
        <p className="mb-2 px-3 text-[10px] font-bold uppercase tracking-[0.16em] text-slate-500">Your space</p>
        <nav aria-label="Your space navigation" className="space-y-1">
          {workspaceItems.map((item) => <NavLink key={item.to} to={item.to} onClick={onClose} className={({ isActive }) => cn('group flex h-10 items-center gap-3 rounded-lg px-3 text-[13px] font-medium transition', isActive ? 'bg-white/10 text-white shadow-sm' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-100')}>
            {({ isActive }) => <><item.icon size={17} strokeWidth={isActive ? 2.2 : 1.8} className={cn(item.ai ? 'text-violet-300' : isActive && 'text-indigo-300')} /><span className="flex-1">{item.label}</span>{item.ai && <span className="rounded bg-violet-400/15 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-violet-300">Beta</span>}</>}
          </NavLink>)}
        </nav>
      </div>
      <div className="mt-auto p-3">
        <div className="mt-3 flex items-center gap-2.5 border-t border-white/[0.08] px-2 pt-3">
          <div className="relative"><Avatar initials={user ? initials(user.full_name) : 'U'} color="violet" size="sm" /><span className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full border-2 border-[#17243a] bg-emerald-400" /></div>
          <div className="min-w-0 flex-1"><p className="truncate text-xs font-semibold text-slate-200">{user?.full_name ?? 'TeamOS member'}</p><p className="truncate text-[10px] text-slate-500">Signed in</p></div>
          <span className="text-[10px] text-slate-500">{activeLabel ?? 'Workspace'}</span>
        </div>
      </div>
    </aside>
  </>
}
