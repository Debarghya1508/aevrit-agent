/** Smart Inbox — searchable, paginated, threaded Gmail interface with deadlines, reply prep & local drafts. */
import { useCallback, useEffect, useState } from 'react'
import { api, type GmailMessage, type GmailStatus, type LocalDraft } from '../lib/api'
import { Banner, Button, EmptyState, LoadingState, PageHeader, Panel, StatusBadge, inputClass } from '../components/ui'
import {
  CalendarClock,
  CheckCircle2,
  ChevronLeft,
  Circle,
  ExternalLink,
  FileText,
  Flag,
  Loader2,
  Mail,
  Paperclip,
  RefreshCw,
  Reply,
  Save,
  Search,
  Star,
  Trash2,
  UploadCloud,
} from 'lucide-react'

type Category =
  | 'all'
  | 'unread'
  | 'important'
  | 'recruiter'
  | 'interview'
  | 'deadline'
  | 'professor'
  | 'newsletter'
  | 'other'
type PanelTab = 'inbox' | 'deadlines' | 'drafts'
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
  'recruiter',
  'interview',
  'deadline',
  'professor',
  'newsletter',
  'other',
])

const CATEGORY_TONES: Record<string, 'indigo' | 'ok' | 'warn' | 'accent' | 'neutral'> = {
  recruiter: 'indigo',
  interview: 'ok',
  deadline: 'warn',
  professor: 'accent',
  newsletter: 'neutral',
  other: 'neutral',
}

function formatDate(d: string | null | undefined): string {
  if (!d) return 'unknown'
  const dt = new Date(d)
  return Number.isNaN(dt.getTime()) ? d : dt.toLocaleString()
}

