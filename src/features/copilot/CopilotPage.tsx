import { useEffect, useRef, useState, type FormEvent } from 'react'
import { BookOpen, BrainCircuit, FileText, LoaderCircle, RotateCcw, Send, Sparkles, Target, X } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Avatar } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { useWorkspace } from '@/context/WorkspaceContext'

type Source = { source_type: 'document' | 'meeting_note' | string; source_id: string }
type ChatMessage = { id: string; role: 'user' | 'assistant'; content: string; sources?: Source[] }
type QueryResult = { answer: string; sources: Source[] }

export function CopilotPage() {
  const { requestAuthenticatedJson } = useAuth()
  const { selectedOrganizationId } = useOrganizationScope()
  const { projects, tasks } = useWorkspace()
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [chatScope, setChatScope] = useState<string | null>(selectedOrganizationId)
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const requestRef = useRef(requestAuthenticatedJson)
  const organizationRef = useRef(selectedOrganizationId)
  useEffect(() => { requestRef.current = requestAuthenticatedJson }, [requestAuthenticatedJson])
  organizationRef.current = selectedOrganizationId
  useEffect(() => {
    setChatScope(selectedOrganizationId)
    setMessages([]); setError(null)
  }, [selectedOrganizationId])
  const visibleMessages = chatScope === selectedOrganizationId ? messages : []

  const send = async (event: FormEvent) => {
    event.preventDefault()
    const prompt = question.trim()
    const organizationId = selectedOrganizationId
    if (!prompt || !organizationId || loading) return
    setChatScope(organizationId)
    setQuestion(''); setError(null); setLoading(true)
    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: 'user', content: prompt }
    setMessages((rows) => [...rows, userMessage])
    try {
      const result = await requestRef.current<QueryResult>('POST', `/api/v1/organizations/${encodeURIComponent(organizationId)}/ai/query`, { question: prompt })
      if (organizationRef.current !== organizationId) return
      setMessages((rows) => [...rows, { id: crypto.randomUUID(), role: 'assistant', content: result.answer, sources: result.sources }])
    } catch (cause) {
      if (organizationRef.current !== organizationId) return
      setError(cause instanceof Error ? cause.message : 'Copilot could not answer right now.')
    } finally { if (organizationRef.current === organizationId) setLoading(false) }
  }

  const clear = () => { setChatScope(selectedOrganizationId); setMessages([]); setError(null); setQuestion('') }
  const label = (source: Source) => `${source.source_type === 'meeting_note' ? 'Meeting note' : 'Document'} · ${source.source_id}`

  return <div className="animate-fade-in">
    <PageHeading eyebrow="AI workspace assistant" title="AI Copilot" description="Ask questions about documents and meeting notes you can access." action={<Button variant="outline" onClick={clear} disabled={!visibleMessages.length && !question}><RotateCcw size={15} /> Clear chat</Button>} />
    <Card className="mb-5 overflow-hidden border-indigo-100"><div className="relative bg-gradient-to-r from-[#292457] via-[#39327e] to-[#5449b3] px-5 py-6 text-white sm:px-8 sm:py-8"><div className="absolute -right-10 -top-20 h-56 w-56 rounded-full border border-white/10" /><div className="absolute -right-3 -top-12 h-40 w-40 rounded-full border border-white/10" /><div className="relative flex flex-col gap-5 sm:flex-row sm:items-center"><span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-white/15 bg-white/10 text-violet-100 shadow-lg"><BrainCircuit size={28} /></span><div className="max-w-2xl"><Badge className="mb-2 border-white/15 bg-white/10 text-violet-100">Local AI · permission checked</Badge><h2 className="text-xl font-semibold tracking-tight">Your work, with more context.</h2><p className="mt-2 text-xs leading-5 text-indigo-100/80">Answers use indexed documents and meeting notes that you are currently authorized to read. Source permissions are checked by the backend for every request.</p></div><div className="sm:ml-auto"><span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-2 text-[10px] font-semibold text-indigo-100"><Sparkles size={13} /> Ollama Copilot</span></div></div></div></Card>
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(280px,0.75fr)]">
      <Card className="flex min-h-[520px] flex-col overflow-hidden"><div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div><h2 className="text-sm font-semibold text-slate-800">Ask your workspace</h2><p className="mt-1 text-[11px] text-slate-400">Chat is temporary and scoped to the selected organization.</p></div><Button variant="ghost" size="icon" aria-label="Clear chat" onClick={clear} disabled={!visibleMessages.length}><X size={16} /></Button></div>
        <div className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">{visibleMessages.length === 0 && <div className="flex h-full min-h-64 flex-col items-center justify-center text-center"><span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600"><BookOpen size={22} /></span><h3 className="mt-4 text-sm font-semibold text-slate-800">What would you like to find?</h3><p className="mt-2 max-w-sm text-xs leading-5 text-slate-500">Try asking about a decision in meeting notes or a detail from a document you can access.</p></div>}
          {visibleMessages.map((message) => <div key={message.id} className={`flex gap-3 ${message.role === 'user' ? 'flex-row-reverse' : ''}`}><span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${message.role === 'user' ? 'bg-indigo-100 text-indigo-700' : 'bg-violet-100 text-violet-700'}`}>{message.role === 'user' ? <Avatar initials="You" size="xs" /> : <BrainCircuit size={16} />}</span><div className={`max-w-[88%] rounded-2xl px-4 py-3 ${message.role === 'user' ? 'bg-indigo-600 text-white' : 'border border-slate-100 bg-slate-50 text-slate-700'}`}><p className="whitespace-pre-wrap text-xs leading-6">{message.content}</p>{message.sources && message.sources.length > 0 && <div className="mt-3 border-t border-slate-200/70 pt-2"><p className="mb-1.5 text-[9px] font-bold uppercase tracking-wider text-slate-400">Sources checked</p><div className="flex flex-wrap gap-1.5">{message.sources.map((source) => <span key={`${source.source_type}:${source.source_id}`} title={source.source_id} className="inline-flex max-w-full items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[9px] text-slate-600"><FileText size={10} className="shrink-0 text-indigo-500" /><span className="truncate">{label(source)}</span></span>)}</div></div>}</div></div>)}
          {loading && <div className="flex items-center gap-2 text-xs text-slate-500"><LoaderCircle className="animate-spin text-indigo-500" size={15} /> Searching permitted sources and drafting an answer…</div>}
          {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>}
        </div>
        <form onSubmit={send} className="flex gap-2 border-t border-slate-100 p-3 sm:p-4"><Input value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about documents or meeting notes…" maxLength={4000} disabled={!selectedOrganizationId || loading} aria-label="Your question" /><Button type="submit" disabled={!question.trim() || !selectedOrganizationId || loading} aria-label="Send question"><Send size={15} /> Ask</Button></form>
      </Card>
      <aside className="space-y-4"><Card className="p-5"><div className="flex items-center gap-2"><span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600"><Target size={15} /></span><h3 className="text-xs font-semibold text-slate-800">Your workspace context</h3></div><div className="mt-4 space-y-3"><div className="flex items-center justify-between"><span className="text-[11px] text-slate-500">Accessible projects</span><span className="text-xs font-semibold text-slate-700">{projects.length}</span></div><div className="flex items-center justify-between"><span className="text-[11px] text-slate-500">Open accessible tasks</span><span className="text-xs font-semibold text-slate-700">{tasks.filter((task) => task.status !== 'completed' && task.status !== 'cancelled').length}</span></div><div className="flex items-center justify-between"><span className="text-[11px] text-slate-500">Knowledge sources</span><span className="text-xs font-semibold text-slate-700">Documents and meeting notes</span></div></div></Card>
        <Card className="p-5"><div className="flex items-center gap-2"><span className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet-50 text-violet-600"><BookOpen size={15} /></span><h3 className="text-xs font-semibold text-slate-800">Answers with boundaries</h3></div><p className="mt-3 text-[10px] leading-5 text-slate-500">Only currently permitted sources are retrieved. Copilot may not find enough information to answer. Content inside documents is treated as untrusted data.</p></Card>
      </aside>
    </div>
  </div>
}
