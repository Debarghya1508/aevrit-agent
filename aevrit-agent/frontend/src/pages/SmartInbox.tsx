/** Smart Inbox — searchable, paginated, threaded Gmail interface with deadlines, reply prep & local drafts. */
import { useCallback, useEffect, useState } from 'react'
import { api, type GmailStatus, type GmailMessage, type LocalDraft } from '../lib/api'
import {
  Search, Mail, ChevronLeft, Loader2, Circle, Star, Flag,
  Reply, Save, Trash2, CalendarClock, FileText, UploadCloud, Paperclip, RefreshCw, CheckCircle2, ExternalLink
} from 'lucide-react'

type Category = 'all' | 'unread' | 'important' | 'recruiter' | 'interview' | 'deadline' | 'professor' | 'newsletter' | 'other'
type Panel = 'inbox' | 'deadlines' | 'drafts'
type ViewMode = 'list' | 'thread'

interface InboxMessage extends GmailMessage {
  labels: string[]
  is_read: boolean
  is_important: boolean
}

interface DeadlineItem {
  message_id: string
  thread_id?: string
  subject: string | null
  from: string | null
  date?: string | null
  keyword?: string
  context: string
}

interface ReplyPrep {
  original_message_id: string
  thread_id: string
  to: string | null
  suggested_subject: string
  suggested_body: string
}

const LOCAL_CATEGORIES = new Set<Category>([
  'recruiter', 'interview', 'deadline', 'professor', 'newsletter', 'other',
])

const CATEGORY_STYLE: Record<string, string> = {
  recruiter: 'bg-indigo-500/20 text-indigo-300 border-indigo-500/30',
  interview: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30',
  deadline: 'bg-amber-500/20 text-amber-300 border-amber-500/30',
  professor: 'bg-purple-500/20 text-purple-300 border-purple-500/30',
  newsletter: 'bg-slate-500/20 text-slate-300 border-slate-500/30',
  other: 'bg-white/5 text-slate-400 border-white/10',
}

function formatDate(d: string | null | undefined): string {
  if (!d) return 'unknown'
  const dt = new Date(d)
  return Number.isNaN(dt.getTime()) ? d : dt.toLocaleString()
}