export default function SmartInbox() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [statusLoading, setStatusLoading] = useState(true)
  const [panel, setPanel] = useState<PanelTab>('inbox')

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
  const [partialNotice, setPartialNotice] = useState<string | null>(null)

  const enrich = (list: GmailMessage[]): InboxMessage[] =>
    list.map((m) => ({
      ...m,
      labels: m.labels || [],
      is_read: !(m.labels || []).includes('UNREAD'),
      is_important: (m.labels || []).includes('IMPORTANT'),
    }))

  const serverScope = category === 'unread' ? 'unread' : category === 'important' ? 'important' : 'all'

  const loadInbox = useCallback(
    async (reset = false) => {
      if (!gmail?.connected) return
      setLoading(true)
      setErr(null)
      setPartialNotice(null)
      try {
        const serverFilter =
          serverScope === 'unread' ? 'is:unread' : serverScope === 'important' ? 'is:important' : ''
        const fullQuery = [debouncedQuery.trim(), serverFilter].filter(Boolean).join(' ')
        const token = reset ? null : pageToken
        const res = await api.get<{ messages: GmailMessage[]; next_page_token: string | null; partial?: boolean; failed_count?: number }>(
          `/gmail/messages?query=${encodeURIComponent(fullQuery)}&max_results=30${token ? `&page_token=${encodeURIComponent(token)}` : ''}`
        )
        const enriched = enrich(res.messages)
        if (res.partial) setPartialNotice(`Some messages could not be loaded (${res.failed_count ?? 'unknown'}). Showing available results; refresh to retry.`)
        if (reset) {
          setMessages(enriched)
        } else {
          setMessages((prev) => [...prev, ...enriched])
        }
        setPageToken(res.next_page_token)
        setHasMore(!!res.next_page_token)
      } catch (e) {
        setErr(e instanceof Error ? e.message : String(e))
      } finally {
        setLoading(false)
      }
    },
    [gmail?.connected, debouncedQuery, serverScope, pageToken]
  )

  const loadDrafts = useCallback(async () => {
    setDraftsLoading(true)
    try {
      const r = await api.get<{ drafts: LocalDraft[] }>('/drafts/local')
      setDrafts(r.drafts)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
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
      setErr(e instanceof Error ? e.message : String(e))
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
      setErr(e instanceof Error ? e.message : String(e))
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
      setErr(e instanceof Error ? e.message : String(e))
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
      setNotice(`Saved Local Draft #${saved.id} in AEVRIT SQLite (private, not pushed to Gmail).`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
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
      setNotice(`Updated Local Draft #${id} in SQLite.`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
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
          ? `Draft #${id} is already in Gmail Drafts (${res.draft_id}).`
          : `Saved Draft #${id} to Gmail Drafts (${res.draft_id}). Still not sent.`
      )
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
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
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  useEffect(() => {
    setStatusLoading(true)
    api
      .get<GmailStatus>('/gmail/auth/status')
      .then(setGmail)
      .catch(() => setGmail({ connected: false }))
      .finally(() => setStatusLoading(false))
    void loadDrafts()
  }, [loadDrafts])

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(query), 350)
    return () => clearTimeout(t)
  }, [query])

  useEffect(() => {
    if (gmail?.connected) {
      void loadInbox(true)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gmail?.connected, debouncedQuery, serverScope])

  useEffect(() => {
    if (panel === 'deadlines' && gmail?.connected && !deadlinesLoaded && !deadlinesLoading) {
      void loadDeadlines()
    }
  }, [panel, gmail?.connected, deadlinesLoaded, deadlinesLoading, loadDeadlines])

  const visibleMessages = LOCAL_CATEGORIES.has(category)
    ? messages.filter((m) => (m.category || 'other') === category)
    : messages

  const renderDraftsPanel = () => (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Local Drafts (SQLite)</h2>
          <p className="text-xs text-slate-400">
            Stored privately on your device until you explicitly push one to Gmail Drafts. Nothing is auto-sent.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void loadDrafts()} loading={draftsLoading}>
          <RefreshCw size={13} />
          Refresh
        </Button>
      </div>

      {drafts.length === 0 ? (
        <EmptyState
          icon={<FileText size={24} />}
          title="No local drafts saved"
          description="Open any email thread and click Prepare Reply to draft a response locally."
        />
      ) : (
        <div className="space-y-3">
          {drafts.map((d) => {
            const isEditing = editingDraftId === d.id
            return (
              <Panel key={d.id} className="p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono-tech text-xs text-slate-400">Draft #{d.id}</span>
                    {d.is_gmail_draft ? (
                      <StatusBadge tone="ok" dot>
                        Synced to Gmail Drafts
                      </StatusBadge>
                    ) : (
                      <StatusBadge tone="accent" dot>
                        Local only (SQLite)
                      </StatusBadge>
                    )}
                    {d.updated_at && (
                      <span className="text-xs text-slate-500 tabular-nums">
                        {formatDate(d.updated_at)}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {!isEditing && (
                      <Button variant="secondary" size="sm" onClick={() => startEditDraft(d)}>
                        Edit
                      </Button>
                    )}
                    {gmail?.connected && (
                      <Button
                        variant={d.is_gmail_draft ? 'secondary' : 'primary'}
                        size="sm"
                        onClick={() => void handlePushToGmail(d.id)}
                        loading={pushingId === d.id}
                      >
                        <UploadCloud size={13} />
                        {d.is_gmail_draft ? 'In Gmail Drafts' : 'Push to Gmail Drafts'}
                      </Button>
                    )}
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => void handleDeleteDraft(d.id)}
                      aria-label={`Delete draft ${d.id}`}
                    >
                      <Trash2 size={13} />
                    </Button>
                  </div>
                </div>

                {isEditing ? (
                  <div className="space-y-2.5">
                    <input
                      value={editTo}
                      onChange={(e) => setEditTo(e.target.value)}
                      placeholder="To"
                      aria-label="Draft recipient"
                      className={inputClass}
                    />
                    <input
                      value={editSubject}
                      onChange={(e) => setEditSubject(e.target.value)}
                      placeholder="Subject"
                      aria-label="Draft subject"
                      className={inputClass}
                    />
                    <textarea
                      value={editBody}
                      onChange={(e) => setEditBody(e.target.value)}
                      rows={5}
                      aria-label="Draft body"
                      className={inputClass}
                    />
                    <div className="flex items-center gap-2">
                      <Button variant="primary" size="sm" onClick={() => void handleUpdateDraft(d.id)}>
                        <Save size={13} /> Save Changes
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setEditingDraftId(null)}>
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    <div className="text-sm font-medium text-slate-100">{d.subject}</div>
                    <div className="text-xs text-slate-400">To: {d.to}</div>
                    <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-300">
                      {d.body}
                    </p>
                  </div>
                )}
              </Panel>
            )
          })}
        </div>
      )}
    </div>
  )

  if (statusLoading) {
    return <LoadingState label="Checking Gmail connection…" />
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Smart Inbox"
        subtitle={
          gmail?.connected
            ? `Connected as ${gmail.email}. Search, read threads, extract deadlines, and prepare local drafts.`
            : 'Gmail is not connected yet. Local drafts remain accessible.'
        }
        meta={
          gmail?.connected ? (
            <StatusBadge tone="ok" dot>
              Gmail connected
            </StatusBadge>
          ) : (
            <StatusBadge tone="warn" dot>
              Disconnected
            </StatusBadge>
          )
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-400/15 bg-[#0b1019] p-0.5">
              {(
                [
                  { id: 'inbox', label: 'Inbox', icon: Mail },
                  { id: 'deadlines', label: 'Deadlines', icon: CalendarClock },
                  { id: 'drafts', label: `Local Drafts (${drafts.length})`, icon: FileText },
                ] as const
              ).map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setPanel(id)}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                    panel === id
                      ? 'bg-sky-500/15 text-sky-300'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <Icon size={13} />
                  {label}
                </button>
              ))}
            </div>
            {!gmail?.connected && (
              <Button
                variant="primary"
                size="sm"
                onClick={async () => {
                  try {
                    const r = await api.post<{ authorization_url: string }>('/gmail/auth/start')
                    window.open(r.authorization_url, '_blank')
                  } catch (e) {
                    setErr(e instanceof Error ? e.message : String(e))
                  }
                }}
              >
                Connect Gmail
              </Button>
            )}
          </div>
        }
      />

      {err && (
        <Banner tone="error" onDismiss={() => setErr(null)}>
          {err}
        </Banner>
      )}
      {partialNotice && <Banner tone="warn" onDismiss={() => setPartialNotice(null)}>{partialNotice}</Banner>}
      {notice && (
        <Banner tone="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      )}

      {panel === 'drafts' && renderDraftsPanel()}

      {panel === 'deadlines' && (
        <div className="space-y-4">
          {!gmail?.connected ? (
            <EmptyState
              icon={<CalendarClock size={24} />}
              title="Connect Gmail to scan for deadlines"
              description="Deadline extraction reads recent messages locally once Gmail is connected."
            />
          ) : deadlinesLoading ? (
            <LoadingState label="Scanning recent emails for deadlines…" />
          ) : deadlines.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 size={24} />}
              title="No upcoming deadlines found"
              description="No deadline keywords or due dates were detected in recent messages."
            />
          ) : (
            <div className="space-y-2.5">
              {deadlines.map((dl, idx) => (
                <Panel key={`${dl.message_id}-${idx}`} className="p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-slate-100">
                          {dl.subject || '(No subject)'}
                        </span>
                        {dl.keyword && <StatusBadge tone="warn">{dl.keyword}</StatusBadge>}
                      </div>
                      <div className="mt-0.5 text-xs text-slate-400">
                        {dl.from} · {formatDate(dl.date)}
                      </div>
                      <p className="mt-2 text-sm text-slate-300 leading-relaxed">{dl.context}</p>
                    </div>
                    {dl.thread_id && (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => void loadThread(dl.thread_id!)}
                      >
                        Open thread <ExternalLink size={12} />
                      </Button>
                    )}
                  </div>
                </Panel>
              ))}
            </div>
          )}
        </div>
      )}

      {panel === 'inbox' && (
        <>
          {!gmail?.connected ? (
            <EmptyState
              icon={<Mail size={28} />}
              title="Gmail is not connected"
              description="Connect your Google account to search messages, inspect threads, and prepare replies. You can still view and edit saved Local Drafts."
              action={
                <Button variant="secondary" size="sm" onClick={() => setPanel('drafts')}>
                  Open Local Drafts ({drafts.length})
                </Button>
              }
            />
          ) : viewMode === 'thread' && selectedThreadId ? (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <Button variant="secondary" size="sm" onClick={backToList}>
                  <ChevronLeft size={14} /> Back to Inbox
                </Button>
                <span className="font-mono-tech text-xs text-slate-500">Thread {selectedThreadId}</span>
              </div>

              {threadLoading ? (
                <LoadingState label="Loading thread messages…" />
              ) : (
                <div className="space-y-4">
                  {threadMessages.map((m) => (
                    <Panel key={m.id} className="p-5">
                      <div className="mb-3 flex flex-wrap items-start justify-between gap-3 border-b border-slate-400/10 pb-3">
                        <div className="min-w-0">
                          <h3 className="text-base font-semibold text-slate-100">
                            {m.subject || '(No subject)'}
                          </h3>
                          <div className="mt-1 text-xs text-slate-400">
                            <span className="font-medium text-slate-300">{m.from_addr}</span>
                            {m.to && <span> → {m.to}</span>}
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="text-xs text-slate-500 tabular-nums">
                            {formatDate(m.date)}
                          </span>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => void handlePrepareReply(m.id)}
                            loading={replyLoadingId === m.id}
                          >
                            <Reply size={13} /> Prepare Reply
                          </Button>
                        </div>
                      </div>

                      <div className="whitespace-pre-wrap text-[15px] leading-[1.7] text-slate-200 break-words">
                        {m.body || m.snippet || '(Empty message body)'}
                      </div>

                      {m.attachments && m.attachments.length > 0 && (
                        <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-400/10 pt-3">
                          {m.attachments.map((att) => (
                            <span
                              key={att.attachment_id}
                              className="inline-flex items-center gap-1.5 rounded-md border border-slate-400/15 bg-[#0b1019] px-2.5 py-1 text-xs text-slate-300"
                            >
                              <Paperclip size={12} className="text-slate-400" />
                              {att.filename}
                            </span>
                          ))}
                        </div>
                      )}
                    </Panel>
                  ))}

                  {replyPrep && (
                    <Panel elevated className="p-5">
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-semibold text-slate-100">
                            Prepare Local Reply Draft
                          </h3>
                          <p className="text-xs text-slate-400">
                            Saved locally to SQLite first — never sent automatically.
                          </p>
                        </div>
                        <StatusBadge tone="accent">Local Draft</StatusBadge>
                      </div>
                      <div className="space-y-3">
                        <input
                          value={draftTo}
                          onChange={(e) => setDraftTo(e.target.value)}
                          placeholder="To"
                          aria-label="Reply recipient"
                          className={inputClass}
                        />
                        <input
                          value={draftSubject}
                          onChange={(e) => setDraftSubject(e.target.value)}
                          placeholder="Subject"
                          aria-label="Reply subject"
                          className={inputClass}
                        />
                        <textarea
                          value={draftBody}
                          onChange={(e) => setDraftBody(e.target.value)}
                          rows={6}
                          aria-label="Reply body"
                          className={inputClass}
                        />
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            variant="primary"
                            size="sm"
                            onClick={() => void handleSaveLocalDraft()}
                            loading={savingDraft}
                          >
                            <Save size={13} /> Save Local Draft
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => setReplyPrep(null)}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    </Panel>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-4">
              {/* Search & filter bar — architectural hairline strip */}
              <div className="space-y-3 border-b border-slate-200/8 pb-4">
                <div className="flex flex-col gap-2 sm:flex-row">
                  <div className="relative flex-1">
                    <Search
                      size={15}
                      className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-500"
                    />
                    <input
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder="Search Gmail (e.g., from:recruiter, interview, internship)…"
                      aria-label="Search Gmail messages"
                      className={`${inputClass} pl-9`}
                    />
                  </div>
                  <Button
                    variant="secondary"
                    size="md"
                    onClick={() => void loadInbox(true)}
                    loading={loading}
                  >
                    {!loading && <RefreshCw size={14} />} Refresh
                  </Button>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      'all',
                      'unread',
                      'important',
                      'recruiter',
                      'interview',
                      'deadline',
                      'professor',
                      'newsletter',
                      'other',
                    ] as const
                  ).map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setCategory(cat)}
                      className={`rounded px-2.5 py-1 text-xs font-medium capitalize transition-colors cursor-pointer ${
                        category === cat
                          ? 'bg-[#111722] text-sky-300 border border-sky-400/35'
                          : 'bg-transparent text-slate-400 border border-slate-200/10 hover:text-slate-200'
                      }`}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
              </div>

              {/* Message list */}
              {loading && messages.length === 0 ? (
                <LoadingState label="Loading messages…" />
              ) : visibleMessages.length === 0 ? (
                <EmptyState
                  icon={<Mail size={24} />}
                  title="No matching messages"
                  description="Try clearing your search query or switching category filters."
                />
              ) : (
                <Panel className="overflow-hidden">
                  <ul className="divide-y divide-slate-400/10">
                    {visibleMessages.map((m) => (
                      <li key={m.id}>
                        <button
                          type="button"
                          onClick={() => void loadThread(m.thread_id)}
                          className="flex w-full items-start gap-3 px-4 py-3.5 text-left transition-colors hover:bg-slate-400/5 cursor-pointer"
                        >
                          <div className="mt-1 shrink-0">
                            {!m.is_read ? (
                              <Circle size={9} className="fill-sky-400 text-sky-400" />
                            ) : (
                              <Circle size={9} className="text-slate-600" />
                            )}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-baseline justify-between gap-2">
                              <span
                                className={`truncate text-sm ${
                                  !m.is_read
                                    ? 'font-semibold text-slate-100'
                                    : 'font-medium text-slate-200'
                                }`}
                              >
                                {m.subject || '(No subject)'}
                              </span>
                              <span className="shrink-0 text-xs text-slate-500 tabular-nums">
                                {formatDate(m.date)}
                              </span>
                            </div>
                            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                              <span className="truncate">{m.from_addr || 'Unknown sender'}</span>
                              {m.is_important && (
                                <Star size={11} className="fill-amber-400 text-amber-400 shrink-0" />
                              )}
                              {m.category && (
                                <StatusBadge tone={CATEGORY_TONES[m.category] || 'neutral'}>
                                  {m.category}
                                </StatusBadge>
                              )}
                              {m.has_attachments && (
                                <Flag size={11} className="text-slate-500 shrink-0" />
                              )}
                            </div>
                            {m.snippet && (
                              <p className="mt-1 line-clamp-1 text-xs text-slate-400">{m.snippet}</p>
                            )}
                          </div>
                        </button>
                      </li>
                    ))}
                  </ul>
                  {hasMore && (
                    <div className="border-t border-slate-400/10 p-3 text-center">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => void loadInbox(false)}
                        loading={loading}
                      >
                        {loading ? <Loader2 size={13} className="animate-spin" /> : null}
                        Load more messages
                      </Button>
                    </div>
                  )}
                </Panel>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}
