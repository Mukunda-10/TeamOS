import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { CalendarDays, Clock3, MapPin, Plus, Search, Video } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Avatar } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Modal } from '@/components/ui/modal'
import { useAuth } from '@/context/AuthContext'
import { AuthApiError } from '@/features/auth/authApi'
import { useLocation } from 'react-router-dom'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { loadAssignableMembers, type AssignableOrganizationMember } from '@/lib/organizationMembers'
import type { Meeting, MeetingNote, MeetingParticipant } from './meetingsApi'

const stripe = ['bg-violet-500', 'bg-amber-400', 'bg-sky-500', 'bg-teal-500']
const initials = (name: string) => name.split(/\s+/).map((part) => part[0]).join('').slice(0, 2).toUpperCase()
const formatDate = (date: Date, options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(undefined, options).format(date)
const dayKey = (date: Date) => `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`

export function MeetingsPage() {
  const { user, requestAuthenticatedJson } = useAuth()
  const location = useLocation()
  const { selectedOrganizationId } = useOrganizationScope()
  const [meetings, setMeetings] = useState<Meeting[]>([])
  const [participants, setParticipants] = useState<Record<string, MeetingParticipant[]>>({})
  const [members, setMembers] = useState<AssignableOrganizationMember[]>([])
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All upcoming')
  const [createOpen, setCreateOpen] = useState(false)
  const [selected, setSelected] = useState<Meeting | null>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [error, setError] = useState('')
  const [detailsStatus, setDetailsStatus] = useState<'idle' | 'loading' | 'ready' | 'error'>('idle')
  const [note, setNote] = useState<MeetingNote | null>(null)
  const [noteBody, setNoteBody] = useState('')
  const [inheritNoteAccess, setInheritNoteAccess] = useState(false)
  const [notesUnavailable, setNotesUnavailable] = useState(false)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [startsAt, setStartsAt] = useState('')
  const [endsAt, setEndsAt] = useState('')
  const [invitees, setInvitees] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const orgRef = useRef(selectedOrganizationId)
  const openedNavigationTarget = useRef('')
  const requestRef = useRef(requestAuthenticatedJson)
  orgRef.current = selectedOrganizationId
  requestRef.current = requestAuthenticatedJson

  const load = useCallback(async (orgId: string) => {
    const [rows, directory] = await Promise.all([
      requestRef.current<Meeting[]>('GET', `/api/v1/organizations/${orgId}/meetings?limit=100&offset=0`),
      loadAssignableMembers(orgId, (path) => requestRef.current<AssignableOrganizationMember[]>('GET', path)),
    ])
    if (orgRef.current !== orgId) return
    setMeetings(rows); setMembers(directory)
    const entries = await Promise.all(rows.map(async (meeting) => {
      try { return [meeting.id, await requestRef.current<MeetingParticipant[]>('GET', `/api/v1/organizations/${orgId}/meetings/${meeting.id}/participants`)] as const }
      catch { return [meeting.id, []] as const }
    }))
    if (orgRef.current === orgId) setParticipants(Object.fromEntries(entries))
  }, [])

  useEffect(() => {
    let cancelled = false
    setMeetings([]); setParticipants({}); setMembers([]); setSelected(null); setCreateOpen(false); setInvitees([]); setNote(null); setNoteBody(''); setError(''); setStatus('loading')
    if (!selectedOrganizationId || !user) { setStatus('ready'); return }
    const orgId = selectedOrganizationId
    void load(orgId).then(() => { if (!cancelled) setStatus('ready') }).catch((cause: unknown) => {
      if (cancelled) return
      setStatus('error'); setError(cause instanceof Error ? cause.message : 'Unable to load meetings.')
    })
    return () => { cancelled = true }
  }, [selectedOrganizationId, user?.id, load])

  const now = new Date()
  const tomorrow = new Date(now); tomorrow.setDate(now.getDate() + 1)
  const todaysCount = meetings.filter((meeting) => dayKey(new Date(meeting.starts_at)) === dayKey(now) && meeting.status === 'scheduled').length
  const upcoming = meetings.filter((meeting) => meeting.status === 'scheduled' && new Date(meeting.ends_at).getTime() >= Date.now())
  const filtered = useMemo(() => meetings.filter((meeting) => {
    const start = new Date(meeting.starts_at)
    const matchesQuery = `${meeting.title} ${meeting.description ?? ''}`.toLowerCase().includes(query.toLowerCase())
    const matchesDay = filter === 'All upcoming' ? meeting.status === 'scheduled' && new Date(meeting.ends_at).getTime() >= Date.now()
      : filter === 'Today' ? dayKey(start) === dayKey(now) : dayKey(start) === dayKey(tomorrow)
    return matchesQuery && matchesDay
  }), [meetings, query, filter])

  async function openMeeting(meeting: Meeting) {
    setSelected(meeting); setDetailsStatus('loading'); setNote(null); setNoteBody(''); setNotesUnavailable(false); setError('')
    if (!selectedOrganizationId) return
    try {
      const orgId = selectedOrganizationId
      const [attendees, meetingNote] = await Promise.all([
        requestAuthenticatedJson<MeetingParticipant[]>('GET', `/api/v1/organizations/${orgId}/meetings/${meeting.id}/participants`),
        requestAuthenticatedJson<MeetingNote>('GET', `/api/v1/organizations/${orgId}/meetings/${meeting.id}/notes`).catch((cause: unknown) => {
          if (cause instanceof AuthApiError && cause.status === 404) return null
          throw cause
        }),
      ])
      if (orgRef.current !== orgId) return
      setParticipants((rows) => ({ ...rows, [meeting.id]: attendees }))
      setNote(meetingNote); setNoteBody(meetingNote?.body ?? '')
      setInheritNoteAccess(meetingNote?.inherit_participant_access ?? false); setNotesUnavailable(!meetingNote)
      setDetailsStatus('ready')
    } catch (cause) { setDetailsStatus('error'); setError(cause instanceof Error ? cause.message : 'Unable to load meeting details.') }
  }

  async function createMeeting(event: React.FormEvent) {
    event.preventDefault()
    if (!selectedOrganizationId || !title.trim() || !startsAt || !endsAt || saving) return
    setSaving(true); setError('')
    try {
      const orgId = selectedOrganizationId
      const created = await requestAuthenticatedJson<Meeting>('POST', `/api/v1/organizations/${orgId}/meetings`, {
        title: title.trim(), description: description.trim() || null,
        starts_at: new Date(startsAt).toISOString(), ends_at: new Date(endsAt).toISOString(),
        participant_membership_ids: invitees,
      })
      if (orgRef.current !== orgId) return
      setMeetings((rows) => [...rows, created].sort((a, b) => a.starts_at.localeCompare(b.starts_at)))
      setParticipants((rows) => ({ ...rows, [created.id]: [] }))
      setCreateOpen(false); setTitle(''); setDescription(''); setStartsAt(''); setEndsAt(''); setInvitees([])
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Meeting could not be scheduled.') }
    finally { setSaving(false) }
  }

  async function respond(response: 'accepted' | 'declined') {
    if (!selected || !selectedOrganizationId) return
    try {
      await requestAuthenticatedJson<unknown>('PUT', `/api/v1/organizations/${selectedOrganizationId}/meetings/${selected.id}/participation?response=${response}`)
      const rows = await requestAuthenticatedJson<MeetingParticipant[]>('GET', `/api/v1/organizations/${selectedOrganizationId}/meetings/${selected.id}/participants`)
      setParticipants((current) => ({ ...current, [selected.id]: rows }))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Your response could not be saved.') }
  }

  async function saveNotes(event: React.FormEvent) {
    event.preventDefault()
    if (!selected || !selectedOrganizationId || !noteBody.trim()) return
    try {
      const updated = await requestAuthenticatedJson<MeetingNote>('PUT', `/api/v1/organizations/${selectedOrganizationId}/meetings/${selected.id}/notes`, { body: noteBody, inherit_participant_access: inheritNoteAccess })
      setNote(updated); setNotesUnavailable(false)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Meeting notes could not be saved.') }
  }

  async function cancelMeeting() {
    if (!selected || !selectedOrganizationId || !window.confirm(`Cancel “${selected.title}”?`)) return
    try {
      const updated = await requestAuthenticatedJson<Meeting>('PATCH', `/api/v1/organizations/${selectedOrganizationId}/meetings/${selected.id}`, { status: 'cancelled' })
      setMeetings((rows) => rows.map((row) => row.id === updated.id ? updated : row))
      setSelected(updated)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Meeting could not be cancelled.') }
  }

  const selectedParticipants = selected ? participants[selected.id] ?? [] : []
  const isOrganizer = selectedParticipants.some((participant) => participant.is_current_user && participant.participant_role === 'organizer')
  const ownInvitation = selectedParticipants.find((participant) => participant.is_current_user && participant.status === 'invited' && participant.participant_role !== 'organizer')

  useEffect(() => {
    const targetId = (location.state as { meetingId?: string } | null)?.meetingId
    if (!targetId || openedNavigationTarget.current === `${location.key}:${targetId}`) return
    const meeting = meetings.find((row) => row.id === targetId)
    if (!meeting) return
    openedNavigationTarget.current = `${location.key}:${targetId}`
    void openMeeting(meeting)
  }, [location.key, location.state, meetings])

  return <div className="animate-fade-in">
    <PageHeading title="Meetings" description="Make time for alignment, ideas and decisions." action={<Button onClick={() => { setError(''); setCreateOpen(true) }}><Plus size={16} /> Schedule meeting</Button>} />
    {error && <p role="alert" className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
    <div className="mb-5 rounded-2xl bg-gradient-to-r from-indigo-600 to-violet-600 p-5 text-white shadow-soft sm:p-6"><div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center"><div><p className="text-[10px] font-bold uppercase tracking-[0.15em] text-indigo-200">Today · {formatDate(now, { weekday: 'long', month: 'long', day: 'numeric' })}</p><h2 className="mt-1 text-xl font-semibold tracking-tight">A day to connect.</h2><p className="mt-1 text-xs text-indigo-100/80">You have {todaysCount} meetings on your calendar today.</p></div><div className="flex items-center gap-2 rounded-xl border border-white/15 bg-white/10 px-3 py-2.5"><CalendarDays size={16} className="text-indigo-100" /><div><p className="text-[10px] font-medium text-indigo-100">Next up</p><p className="text-xs font-semibold">{upcoming[0]?.title ?? 'Nothing scheduled'}</p></div></div></div></div>
    <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div className="flex gap-1 rounded-lg border border-slate-200 bg-white p-1">{['All upcoming', 'Today', 'Tomorrow'].map((item) => <button key={item} onClick={() => setFilter(item)} className={`rounded-md px-3 py-2 text-[11px] font-semibold transition ${filter === item ? 'bg-indigo-50 text-indigo-700' : 'text-slate-500 hover:bg-slate-50'}`}>{item}</button>)}</div><div className="relative w-full sm:max-w-xs"><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search meetings..." className="pl-9" /></div></div>
    {status === 'loading' ? <Card className="py-14 text-center text-xs text-slate-400">Loading meetings…</Card> : status === 'error' ? <Card className="py-14 text-center text-xs text-rose-600">Meetings could not be loaded.</Card> : <div className="space-y-3">{filtered.map((meeting, index) => { const start = new Date(meeting.starts_at); const end = new Date(meeting.ends_at); const duration = Math.max(1, Math.round((end.getTime() - start.getTime()) / 60000)); const people = participants[meeting.id] ?? []; const organizer = people.find((person) => person.participant_role === 'organizer'); return <Card key={meeting.id} className="flex overflow-hidden transition hover:shadow-soft"><span className={`w-1.5 shrink-0 ${stripe[index % stripe.length]}`} /><button onClick={() => void openMeeting(meeting)} className="flex min-w-0 flex-1 flex-col gap-4 p-4 text-left sm:flex-row sm:items-center sm:px-5"><div className="flex min-w-[130px] items-center gap-3"><span className="flex h-11 w-11 flex-col items-center justify-center rounded-xl bg-slate-50"><span className="text-[10px] font-semibold text-slate-700">{formatDate(start, { hour: 'numeric' })}</span><span className="text-[8px] font-medium text-slate-400">{formatDate(start, { minute: '2-digit' })}</span></span><div><p className="text-[9px] font-semibold uppercase tracking-wider text-slate-400">{formatDate(start, { weekday: 'short', month: 'short', day: 'numeric' })}</p><p className="mt-0.5 text-[10px] text-slate-500">{duration} min · {meeting.status}</p></div></div><div className="min-w-0 flex-1"><h3 className="truncate text-sm font-semibold text-slate-800">{meeting.title}</h3><div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-slate-400"><span className="flex items-center gap-1"><MapPin size={11} />{meeting.team_id ? 'Team meeting' : meeting.project_id ? 'Project meeting' : 'Organization meeting'}</span><span className="flex items-center gap-1"><Clock3 size={11} />{duration} minutes</span><span>Organizer: {organizer?.full_name ?? 'Organizer unavailable'}</span></div></div><div className="flex items-center justify-between gap-3 sm:justify-end"><div className="flex -space-x-2">{people.slice(0, 4).map((person) => <Avatar key={person.organization_membership_id} initials={initials(person.full_name)} color="blue" size="sm" />)}<span className="ml-2 self-center text-[10px] text-slate-400">{people.length} people</span></div><span className="hidden rounded-lg bg-indigo-50 p-2 text-indigo-600 sm:inline-flex"><Video size={15} /></span></div></button></Card> })}{!filtered.length && <Card className="py-14 text-center"><CalendarDays className="mx-auto text-slate-300" size={28} /><p className="mt-3 text-sm font-semibold text-slate-700">No meetings found</p><p className="mt-1 text-xs text-slate-400">Try another search or schedule a new meeting.</p></Card>}</div>}
    <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Schedule a meeting" description="Invite active organization members to this meeting."><form onSubmit={createMeeting} className="max-h-[70vh] space-y-3 overflow-y-auto"><label className="block text-xs font-semibold text-slate-700">Title<Input required maxLength={240} value={title} onChange={(e) => setTitle(e.target.value)} className="mt-1" /></label><label className="block text-xs font-semibold text-slate-700">Description<Input maxLength={10000} value={description} onChange={(e) => setDescription(e.target.value)} className="mt-1" /></label><div className="grid grid-cols-2 gap-3"><label className="block text-xs font-semibold text-slate-700">Starts<Input required type="datetime-local" value={startsAt} onChange={(e) => setStartsAt(e.target.value)} className="mt-1" /></label><label className="block text-xs font-semibold text-slate-700">Ends<Input required type="datetime-local" value={endsAt} onChange={(e) => setEndsAt(e.target.value)} className="mt-1" /></label></div><fieldset><legend className="mb-1 text-xs font-semibold text-slate-700">Invite attendees</legend><div className="max-h-36 space-y-1 overflow-y-auto rounded-lg border border-slate-200 p-2">{members.filter((member) => !member.is_current_user).map((member) => <label key={member.membership_id} className="flex items-center gap-2 p-1 text-xs text-slate-600"><input type="checkbox" checked={invitees.includes(member.membership_id)} onChange={(event) => setInvitees((rows) => event.target.checked ? [...new Set([...rows, member.membership_id])] : rows.filter((id) => id !== member.membership_id))} />{member.user_name} · {member.role}</label>)}{status === 'loading' && <p className="text-xs text-slate-400">Loading active members…</p>}{status === 'error' && <p className="text-xs text-rose-600">Member directory could not be loaded. Close this dialog and retry.</p>}{status === 'ready' && !members.some((member) => !member.is_current_user) && <p className="text-xs text-slate-400">No other active members available.</p>}</div></fieldset><div className="flex justify-end gap-2 pt-2"><Button variant="outline" type="button" onClick={() => setCreateOpen(false)}>Cancel</Button><Button type="submit" disabled={saving || status !== 'ready'}>{saving ? 'Scheduling…' : 'Schedule meeting'}</Button></div></form></Modal>
    <Modal open={!!selected} onClose={() => setSelected(null)} title={selected?.title ?? 'Meeting'} description={selected ? `${formatDate(new Date(selected.starts_at), { weekday: 'long', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' })} · ${Math.max(1, Math.round((new Date(selected.ends_at).getTime() - new Date(selected.starts_at).getTime()) / 60000))} min` : undefined}>
      {detailsStatus === 'loading' ? <p className="text-xs text-slate-500">Loading meeting details…</p> : detailsStatus === 'error' ? <p className="text-xs text-rose-600">Meeting details are unavailable.</p> : <div className="space-y-4"><p className="whitespace-pre-wrap text-xs text-slate-600">{selected?.description || 'No description provided.'}</p><div><p className="mb-2 text-xs font-semibold text-slate-700">Attendees</p><div className="space-y-2">{selectedParticipants.map((person) => <div key={person.organization_membership_id} className="flex items-center gap-2"><Avatar initials={initials(person.full_name)} color="blue" size="sm" /><span className="flex-1 text-xs text-slate-700">{person.full_name}{person.participant_role === 'organizer' ? ' · Organizer' : ''}</span><span className="text-[10px] capitalize text-slate-400">{person.status}</span></div>)}</div></div>
      {ownInvitation && <div className="flex gap-2"><Button variant="outline" onClick={() => void respond('declined')}>Decline invitation</Button><Button onClick={() => void respond('accepted')}>Accept invitation</Button></div>}
      {isOrganizer && selected?.status === 'scheduled' && <Button variant="outline" onClick={() => void cancelMeeting()}>Cancel meeting</Button>}
      {note && <section className="rounded-xl border border-slate-100 bg-slate-50 p-3"><p className="mb-2 text-xs font-semibold text-slate-700">Meeting notes</p><p className="whitespace-pre-wrap text-xs leading-5 text-slate-600">{note.body}</p></section>}
      {isOrganizer ? <form onSubmit={saveNotes} className="space-y-2 rounded-xl border border-slate-100 p-3"><label className="block text-xs font-semibold text-slate-700">{note ? 'Edit meeting notes' : 'Add meeting notes'}<textarea value={noteBody} onChange={(e) => setNoteBody(e.target.value)} maxLength={500000} rows={4} className="mt-2 w-full rounded-lg border border-slate-200 p-2 text-xs" /></label><label className="flex items-center gap-2 text-[11px] text-slate-600"><input type="checkbox" checked={inheritNoteAccess} onChange={(e) => setInheritNoteAccess(e.target.checked)} />Allow accepted attendees to read these notes</label><Button type="submit" size="sm" disabled={!noteBody.trim()}>Save notes</Button></form> : notesUnavailable && <p className="text-[11px] text-slate-400">Meeting notes are private to the creator unless attendee access is enabled.</p>}
      <Button variant="outline" className="w-full" onClick={() => setSelected(null)}>Close details</Button></div>}
    </Modal>
  </div>
}
