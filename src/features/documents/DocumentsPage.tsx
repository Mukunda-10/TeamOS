import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Download, FileSpreadsheet, FileText, FolderOpen, LayoutGrid, List, LoaderCircle, Search, Trash2, Upload, X } from 'lucide-react'
import { PageHeading } from '@/components/shared/PageHeading'
import { Avatar } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Modal } from '@/components/ui/modal'
import { useAuth } from '@/context/AuthContext'
import { useOrganizationScope } from '@/context/OrganizationContext'
import { loadAssignableMembers, type AssignableOrganizationMember } from '@/lib/organizationMembers'

type DocumentRecord = {
  id: string; organization_id: string; title: string; description: string | null
  status: string; owner_membership_id: string; project_id: string | null; team_id: string | null
  original_filename: string | null; file_extension: string | null; mime_type: string | null
  file_size_bytes: number | null; processing_status: 'uploaded' | 'processing' | 'ready' | 'failed'
  has_original_file: boolean
  content_version: number; acl_version: number; created_at: string; updated_at: string
}
type DocumentBody = { id: string; content_version: number; content: string }
type DocumentGrant = { id: string; organization_membership_id: string | null; team_id: string | null; project_id: string | null; status: string; permissions: string[] }

const tone: Record<string, string> = { '.pdf': 'bg-rose-50 text-rose-600', '.docx': 'bg-sky-50 text-sky-600', '.txt': 'bg-slate-100 text-slate-600' }
const extensionOf = (doc: DocumentRecord) => doc.file_extension?.toLowerCase() ?? '.txt'
const formatSize = (bytes: number | null) => bytes === null ? '—' : bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`
const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase() || 'U'

export function DocumentsPage() {
  const { requestAuthenticatedJson, requestAuthenticatedFormData, requestAuthenticatedBlob } = useAuth()
  const { selectedOrganizationId } = useOrganizationScope()
  const apiRef = useRef(requestAuthenticatedJson)
  const uploadRef = useRef(requestAuthenticatedFormData)
  const blobRef = useRef(requestAuthenticatedBlob)
  const activeOrgRef = useRef(selectedOrganizationId)
  activeOrgRef.current = selectedOrganizationId
  useEffect(() => { apiRef.current = requestAuthenticatedJson }, [requestAuthenticatedJson])
  useEffect(() => { uploadRef.current = requestAuthenticatedFormData }, [requestAuthenticatedFormData])
  useEffect(() => { blobRef.current = requestAuthenticatedBlob }, [requestAuthenticatedBlob])

  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [members, setMembers] = useState<AssignableOrganizationMember[]>([])
  const [loadedOrg, setLoadedOrg] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All files')
  const [view, setView] = useState<'list' | 'grid'>('list')
  const [selected, setSelected] = useState<DocumentRecord | null>(null)
  const [content, setContent] = useState<string | null>(null)
  const [contentLoading, setContentLoading] = useState(false)
  const [grants, setGrants] = useState<DocumentGrant[]>([])
  const [grantMember, setGrantMember] = useState('')
  const [grantPermission, setGrantPermission] = useState<'documents.read' | 'documents.write'>('documents.read')
  const [grantBusy, setGrantBusy] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [description, setDescription] = useState('')
  const [deleting, setDeleting] = useState(false)

  const root = selectedOrganizationId ? `/api/v1/organizations/${encodeURIComponent(selectedOrganizationId)}` : null
  const load = useCallback(async (orgId: string, search: string) => {
    setLoading(true); setError(null)
    try {
      const base = `/api/v1/organizations/${encodeURIComponent(orgId)}`
      const params = new URLSearchParams({ limit: '100', offset: '0' })
      if (search.trim()) params.set('search', search.trim())
      const rows = await apiRef.current<DocumentRecord[]>('GET', `${base}/documents?${params}`)
      const directory = await loadAssignableMembers(orgId, (path) => apiRef.current('GET', path)).catch(() => [])
      if (activeOrgRef.current !== orgId) return
      setDocuments(rows); setMembers(directory); setLoadedOrg(orgId)
    } catch (cause) {
      if (activeOrgRef.current !== orgId) return
      setDocuments([]); setMembers([]); setError(cause instanceof Error ? cause.message : 'Documents could not be loaded.')
      setLoadedOrg(orgId)
    } finally { if (activeOrgRef.current === orgId) setLoading(false) }
  }, [selectedOrganizationId])

  useEffect(() => {
    setDocuments([]); setMembers([]); setLoadedOrg(null); setSelected(null); setContent(null); setGrants([])
    setUploadOpen(false); setUploadFile(null)
    if (!selectedOrganizationId) { setLoading(false); return }
    const timer = window.setTimeout(() => void load(selectedOrganizationId, query), query ? 250 : 0)
    return () => window.clearTimeout(timer)
  }, [selectedOrganizationId, query, load])

  const memberById = useMemo(() => new Map(members.map((member) => [member.membership_id, member])), [members])
  const filtered = useMemo(() => documents.filter((doc) => filter === 'All files' || extensionOf(doc) === filter), [documents, filter])
  const visibleDocuments = loadedOrg === selectedOrganizationId ? filtered : []
  const refresh = () => root && void load(selectedOrganizationId!, query)
  const closeDetail = () => { setSelected(null); setContent(null); setGrants([]); setGrantMember('') }
  const selectedOwnerIsCurrentUser = Boolean(selected && members.some((member) => member.membership_id === selected.owner_membership_id && member.is_current_user))

  useEffect(() => {
    if (!selected || !root) return
    let cancelled = false
    setContentLoading(true); setContent(null)
    void Promise.all([
      apiRef.current<DocumentBody>('GET', `${root}/documents/${encodeURIComponent(selected.id)}/content`).catch(() => null),
      apiRef.current<DocumentGrant[]>('GET', `${root}/documents/${encodeURIComponent(selected.id)}/grants`).catch(() => []),
    ]).then(([body, currentGrants]) => { if (!cancelled) { setContent(body?.content ?? null); setGrants(currentGrants) } })
      .finally(() => { if (!cancelled) setContentLoading(false) })
    return () => { cancelled = true }
  }, [selected?.id, root])

  const onUpload = async (event: FormEvent) => {
    event.preventDefault(); if (!root || !uploadFile) return
    setUploading(true); setUploadError(null)
    try {
      const form = new FormData(); form.append('file', uploadFile)
      if (description.trim()) form.append('description', description.trim())
      await uploadRef.current<DocumentRecord>(`${root}/documents/upload`, form)
      setUploadOpen(false); setUploadFile(null); setDescription(''); refresh()
    } catch (cause) { setUploadError(cause instanceof Error ? cause.message : 'Upload failed. Please try again.') }
    finally { setUploading(false) }
  }

  const download = async (doc: DocumentRecord) => {
    if (!root) return
    try {
      const blob = await blobRef.current(`${root}/documents/${encodeURIComponent(doc.id)}/download`)
      const href = URL.createObjectURL(blob); const link = document.createElement('a')
      link.href = href; link.download = doc.original_filename ?? `${doc.title}${extensionOf(doc)}`; link.click(); URL.revokeObjectURL(href)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Download failed.') }
  }

  const deleteSelected = async () => {
    if (!root || !selected || !window.confirm(`Delete “${selected.title}”?`)) return
    setDeleting(true)
    try { await apiRef.current('DELETE', `${root}/documents/${encodeURIComponent(selected.id)}`); closeDetail(); refresh() }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Document could not be deleted.') }
    finally { setDeleting(false) }
  }

  const addGrant = async () => {
    if (!root || !selected || !grantMember) return
    setGrantBusy(true)
    try {
      await apiRef.current('POST', `${root}/documents/${encodeURIComponent(selected.id)}/grants`, {
        organization_membership_id: grantMember, permissions: [grantPermission],
      })
      setGrants(await apiRef.current<DocumentGrant[]>('GET', `${root}/documents/${encodeURIComponent(selected.id)}/grants`))
      setGrantMember('')
      await apiRef.current('POST', `${root}/documents/${encodeURIComponent(selected.id)}/index`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Permission could not be granted.') }
    finally { setGrantBusy(false) }
  }

  const revokeGrant = async (grantId: string) => {
    if (!root || !selected) return
    setGrantBusy(true)
    try {
      await apiRef.current('DELETE', `${root}/documents/${encodeURIComponent(selected.id)}/grants/${encodeURIComponent(grantId)}`)
      setGrants((rows) => rows.filter((grant) => grant.id !== grantId))
      await apiRef.current('POST', `${root}/documents/${encodeURIComponent(selected.id)}/index`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Permission could not be revoked.') }
    finally { setGrantBusy(false) }
  }

  const retryIndexing = async () => {
    if (!root || !selected) return
    try {
      await apiRef.current('POST', `${root}/documents/${encodeURIComponent(selected.id)}/index`)
      const updated = await apiRef.current<DocumentRecord>('GET', `${root}/documents/${encodeURIComponent(selected.id)}`)
      setSelected(updated); setDocuments((rows) => rows.map((row) => row.id === updated.id ? updated : row))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Indexing could not be retried.') }
  }

  const formatDate = (date: string) => new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(date))
  const fileIcon = (doc: DocumentRecord, size = 17) => extensionOf(doc) === '.pdf' ? <FileText size={size} /> : extensionOf(doc) === '.docx' ? <FileSpreadsheet size={size} /> : <FileText size={size} />

  return <div className="animate-fade-in">
    <PageHeading title="Documents" description="Everything your team can access, organized and easy to find." action={<Button onClick={() => { setUploadError(null); setUploadOpen(true) }} disabled={!selectedOrganizationId}><Upload size={15} /> Upload document</Button>} />
    <div className="mb-5 rounded-2xl border border-indigo-100 bg-gradient-to-r from-white via-white to-indigo-50/80 p-4 sm:p-5"><div className="flex flex-col gap-3 sm:flex-row sm:items-center"><div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600"><FolderOpen size={18} /></div><div className="flex-1"><p className="text-xs font-semibold text-slate-800">Workspace library</p><p className="mt-0.5 text-[10px] text-slate-400">Documents shared with your membership · {loadedOrg === selectedOrganizationId ? documents.length : '—'} files</p></div><Badge variant="neutral">PDF · DOCX · TXT</Badge></div></div>
    {error && <div role="alert" className="mb-4 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">{error}<button aria-label="Dismiss error" onClick={() => setError(null)}><X size={15} /></button></div>}
    <Card className="overflow-hidden"><div className="flex flex-col justify-between gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center"><div className="relative w-full sm:max-w-xs"><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search documents..." className="h-9 pl-9 text-xs" /></div><div className="flex items-center justify-between gap-3 sm:justify-end"><div className="flex gap-1">{['All files', '.pdf', '.docx', '.txt'].map((item) => <button key={item} onClick={() => setFilter(item)} className={`rounded-lg px-2.5 py-2 text-[10px] font-semibold transition ${filter === item ? 'bg-indigo-50 text-indigo-700' : 'text-slate-500 hover:bg-slate-50'}`}>{item === 'All files' ? item : item.slice(1).toUpperCase()}</button>)}</div><div className="flex rounded-lg border border-slate-200 p-0.5"><button onClick={() => setView('list')} aria-label="List view" className={`rounded-md p-1.5 ${view === 'list' ? 'bg-slate-100 text-slate-700' : 'text-slate-400'}`}><List size={14} /></button><button onClick={() => setView('grid')} aria-label="Grid view" className={`rounded-md p-1.5 ${view === 'grid' ? 'bg-slate-100 text-slate-700' : 'text-slate-400'}`}><LayoutGrid size={14} /></button></div></div></div>
      {loading && <div className="flex items-center justify-center gap-2 py-16 text-xs text-slate-500"><LoaderCircle className="animate-spin" size={16} /> Loading documents…</div>}
      {!loading && !error && view === 'list' && visibleDocuments.length > 0 && <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-left"><thead className="bg-slate-50/80 text-[9px] font-bold uppercase tracking-[0.13em] text-slate-400"><tr><th className="px-5 py-3">Name</th><th className="px-4 py-3">Uploaded by</th><th className="px-4 py-3">Uploaded</th><th className="px-4 py-3">Size</th><th className="px-4 py-3">Processing</th></tr></thead><tbody>{visibleDocuments.map((doc) => { const owner = memberById.get(doc.owner_membership_id); return <tr key={doc.id} className="border-t border-slate-100 transition hover:bg-slate-50/70"><td className="px-5 py-3.5"><button onClick={() => setSelected(doc)} className="flex items-center gap-3 text-left"><span className={`flex h-9 w-9 items-center justify-center rounded-lg ${tone[extensionOf(doc)]}`}>{fileIcon(doc)}</span><span className="text-xs font-semibold text-slate-700">{doc.original_filename ?? doc.title}</span></button></td><td className="px-4 py-3.5"><div className="flex items-center gap-2"><Avatar initials={initials(owner?.user_name ?? 'Unknown')} color="violet" size="xs" /><span className="text-[11px] text-slate-600">{owner?.user_name ?? 'Former member'}</span></div></td><td className="px-4 py-3.5 text-[11px] text-slate-500">{formatDate(doc.created_at)}</td><td className="px-4 py-3.5 text-[11px] text-slate-500">{formatSize(doc.file_size_bytes)}</td><td className="px-4 py-3.5"><Badge variant={doc.processing_status === 'ready' ? 'success' : doc.processing_status === 'failed' ? 'danger' : 'warning'}>{doc.processing_status}</Badge></td></tr> })}</tbody></table></div>}
      {!loading && !error && view === 'grid' && visibleDocuments.length > 0 && <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">{visibleDocuments.map((doc) => { const owner = memberById.get(doc.owner_membership_id); return <button key={doc.id} onClick={() => setSelected(doc)} className="rounded-xl border border-slate-100 p-4 text-left transition hover:border-indigo-200 hover:shadow-sm"><div className="flex items-start justify-between"><span className={`flex h-10 w-10 items-center justify-center rounded-xl ${tone[extensionOf(doc)]}`}>{fileIcon(doc, 19)}</span><Badge variant={doc.processing_status === 'ready' ? 'success' : doc.processing_status === 'failed' ? 'danger' : 'warning'}>{doc.processing_status}</Badge></div><p className="mt-4 line-clamp-2 text-xs font-semibold leading-5 text-slate-800">{doc.original_filename ?? doc.title}</p><div className="mt-4 flex items-center gap-2 border-t border-slate-100 pt-3"><Avatar initials={initials(owner?.user_name ?? '')} color="violet" size="xs" /><span className="text-[10px] text-slate-500">{owner?.user_name ?? 'Former member'}</span><span className="ml-auto text-[10px] text-slate-400">{formatSize(doc.file_size_bytes)}</span></div></button> })}</div>}
      {!loading && !error && visibleDocuments.length === 0 && <div className="py-14 text-center"><Search className="mx-auto text-slate-300" size={27} /><p className="mt-3 text-sm font-semibold text-slate-700">No documents found</p><p className="mt-1 text-xs text-slate-400">Upload a document or change your search.</p></div>}
      <div className="border-t border-slate-100 px-5 py-3 text-[10px] text-slate-400">{loading ? 'Loading…' : `${visibleDocuments.length} documents in this view`}</div>
    </Card>

    <Modal open={uploadOpen} onClose={() => !uploading && setUploadOpen(false)} title="Upload document" description="Add a PDF, DOCX or plain text file to this organization." size="lg"><form onSubmit={onUpload} className="space-y-4"><label className="block text-xs font-medium text-slate-700">File<input required type="file" accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain" onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)} className="mt-2 block w-full rounded-lg border border-slate-200 p-2 text-xs" disabled={uploading} /></label>{uploadFile && <p className="text-[11px] text-slate-500">{uploadFile.name} · {formatSize(uploadFile.size)}</p>}<label className="block text-xs font-medium text-slate-700">Description <span className="text-slate-400">(optional)</span><textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} rows={3} className="mt-2 w-full rounded-lg border border-slate-200 p-3 text-xs outline-none focus:border-indigo-400" /></label>{uploadError && <p role="alert" className="text-xs text-rose-600">{uploadError}</p>}<div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setUploadOpen(false)} disabled={uploading}>Cancel</Button><Button type="submit" disabled={!uploadFile || uploading}>{uploading ? <><LoaderCircle className="animate-spin" size={15} /> Uploading and indexing…</> : <><Upload size={15} /> Upload file</>}</Button></div></form></Modal>

    <Modal open={!!selected} onClose={closeDetail} title={selected?.original_filename ?? selected?.title ?? 'Document'} description={selected?.description ?? undefined} size="lg">{selected && <div className="space-y-5"><div className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-50 p-4"><span className={`flex h-11 w-11 items-center justify-center rounded-xl ${tone[extensionOf(selected)]}`}>{fileIcon(selected, 20)}</span><div><p className="text-xs font-semibold text-slate-800">{formatSize(selected.file_size_bytes)} · {selected.processing_status}</p><p className="mt-1 text-[10px] text-slate-400">Uploaded {formatDate(selected.created_at)}</p></div><Button variant="outline" size="sm" className="ml-auto" onClick={() => void download(selected)} disabled={!selected.has_original_file}><Download size={14} /> Download</Button></div>
      {(selected.processing_status === 'failed' || selected.processing_status === 'uploaded') && <div className="flex items-center justify-between rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800">{selected.processing_status === 'failed' ? 'Processing failed. The file is still stored.' : 'This document has not been indexed yet.'}<Button size="sm" variant="outline" onClick={() => void retryIndexing()}>{selected.processing_status === 'failed' ? 'Retry indexing' : 'Index document'}</Button></div>}
      <section><h3 className="mb-2 text-xs font-semibold text-slate-700">Extracted content</h3><div className="max-h-56 overflow-auto whitespace-pre-wrap rounded-xl border border-slate-100 bg-white p-4 text-xs leading-6 text-slate-600">{contentLoading ? <span className="flex items-center gap-2"><LoaderCircle className="animate-spin" size={14} /> Loading preview…</span> : content ?? 'Content preview is unavailable.'}</div></section>
      <section className="border-t border-slate-100 pt-4"><h3 className="text-xs font-semibold text-slate-700">Document access</h3><p className="mt-1 text-[10px] text-slate-400">Only the document owner can manage explicit grants. Organization and resource permissions remain enforced by the server.</p>{selectedOwnerIsCurrentUser ? <><div className="mt-3 flex flex-col gap-2 sm:flex-row"><select value={grantMember} onChange={(e) => setGrantMember(e.target.value)} className="h-9 min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-3 text-xs"><option value="">Choose an active employee…</option>{members.filter((member) => member.membership_id !== selected.owner_membership_id).map((member) => <option key={member.membership_id} value={member.membership_id}>{member.user_name} · {member.role}</option>)}</select><select value={grantPermission} onChange={(e) => setGrantPermission(e.target.value as typeof grantPermission)} className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs"><option value="documents.read">Read</option><option value="documents.write">Read and edit</option></select><Button size="sm" onClick={() => void addGrant()} disabled={!grantMember || grantBusy}>{grantBusy ? <LoaderCircle className="animate-spin" size={14} /> : 'Grant access'}</Button></div><div className="mt-3 space-y-2">{grants.map((grant) => { const member = grant.organization_membership_id ? memberById.get(grant.organization_membership_id) : null; return <div key={grant.id} className="flex items-center gap-2 rounded-lg border border-slate-100 px-3 py-2"><span className="text-[11px] font-medium text-slate-700">{member?.user_name ?? (grant.team_id ? 'Team access' : 'Project access')}</span><Badge variant="neutral">{grant.permissions.includes('documents.write') ? 'Read and edit' : 'Read'}</Badge><Button variant="ghost" size="sm" className="ml-auto text-rose-600" disabled={grantBusy} onClick={() => void revokeGrant(grant.id)}><X size={13} /> Revoke</Button></div> })}</div></> : <p className="mt-3 text-[11px] text-slate-500">You can view document sharing settings only when you own this document.</p>}</section>
      <div className="flex justify-between border-t border-slate-100 pt-4"><Button variant="destructive" size="sm" onClick={() => void deleteSelected()} disabled={deleting}><Trash2 size={14} /> {deleting ? 'Deleting…' : 'Delete document'}</Button><Button variant="outline" onClick={closeDetail}>Close</Button></div>
    </div>}</Modal>
  </div>
}
