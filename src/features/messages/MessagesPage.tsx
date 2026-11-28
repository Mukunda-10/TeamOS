import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Hash, MessageCircle, Plus, Search, Send, Smile, Sparkles, Users } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Avatar } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Modal } from '@/components/ui/modal'
import { useAuth } from '@/context/AuthContext'
import { useLocation } from 'react-router-dom'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { useToast } from '@/context/ToastContext'
import { loadAssignableMembers, type AssignableOrganizationMember } from '@/lib/organizationMembers'
import type { Conversation, ConversationMember, Message, MessageEvent } from './messagesApi'

type ConversationView = Conversation & { members: ConversationMember[]; messages: Message[] }
const timeLabel = (value: string) => new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(new Date(value))
const initials = (name: string) => name.split(/\s+/).map((part) => part[0]).join('').slice(0, 2).toUpperCase()
const apiOrigin = () => (import.meta.env.VITE_API_BASE_URL?.trim() || `${window.location.protocol}//${window.location.hostname}:8000`).replace(/\/$/, '')

export function MessagesPage() {
  const { user, requestAuthenticatedJson } = useAuth()
  const location = useLocation()
  const { selectedOrganizationId } = useOrganizationScope()
  const toast = useToast()
  const [conversations, setConversations] = useState<ConversationView[]>([])
  const [activeId, setActiveId] = useState('')
  const [query, setQuery] = useState('')
  const [message, setMessage] = useState('')
  const [members, setMembers] = useState<AssignableOrganizationMember[]>([])
  const [membersStatus, setMembersStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [selectedMember, setSelectedMember] = useState('')
  const [newOpen, setNewOpen] = useState(false)
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [creating, setCreating] = useState(false)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const orgRef = useRef(selectedOrganizationId)
  const requestRef = useRef(requestAuthenticatedJson)
  const socketRef = useRef<WebSocket | null>(null)
  const refreshVersionRef = useRef(0)
  orgRef.current = selectedOrganizationId
  requestRef.current = requestAuthenticatedJson

  const refresh = useCallback(async (orgId: string) => {
    const refreshVersion = ++refreshVersionRef.current
    const root = `/api/v1/organizations/${encodeURIComponent(orgId)}/conversations`
    const rows = await requestRef.current<Conversation[]>('GET', root)
    const details = await Promise.all(rows.map(async (conversation) => {
      const [participantRows, messageRows] = await Promise.all([
        requestRef.current<ConversationMember[]>('GET', `${root}/${conversation.id}/members`),
        requestRef.current<Message[]>('GET', `${root}/${conversation.id}/messages?limit=50`),
      ])
      return { ...conversation, members: participantRows, messages: messageRows.reverse() }
    }))
    if (orgRef.current === orgId && refreshVersion === refreshVersionRef.current) {
      setConversations(details)
      setActiveId((current) => details.some((row) => row.id === current) ? current : details[0]?.id ?? '')
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    socketRef.current?.close()
    socketRef.current = null
    setConversations([]); setActiveId(''); setMembers([]); setMembersStatus('loading'); setSelectedMember(''); setNewOpen(false); setError('')
    if (!selectedOrganizationId || !user) { setStatus('ready'); setMembersStatus('ready'); return }
    const orgId = selectedOrganizationId
    setStatus('loading')
    const loadMembers = () => loadAssignableMembers(orgId, (path) => requestRef.current<AssignableOrganizationMember[]>('GET', path))
      .then((rows) => { if (!cancelled && orgRef.current === orgId) { setMembers(rows); setMembersStatus('ready') } })
      .catch(() => { if (!cancelled && orgRef.current === orgId) setMembersStatus('error') })
    void Promise.all([refresh(orgId), loadMembers()]).then(() => { if (!cancelled) setStatus('ready') }).catch((cause: unknown) => {
      if (cancelled) return
      setStatus('error'); setError(cause instanceof Error ? cause.message : 'Unable to load conversations.')
    })
    return () => { cancelled = true; socketRef.current?.close(); socketRef.current = null }
  }, [selectedOrganizationId, user?.id, refresh])

  const active = conversations.find((row) => row.id === activeId) ?? null
  const filtered = useMemo(() => conversations.filter((row) => `${row.name ?? ''} ${row.members.filter((m) => !m.is_current_user).map((m) => m.full_name).join(' ')}`.toLowerCase().includes(query.toLowerCase())), [conversations, query])

  useEffect(() => {
    if (!active || !selectedOrganizationId) return
    const orgId = selectedOrganizationId
    const api = new URL(apiOrigin())
    const protocol = api.protocol === 'https:' ? 'wss:' : 'ws:'
    let disposed = false
    let retryTimer = 0
    let retryDelay = 1000
    let socket: WebSocket | null = null
    const connect = () => {
      if (disposed) return
      socket = new WebSocket(`${protocol}//${api.host}/api/v1/ws/organizations/${encodeURIComponent(orgId)}/conversations/${encodeURIComponent(active.id)}`)
      socketRef.current = socket
      socket.onopen = () => { retryDelay = 1000 }
      socket.onmessage = (event) => {
        try {
          const incoming = JSON.parse(event.data) as MessageEvent
          if (incoming.type !== 'message' || incoming.conversation_id !== active.id) return
          setConversations((items) => items.map((row) => row.id !== active.id || row.messages.some((item) => item.id === incoming.id) ? row : {
            ...row, updated_at: incoming.created_at,
            messages: [...row.messages, { ...incoming, organization_id: orgId, updated_at: incoming.created_at, edited_at: null }],
          }).sort((left, right) => right.updated_at.localeCompare(left.updated_at)))
        } catch { /* Ignore malformed server frames; REST remains authoritative. */ }
      }
      socket.onclose = () => {
        if (disposed) return
        retryTimer = window.setTimeout(connect, retryDelay)
        retryDelay = Math.min(retryDelay * 2, 15000)
      }
      socket.onerror = () => socket?.close()
    }
    connect()
    const poll = window.setInterval(() => {
      void requestRef.current<Message[]>('GET', `/api/v1/organizations/${encodeURIComponent(orgId)}/conversations/${encodeURIComponent(active.id)}/messages?limit=50`)
        .then((rows) => {
          if (orgRef.current !== orgId) return
          const chronological = rows.reverse()
          const latest = chronological[chronological.length - 1]
          setConversations((items) => items.map((row) => row.id !== active.id ? row : {
            ...row, updated_at: latest?.created_at ?? row.updated_at, messages: chronological,
          }).sort((left, right) => right.updated_at.localeCompare(left.updated_at)))
        }).catch(() => undefined)
    }, 10000)
    return () => { disposed = true; window.clearInterval(poll); window.clearTimeout(retryTimer); socket?.close(); if (socketRef.current === socket) socketRef.current = null }
  }, [active?.id, selectedOrganizationId, refresh])

  async function loadOlderMessages() {
    if (!active || !selectedOrganizationId || loadingOlder || active.messages.length < 50) return
    setLoadingOlder(true)
    try {
      const oldest = active.messages[0]
      const page = await requestAuthenticatedJson<Message[]>('GET', `/api/v1/organizations/${selectedOrganizationId}/conversations/${active.id}/messages?limit=50&before=${oldest.id}`)
      setConversations((rows) => rows.map((row) => row.id === active.id ? { ...row, messages: [...page.reverse(), ...row.messages] } : row))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Older messages could not be loaded.') }
    finally { setLoadingOlder(false) }
  }

  async function sendMessage(event: FormEvent) {
    event.preventDefault()
    if (!message.trim() || !active || !selectedOrganizationId || sending) return
    setSending(true); setError('')
    try {
      const posted = await requestAuthenticatedJson<Message>('POST', `/api/v1/organizations/${selectedOrganizationId}/conversations/${active.id}/messages`, { body: message.trim() })
      setConversations((items) => items.map((row) => row.id !== active.id || row.messages.some((item) => item.id === posted.id) ? row : { ...row, updated_at: posted.created_at, messages: [...row.messages, posted] }).sort((left, right) => right.updated_at.localeCompare(left.updated_at)))
      setMessage('')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Message could not be sent.') }
    finally { setSending(false) }
  }

  async function createConversation(event: FormEvent) {
    event.preventDefault()
    if (!selectedOrganizationId || !selectedMember || creating) return
    setCreating(true); setError('')
    try {
      const root = `/api/v1/organizations/${selectedOrganizationId}/conversations`
      const created = await requestAuthenticatedJson<Conversation>('POST', root, { kind: 'direct', is_private: true, participant_membership_ids: [selectedMember] })
      const participantRows = await requestAuthenticatedJson<ConversationMember[]>('GET', `${root}/${created.id}/members`)
      const view = { ...created, members: participantRows, messages: [] }
      // Prevent an older in-flight poll from replacing the just-created conversation
      // and restoring the previously selected conversation.
      refreshVersionRef.current += 1
      setConversations((rows) => [view, ...rows.filter((row) => row.id !== view.id)])
      setActiveId(created.id); setNewOpen(false); setSelectedMember('')
      toast('Private conversation created')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Conversation could not be created.') }
    finally { setCreating(false) }
  }

  const conversationName = (row: ConversationView) => row.name || row.members.filter((item) => !item.is_current_user).map((item) => item.full_name).join(', ') || 'Private conversation'
  const sendSocket = socketRef.current?.readyState === WebSocket.OPEN

  useEffect(() => {
    const targetId = (location.state as { conversationId?: string } | null)?.conversationId
    if (targetId && conversations.some((row) => row.id === targetId)) setActiveId(targetId)
  }, [location.key, location.state, conversations])

  return <div className="animate-fade-in">
    <PageHeading title="Messages" description="Keep conversations moving and your team in sync." action={<Button onClick={() => { setError(''); setNewOpen(true) }}><Plus size={16} /> New message</Button>} />
    {error && <p role="alert" className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
    <Card className="grid h-[min(690px,calc(100vh-220px))] min-h-[520px] grid-cols-1 overflow-hidden lg:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="flex min-h-0 flex-col border-b border-slate-100 lg:border-b-0 lg:border-r"><div className="p-4"><div className="relative"><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a conversation" className="h-9 pl-9 text-xs" /></div><div className="mt-4 flex items-center justify-between"><p className="text-[10px] font-bold uppercase tracking-[0.12em] text-slate-400">Recent</p><button onClick={() => setNewOpen(true)} aria-label="Start new conversation" className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-indigo-600"><Plus size={15} /></button></div></div>
        <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">{status === 'loading' ? <p className="p-4 text-center text-xs text-slate-400">Loading conversations…</p> : status === 'error' ? <p className="p-4 text-center text-xs text-rose-600">Conversations could not be loaded.</p> : filtered.map((row) => { const name = conversationName(row); const latest = row.messages[row.messages.length - 1]; return <button key={row.id} onClick={() => setActiveId(row.id)} className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-3 text-left transition ${active?.id === row.id ? 'bg-indigo-50/80' : 'hover:bg-slate-50'}`}><span className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[10px] font-bold text-slate-600">{initials(name)}{row.kind === 'channel' && <span className="absolute -bottom-0.5 -right-0.5 flex h-4 w-4 items-center justify-center rounded-full border-2 border-white bg-slate-500 text-white"><Hash size={8} /></span>}</span><span className="min-w-0 flex-1"><span className="flex items-center justify-between gap-2"><span className="truncate text-xs font-semibold text-slate-700">{name}</span><span className="shrink-0 text-[9px] text-slate-400">{latest ? timeLabel(latest.created_at) : ''}</span></span><span className="mt-1 block truncate text-[10px] text-slate-400">{latest ? `${row.members.find((member) => member.organization_membership_id === latest.author_membership_id)?.full_name ?? 'Member'}: ${latest.body}` : 'Start a conversation'}</span></span></button> })}{status === 'ready' && !filtered.length && <p className="p-4 text-center text-xs text-slate-400">No conversations found</p>}</div>
        <div className="border-t border-slate-100 p-3"><div className="flex items-center gap-2 rounded-lg bg-slate-50 p-2.5"><span className="flex h-7 w-7 items-center justify-center rounded-lg bg-violet-100 text-violet-600"><Sparkles size={14} /></span><p className="text-[10px] leading-4 text-slate-500">Messages stay within your organization workspace.</p></div></div>
      </aside>
      <section className="flex min-h-0 flex-col">{active ? <><header data-testid="active-conversation" data-conversation-id={active.id} className="flex items-center justify-between border-b border-slate-100 px-4 py-3.5 sm:px-5"><div className="flex items-center gap-3"><span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-sm font-bold text-indigo-600">{initials(conversationName(active))}</span><div><p className="text-sm font-semibold text-slate-800">{conversationName(active)}</p><p className="mt-0.5 flex items-center gap-1 text-[10px] text-slate-400">{active.kind === 'channel' ? <><Users size={11} /> Channel</> : <><span className={`h-1.5 w-1.5 rounded-full ${sendSocket ? 'bg-emerald-400' : 'bg-slate-300'}`} />{sendSocket ? 'Live' : 'Private conversation'}</>}</p></div></div><span className="hidden rounded-full bg-emerald-50 px-2.5 py-1 text-[9px] font-semibold text-emerald-700 sm:inline-flex">Private workspace</span></header>
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto bg-[#fcfcfe] px-4 py-5 sm:px-6">{active.messages.length ? <>{active.messages.length >= 50 && <div className="text-center"><Button variant="outline" size="sm" disabled={loadingOlder} onClick={() => void loadOlderMessages()}>{loadingOlder ? 'Loading…' : 'Load older messages'}</Button></div>}{active.messages.map((item) => { const author = active.members.find((member) => member.organization_membership_id === item.author_membership_id); const mine = author?.is_current_user ?? false; const name = author?.full_name ?? 'Member'; return <div key={item.id} className={`flex gap-2.5 ${mine ? 'flex-row-reverse' : ''}`}><Avatar initials={initials(name)} color={mine ? 'violet' : 'blue'} size="sm" /><div className={`max-w-[78%] ${mine ? 'text-right' : ''}`}><div className={`mb-1 flex items-center gap-2 text-[10px] ${mine ? 'justify-end' : ''}`}><span className="font-semibold text-slate-700">{mine ? 'You' : name}</span><span className="text-slate-400">{timeLabel(item.created_at)}</span></div><div className={`rounded-2xl px-3.5 py-2.5 text-xs leading-5 ${mine ? 'rounded-tr-sm bg-indigo-600 text-white' : 'rounded-tl-sm border border-slate-100 bg-white text-slate-600 shadow-sm'}`}>{item.body}</div></div></div> })}</> : <div className="flex h-full flex-col items-center justify-center text-center"><span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-500"><MessageCircle size={21} /></span><p className="mt-3 text-sm font-semibold text-slate-700">Start the conversation</p><p className="mt-1 max-w-xs text-xs text-slate-400">Send a message to {conversationName(active)} and keep the work moving.</p></div>}</div>
        <form onSubmit={sendMessage} className="border-t border-slate-100 bg-white p-3 sm:p-4"><div className="flex items-end gap-2 rounded-xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-indigo-300 focus-within:ring-2 focus-within:ring-indigo-500/10"><textarea value={message} onChange={(e) => setMessage(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void sendMessage(e as unknown as FormEvent) } }} rows={1} maxLength={20000} placeholder={`Message ${active.kind === 'channel' ? '#' : ''}${conversationName(active)}...`} className="max-h-24 min-h-9 flex-1 resize-y bg-transparent px-2 py-2 text-xs text-slate-700 outline-none placeholder:text-slate-400" aria-label="Write a message" /><button type="button" aria-label="Add a friendly reaction" onClick={() => setMessage((value) => `${value}${value ? ' ' : ''}✨`)} className="mb-1 rounded-lg p-2 text-slate-400 hover:bg-slate-50 hover:text-amber-500"><Smile size={16} /></button><Button type="submit" size="icon" className="h-8 w-8 shrink-0" disabled={!message.trim() || sending} aria-label="Send message"><Send size={14} /></Button></div><p className="mt-1.5 px-1 text-[9px] text-slate-400">Enter to send · Shift + Enter for a new line</p></form>
      </> : <div className="flex flex-1 flex-col items-center justify-center text-center text-xs text-slate-400"><MessageCircle size={26} className="text-slate-300"/><p className="mt-3">{status === 'loading' ? 'Loading messages…' : 'Choose a conversation or start a new one.'}</p></div>}</section>
    </Card>
    <Modal open={newOpen} onClose={() => { setNewOpen(false); setSelectedMember('') }} title="Start a conversation" description="Choose an active organization member to start a private message."><form onSubmit={createConversation} className="space-y-4"><label className="block"><span className="mb-1.5 block text-xs font-semibold text-slate-700">Employee</span><select required disabled={membersStatus !== 'ready'} value={selectedMember} onChange={(e) => setSelectedMember(e.target.value)} className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm"><option value="">{membersStatus === 'loading' ? 'Loading members…' : 'Select an employee'}</option>{members.filter((member) => !member.is_current_user).map((member) => <option key={member.membership_id} value={member.membership_id}>{member.user_name} · {member.role}</option>)}</select></label>{membersStatus === 'error' ? <div className="flex items-center justify-between text-xs text-rose-600"><span>Member directory could not be loaded.</span><Button type="button" variant="outline" size="sm" onClick={() => { const orgId = selectedOrganizationId; if (!orgId) return; setMembersStatus('loading'); void loadAssignableMembers(orgId, (path) => requestAuthenticatedJson<AssignableOrganizationMember[]>('GET', path)).then((rows) => { if (orgRef.current === orgId) { setMembers(rows); setMembersStatus('ready') } }).catch(() => { if (orgRef.current === orgId) setMembersStatus('error') }) }}>Retry</Button></div> : membersStatus === 'ready' && !members.some((member) => !member.is_current_user) && <p className="text-xs text-slate-500">No other active organization members are available.</p>}<div className="flex justify-end gap-2"><Button variant="outline" type="button" onClick={() => setNewOpen(false)}>Cancel</Button><Button type="submit" disabled={!selectedMember || creating || membersStatus !== 'ready'}>{creating ? 'Starting…' : 'Start chat'}</Button></div></form></Modal>
  </div>
}