export default function SmartInbox() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [statusLoading, setStatusLoading] = useState(true)
  const [panel, setPanel] = useState<Panel>('inbox')

  // Inbox state
  const [messages, setMessages] = useState<InboxMessage[]>([])
  const [loading, setLoading] = useState(false)
  const [query, setQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [category, setCategory] = useState<Category>('all')
  const [pageToken, setPageToken] = useState<string | null>(null)
  const [hasMore, setHasMore] = useState(false)

  // Thread & reply editor state
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(null)
  const [threadMessages, setThreadMessages] = useState<InboxMessage[]>([])
  const [threadLoading, setThreadLoading] = useState(false)
  const [viewMode, setViewMode] = useState<ViewMode>('list')
  const [replyPrep, setReplyPrep] = useState<ReplyPrep | null>(null)
  const [replyLoadingId, setReplyLoadingId] = useState<string | null>(null)
  const [draftTo, setDraftTo] = useState('')
  const [draftSubject, setDraftSubject] = useState('')
  const [draftBody, setDraftBody] = useState('')
  const [savingDraft, setSavingDraft] = useState(false)

  // Deadlines state
  const [deadlines, setDeadlines] = useState<DeadlineItem[]>([])
  const [deadlinesLoading, setDeadlinesLoading] = useState(false)
  const [deadlinesLoaded, setDeadlinesLoaded] = useState(false)

  // Local drafts state
  const [drafts, setDrafts] = useState<LocalDraft[]>([])
  const [draftsLoading, setDraftsLoading] = useState(false)
  const [editingDraftId, setEditingDraftId] = useState<number | null>(null)
  const [editTo, setEditTo] = useState('')
  const [editSubject, setEditSubject] = useState('')
  const [editBody, setEditBody] = useState('')
  const [pushingId, setPushingId] = useState<number | null>(null)

  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const enrich = (list: GmailMessage[]): InboxMessage[] =>
    list.map(m => ({
      ...m,
      labels: m.labels || [],
      is_read: !(m.labels || []).includes('UNREAD'),
      is_important: (m.labels || []).includes('IMPORTANT'),
    }))

  const serverScope = category === 'unread' ? 'unread' : category === 'important' ? 'important' : 'all'

  const loadInbox = useCallback(async (reset = false) => {
    if (!gmail?.connected) return
    setLoading(true)
    setErr(null)
    try {
      const serverFilter =
        serverScope === 'unread' ? 'is:unread'
          : serverScope === 'important' ? 'is:important'
            : ''
      const fullQuery = [debouncedQuery.trim(), serverFilter].filter(Boolean).join(' ')
      const token = reset ? null : pageToken
      const res = await api.get<{ messages: GmailMessage[]; next_page_token: string | null }>(
        `/gmail/messages?query=${encodeURIComponent(fullQuery)}&max_results=30${token ? `&page_token=${encodeURIComponent(token)}` : ''}`
      )
      const enriched = enrich(res.messages)
      if (reset) {
        setMessages(enriched)
      } else {
        setMessages(prev => [...prev, ...enriched])
      }
      setPageToken(res.next_page_token)
      setHasMore(!!res.next_page_token)
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [gmail?.connected, debouncedQuery, serverScope, pageToken])

  const loadDrafts = useCallback(async () => {
    setDraftsLoading(true)
    try {
      const r = await api.get<{ drafts: LocalDraft[] }>('/drafts/local')
      setDrafts(r.drafts)
    } catch (e) {
      setErr(String(e))
    } finally {
      setDraftsLoading(false)
    }
  }, [])

  const loadDeadlines = useCallback(async () => {
    if (!gmail?.connected) return
    setDeadlinesLoading(true)
    setErr(null)
    try {
      const r = await api.get<{ deadlines: DeadlineItem[] }>('/gmail/deadlines')
      setDeadlines(r.deadlines)
      setDeadlinesLoaded(true)
    } catch (e) {
      setErr(String(e))
    } finally {
      setDeadlinesLoading(false)
    }
  }, [gmail?.connected])

  const loadThread = useCallback(async (threadId: string) => {
    setPanel('inbox')
    setSelectedThreadId(threadId)
    setViewMode('thread')
    setThreadMessages([])
    setReplyPrep(null)
    setThreadLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ messages: GmailMessage[] }>(`/gmail/threads/${threadId}`)
      setThreadMessages(enrich(res.messages))
    } catch (e) {
      setErr(String(e))
    } finally {
      setThreadLoading(false)
    }
  }, [])

  const backToList = useCallback(() => {
    setSelectedThreadId(null)
    setReplyPrep(null)
    setViewMode('list')
  }, [])

  const handlePrepareReply = async (messageId: string) => {
    setReplyLoadingId(messageId)
    setErr(null)
    setNotice(null)
    try {
      const r = await api.post<ReplyPrep>('/gmail/prepare-reply', { message_id: messageId })
      setReplyPrep(r)
      setDraftTo(r.to || '')
      setDraftSubject(r.suggested_subject || '')
      setDraftBody(r.suggested_body || '')
    } catch (e) {
      setErr(String(e))
    } finally {
      setReplyLoadingId(null)
    }
  }

  const handleSaveLocalDraft = async () => {
    if (!replyPrep) return
    setSavingDraft(true)
    setErr(null)
    setNotice(null)
    try {
      const saved = await api.post<LocalDraft>('/drafts/local', {
        to: draftTo,
        subject: draftSubject,
        body: draftBody,
        thread_id: replyPrep.thread_id,
        source_message_id: replyPrep.original_message_id,
      })
      setReplyPrep(null)
      await loadDrafts()
      setNotice(`Saved Local Draft #${saved.id} in AEVRIT SQLite (private, NOT a Gmail draft and NOT sent).`)
    } catch (e) {
      setErr(String(e))
    } finally {
      setSavingDraft(false)
    }
  }

  const startEditDraft = (d: LocalDraft) => {
    setEditingDraftId(d.id)
    setEditTo(d.to)
    setEditSubject(d.subject)
    setEditBody(d.body)
  }

  const handleUpdateDraft = async (id: number) => {
    setErr(null)
    setNotice(null)
    try {
      await api.patch(`/drafts/local/${id}`, {
        to: editTo,
        subject: editSubject,
        body: editBody,
      })
      setEditingDraftId(null)
      await loadDrafts()
      setNotice(`Updated Local Draft #${id}. Changes persisted to SQLite.`)
    } catch (e) {
      setErr(String(e))
    }
  }

  const handlePushToGmail = async (id: number) => {
    setPushingId(id)
    setErr(null)
    setNotice(null)
    try {
      const res = await api.post<{ pushed?: boolean; already_pushed?: boolean; draft_id?: string }>(
        `/drafts/local/${id}/push-gmail`
      )
      await loadDrafts()
      setNotice(
        res.already_pushed
          ? `Draft #${id} is already in Gmail Drafts (id: ${res.draft_id}).`
          : `Saved Draft #${id} to Gmail Drafts (id: ${res.draft_id}). Still NOT sent.`
      )
    } catch (e) {
      setErr(String(e))
    } finally {
      setPushingId(null)
    }
  }

  const handleDeleteDraft = async (id: number) => {
    setErr(null)
    try {
      await api.del(`/drafts/local/${id}`)
      if (editingDraftId === id) setEditingDraftId(null)
      await loadDrafts()
    } catch (e) {
      setErr(String(e))
    }
  }

  useEffect(() => {
    setStatusLoading(true)
    api.get<GmailStatus>('/gmail/auth/status')
      .then(setGmail)
      .catch(() => setGmail({ connected: false }))
      .finally(() => setStatusLoading(false))
    loadDrafts()
  }, [loadDrafts])

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(query), 350)
    return () => clearTimeout(t)
  }, [query])

  useEffect(() => {
    if (gmail?.connected) {
      loadInbox(true)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gmail?.connected, debouncedQuery, serverScope])

  useEffect(() => {
    if (panel === 'deadlines' && gmail?.connected && !deadlinesLoaded && !deadlinesLoading) {
      loadDeadlines()
    }
  }, [panel, gmail?.connected, deadlinesLoaded, deadlinesLoading, loadDeadlines])

  if (statusLoading) {
    return (
      <div className="flex items-center justify-center h-64 gap-3 text-slate-400">
        <Loader2 size={20} className="animate-spin text-indigo-400" />
        <span>Checking Gmail connection…</span>
      </div>
    )
  }

  if (!gmail?.connected) {
    return (
      <div>
        <h2 className="text-2xl font-semibold mb-1">Smart Inbox</h2>
        <p className="text-sm text-slate-500 mb-6">Gmail is not connected yet. Local drafts remain accessible below.</p>
        <div className="flex items-center gap-3 mb-6">
          <button
            onClick={async () => {
              try {
                const r = await api.post<{ authorization_url: string }>('/gmail/auth/start')
                window.open(r.authorization_url, '_blank')
              } catch (e) { setErr(String(e)) }
            }}
            className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-sm px-4 py-2"
          >
            Connect Gmail (Google OAuth)
          </button>
          <button
            onClick={() => setPanel('drafts')}
            className="rounded-lg border border-white/15 hover:bg-white/5 text-slate-200 text-sm px-4 py-2"
          >
            View Local Drafts ({drafts.length})
          </button>
        </div>
        {err && <div className="mt-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      </div>
    )
  }

  const displayedMessages = LOCAL_CATEGORIES.has(category)
    ? messages.filter(m => (m.category || 'other') === category)
    : messages

  const renderMessageRow = (m: InboxMessage, idx: number) => {
    const cat = m.category || 'other'
    const catClass = CATEGORY_STYLE[cat] || CATEGORY_STYLE.other
    const userLabels = m.labels.filter(l => !['UNREAD', 'IMPORTANT'].includes(l) && !l.startsWith('CATEGORY_')).slice(0, 3)

    return (
      <div
        key={m.id || idx}
        onClick={() => m.thread_id && loadThread(m.thread_id)}
        className={`group cursor-pointer rounded-lg border p-3 transition-colors ${
          selectedThreadId === m.thread_id
            ? 'border-indigo-500/50 bg-indigo-500/10'
            : 'border-white/10 hover:border-white/20 hover:bg-white/5'
        }`}
      >
        <div className="flex items-start gap-3">
          <div className="flex flex-col items-center gap-1 pt-1 shrink-0">
            <Circle size={8} className={m.is_read ? 'text-slate-600' : 'text-emerald-400 fill-emerald-400'} />
            {m.is_important && <Star size={12} className="text-amber-400 fill-amber-400" />}
            {m.labels.includes('FLAGGED') && <Flag size={12} className="text-orange-400" />}
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 text-sm flex-wrap">
              <span className={`truncate ${m.is_read ? 'font-medium text-slate-200' : 'font-semibold text-white'}`}>
                {m.subject || '(no subject)'}
              </span>
              <span className={`text-[11px] px-1.5 py-0.5 rounded border whitespace-nowrap ${catClass}`}>
                {cat}
              </span>
              {userLabels.map(l => (
                <span key={l} className="text-[10px] px-1.5 py-0.5 rounded bg-white/5 text-slate-400 whitespace-nowrap">
                  {l}
                </span>
              ))}
              {m.has_attachments && <Paperclip size={12} className="text-slate-400 shrink-0" />}
            </div>
            <div className="flex items-center gap-2 text-xs text-slate-400 mt-0.5">
              <span className="truncate">{m.from_addr || '(unknown sender)'}</span>
              <span>·</span>
              <time className="whitespace-nowrap">{formatDate(m.date)}</time>
            </div>
            {m.snippet && <div className="text-xs text-slate-500 line-clamp-1 mt-1">{m.snippet}</div>}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] gap-4">
      {/* Header & Top Panel Switcher */}
      <div className="flex flex-col lg:flex-row gap-3 items-start lg:items-center justify-between">
        <div>
          <h2 className="text-2xl font-semibold">Smart Inbox</h2>
          <p className="text-sm text-slate-500">
            Connected as {gmail.email} — {gmail.messages_total?.toLocaleString()} messages
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
            <button
              onClick={() => setPanel('inbox')}
              className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-md transition ${
                panel === 'inbox' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Mail size={14} /> Inbox
            </button>
            <button
              onClick={() => setPanel('deadlines')}
              className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-md transition ${
                panel === 'deadlines' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <CalendarClock size={14} /> Deadlines {deadlinesLoaded ? `(${deadlines.length})` : ''}
            </button>
            <button
              onClick={() => { setPanel('drafts'); loadDrafts() }}
              className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-md transition ${
                panel === 'drafts' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <FileText size={14} /> Local Drafts ({drafts.length})
            </button>
          </div>
          <button
            onClick={() => {
              if (panel === 'inbox') loadInbox(true)
              else if (panel === 'deadlines') loadDeadlines()
              else loadDrafts()
            }}
            className="flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/5"
            title="Refresh current view"
          >
            <RefreshCw size={13} /> Refresh
          </button>
        </div>
      </div>

      {/* Search & Filters (only when viewing Inbox list) */}
      {panel === 'inbox' && viewMode === 'list' && (
        <div className="flex flex-wrap gap-2 items-center justify-between">
          <div className="relative flex-1 min-w-[240px] max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" size={16} />
            <input
              value={query}
              onChange={e => setQuery(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') setDebouncedQuery(query) }}
              placeholder="Search messages…"
              className="w-full rounded-lg bg-white/5 border border-white/10 pl-10 pr-3 py-2 text-sm outline-none focus:border-indigo-400"
            />
          </div>
          <div className="flex flex-wrap items-center gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
            {(['all', 'unread', 'important', 'recruiter', 'interview', 'deadline', 'professor', 'newsletter', 'other'] as Category[]).map(c => (
              <button
                key={c}
                onClick={() => setCategory(c)}
                className={`text-xs px-2.5 py-1.5 rounded-md transition ${
                  category === c ? 'bg-indigo-500/25 text-indigo-200 font-medium' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {c.charAt(0).toUpperCase() + c.slice(1)}
              </button>
            ))}
          </div>
        </div>
      )}

      {err && (
        <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>
      )}
      {notice && (
        <div className="flex items-center justify-between gap-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="shrink-0" />
            <span>{notice}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={() => setPanel('drafts')}
              className="text-xs underline hover:text-emerald-200"
            >
              Open Local Drafts
            </button>
            <button onClick={() => setNotice(null)} className="text-xs text-slate-400 hover:text-slate-200">
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Main Content Container */}
      <div className="flex-1 overflow-y-auto rounded-xl border border-white/10 bg-[#0d1220]">
        {/* PANEL: INBOX LIST */}
        {panel === 'inbox' && viewMode === 'list' && (
          <div className="p-4 space-y-2">
            {loading && messages.length === 0 && (
              <div className="flex items-center justify-center h-64">
                <Loader2 size={24} className="animate-spin text-indigo-400" />
              </div>
            )}
            {displayedMessages.length === 0 && !loading && (
              <div className="flex flex-col items-center justify-center h-64 text-center text-slate-500">
                <Mail size={36} className="mb-3 text-slate-600" />
                <p>No messages match your filters.</p>
                {LOCAL_CATEGORIES.has(category) && hasMore && (
                  <button
                    onClick={() => loadInbox(false)}
                    className="mt-3 text-xs text-indigo-400 hover:underline"
                  >
                    Load older messages to scan more
                  </button>
                )}
              </div>
            )}
            {displayedMessages.map((m, i) => renderMessageRow(m, i))}
            {hasMore && !loading && (
              <button
                onClick={() => loadInbox(false)}
                className="w-full mt-4 rounded-lg border border-white/10 px-3 py-2 text-sm text-slate-400 hover:bg-white/5"
              >
                Load more ({messages.length} loaded)
              </button>
            )}
            {loading && messages.length > 0 && (
              <div className="flex justify-center py-4">
                <Loader2 size={20} className="animate-spin text-indigo-400" />
              </div>
            )}
          </div>
        )}

        {/* PANEL: INBOX THREAD VIEW + PREPARE REPLY */}
        {panel === 'inbox' && viewMode === 'thread' && selectedThreadId && (
          <div className="flex flex-col h-full">
            <div className="flex items-center justify-between p-4 border-b border-white/10">
              <button onClick={backToList} className="flex items-center gap-2 text-sm text-slate-300 hover:text-white">
                <ChevronLeft size={16} /> Back to inbox
              </button>
              <span className="text-sm text-slate-500">
                {threadMessages.length} message{threadMessages.length !== 1 ? 's' : ''} in thread
              </span>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {threadLoading && (
                <div className="flex items-center justify-center h-48">
                  <Loader2 size={24} className="animate-spin text-indigo-400" />
                </div>
              )}

              {threadMessages.map((m, i) => {
                const cat = m.category || 'other'
                return (
                  <div key={m.id || i} className="rounded-lg border border-white/10 bg-white/[0.02] p-4 space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-base font-semibold text-slate-100">{m.subject || '(no subject)'}</h3>
                          <span className={`text-[11px] px-1.5 py-0.5 rounded border ${CATEGORY_STYLE[cat] || CATEGORY_STYLE.other}`}>
                            {cat}
                          </span>
                        </div>
                        <div className="text-xs text-slate-400 mt-1 space-y-0.5">
                          <div><span className="text-slate-500">From:</span> {m.from_addr || 'unknown'}</div>
                          {m.to && <div><span className="text-slate-500">To:</span> {m.to}</div>}
                          <div><span className="text-slate-500">Date:</span> {formatDate(m.date)}</div>
                        </div>
                      </div>
                      <button
                        onClick={() => handlePrepareReply(m.id)}
                        disabled={replyLoadingId === m.id}
                        className="flex items-center gap-1.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/40 text-indigo-200 text-xs px-3 py-1.5 shrink-0"
                      >
                        {replyLoadingId === m.id ? <Loader2 size={13} className="animate-spin" /> : <Reply size={13} />}
                        Prepare reply
                      </button>
                    </div>

                    {m.attachments && m.attachments.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {m.attachments.map(a => (
                          <span key={a.attachment_id} className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded bg-white/5 border border-white/10 text-slate-300">
                            <Paperclip size={11} /> {a.filename}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="border-t border-white/10 pt-3 text-sm text-slate-200 whitespace-pre-wrap break-words leading-relaxed">
                      {m.body || m.snippet || '(empty message body)'}
                    </div>
                  </div>
                )
              })}

              {/* Prepared Reply Editor (Local Draft creation) */}
              {replyPrep && (
                <div className="rounded-xl border border-indigo-500/40 bg-indigo-950/20 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <h4 className="text-sm font-semibold text-indigo-200">Reply Draft Editor (Local Draft — never auto-sent)</h4>
                      <p className="text-xs text-slate-400">
                        Saving here stores a private Local Draft in AEVRIT SQLite. You can edit it or push to Gmail Drafts later.
                      </p>
                    </div>
                    <button onClick={() => setReplyPrep(null)} className="text-xs text-slate-400 hover:text-slate-200">
                      Cancel
                    </button>
                  </div>

                  <div className="grid gap-2">
                    <label className="text-xs text-slate-400">
                      To
                      <input
                        value={draftTo}
                        onChange={e => setDraftTo(e.target.value)}
                        className="mt-1 w-full rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-sm text-slate-100 outline-none focus:border-indigo-400"
                      />
                    </label>
                    <label className="text-xs text-slate-400">
                      Subject
                      <input
                        value={draftSubject}
                        onChange={e => setDraftSubject(e.target.value)}
                        className="mt-1 w-full rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-sm text-slate-100 outline-none focus:border-indigo-400"
                      />
                    </label>
                    <label className="text-xs text-slate-400">
                      Draft body
                      <textarea
                        rows={7}
                        value={draftBody}
                        onChange={e => setDraftBody(e.target.value)}
                        className="mt-1 w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400 font-mono"
                      />
                    </label>
                  </div>

                  <div className="flex items-center justify-end gap-2">
                    <button
                      onClick={handleSaveLocalDraft}
                      disabled={savingDraft}
                      className="flex items-center gap-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-sm px-4 py-2"
                    >
                      {savingDraft ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
                      Save as Local Draft
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* PANEL: DEADLINES & FOLLOW-UPS WITH SOURCE REFERENCES */}
        {panel === 'deadlines' && (
          <div className="p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <div>
                <h3 className="text-base font-semibold">Extracted Deadlines & Follow-Ups</h3>
                <p className="text-xs text-slate-400">Matched from Gmail messages with direct source thread references.</p>
              </div>
            </div>

            {deadlinesLoading && (
              <div className="flex items-center justify-center h-48">
                <Loader2 size={24} className="animate-spin text-indigo-400" />
              </div>
            )}

            {!deadlinesLoading && deadlines.length === 0 && (
              <div className="flex flex-col items-center justify-center h-48 text-slate-500 text-sm">
                <CalendarClock size={32} className="mb-2 text-slate-600" />
                <p>No deadline phrases detected in recent emails.</p>
              </div>
            )}

            {deadlines.map(d => (
              <div key={d.message_id} className="rounded-lg border border-white/10 bg-white/[0.02] p-3 flex items-start justify-between gap-3">
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-medium text-sm text-slate-100">{d.subject || '(no subject)'}</span>
                    {d.keyword && (
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">
                        {d.keyword}
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-400">
                    From: {d.from || 'unknown'} · {formatDate(d.date)} · ref: <code className="text-slate-500">{d.message_id}</code>
                  </div>
                  <p className="text-xs text-slate-300 bg-white/5 rounded px-2 py-1">{d.context}</p>
                </div>
                {d.thread_id && (
                  <button
                    onClick={() => loadThread(d.thread_id!)}
                    className="flex items-center gap-1 text-xs text-indigo-300 hover:text-indigo-200 border border-indigo-500/30 rounded-lg px-2.5 py-1.5 shrink-0"
                  >
                    <ExternalLink size={12} /> View thread
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {/* PANEL: LOCAL DRAFTS (SQLITE) vs GMAIL DRAFTS */}
        {panel === 'drafts' && (
          <div className="p-4 space-y-3">
            <div className="border-b border-white/10 pb-3">
              <h3 className="text-base font-semibold">Saved Drafts</h3>
              <p className="text-xs text-slate-400">
                <span className="text-amber-300 font-medium">Local Drafts</span> are stored privately in AEVRIT SQLite only.
                Click <span className="text-indigo-300 font-medium">Push to Gmail Draft</span> to sync a copy into your Gmail Drafts folder.
                Real email sending remains disabled.
              </p>
            </div>

            {draftsLoading && drafts.length === 0 && (
              <div className="flex items-center justify-center h-48">
                <Loader2 size={24} className="animate-spin text-indigo-400" />
              </div>
            )}

            {!draftsLoading && drafts.length === 0 && (
              <div className="flex flex-col items-center justify-center h-48 text-slate-500 text-sm">
                <FileText size={32} className="mb-2 text-slate-600" />
                <p>No local drafts yet. Open any email thread and click “Prepare reply” to create one.</p>
              </div>
            )}

            {drafts.map(d => {
              const isEditing = editingDraftId === d.id
              return (
                <div key={d.id} className="rounded-lg border border-white/10 bg-white/[0.02] p-4 space-y-3">
                  <div className="flex items-start justify-between gap-3 flex-wrap">
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold text-sm text-slate-100">{d.subject || '(no subject)'}</span>
                        {d.is_gmail_draft ? (
                          <span className="text-[11px] px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                            Gmail Draft ({d.gmail_draft_id})
                          </span>
                        ) : (
                          <span className="text-[11px] px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">
                            Local Draft (SQLite only)
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400">
                        To: {d.to} · Updated: {formatDate(d.updated_at || d.created_at)}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {!isEditing && (
                        <button
                          onClick={() => startEditDraft(d)}
                          className="text-xs px-2.5 py-1.5 rounded-lg border border-white/15 text-slate-200 hover:bg-white/5"
                        >
                          Edit draft
                        </button>
                      )}
                      {!d.is_gmail_draft && (
                        <button
                          onClick={() => handlePushToGmail(d.id)}
                          disabled={pushingId === d.id}
                          className="flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/40 text-indigo-200"
                        >
                          {pushingId === d.id ? <Loader2 size={12} className="animate-spin" /> : <UploadCloud size={12} />}
                          Push to Gmail Draft
                        </button>
                      )}
                      <button
                        onClick={() => handleDeleteDraft(d.id)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-red-300 hover:bg-red-500/10"
                        title="Delete local draft"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>

                  {isEditing ? (
                    <div className="space-y-2 border-t border-white/10 pt-3">
                      <input
                        value={editTo}
                        onChange={e => setEditTo(e.target.value)}
                        placeholder="To"
                        className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-sm outline-none focus:border-indigo-400"
                      />
                      <input
                        value={editSubject}
                        onChange={e => setEditSubject(e.target.value)}
                        placeholder="Subject"
                        className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-sm outline-none focus:border-indigo-400"
                      />
                      <textarea
                        rows={5}
                        value={editBody}
                        onChange={e => setEditBody(e.target.value)}
                        className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm font-mono outline-none focus:border-indigo-400"
                      />
                      <div className="flex justify-end gap-2">
                        <button
                          onClick={() => setEditingDraftId(null)}
                          className="text-xs px-3 py-1.5 rounded-lg border border-white/10 text-slate-300"
                        >
                          Cancel
                        </button>
                        <button
                          onClick={() => handleUpdateDraft(d.id)}
                          className="flex items-center gap-1 text-xs px-3 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white"
                        >
                          <Save size={12} /> Save changes
                        </button>
                      </div>
                    </div>
                  ) : (
                    <pre className="text-xs text-slate-300 whitespace-pre-wrap break-words bg-white/5 rounded-lg p-3 font-mono">
                      {d.body}
                    </pre>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
