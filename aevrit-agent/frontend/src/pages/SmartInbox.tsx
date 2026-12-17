/** Smart Inbox — searchable, paginated, threaded Gmail interface. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type GmailStatus, type GmailMessage } from '../lib/api'
import { Search, Mail, MailOpen, ChevronLeft, Loader2, Circle, Star, Flag } from 'lucide-react'

type Category = 'all' | 'unread' | 'important' | 'recruiter' | 'interview' | 'deadline' | 'professor' | 'newsletter' | 'other'
type ViewMode = 'list' | 'thread'

interface InboxMessage extends GmailMessage {
  labels: string[]
  is_read: boolean
  is_important: boolean
}

export default function SmartInbox() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [messages, setMessages] = useState<InboxMessage[]>([])
  const [loading, setLoading] = useState(false)
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState<Category>('all')
  const [pageToken, setPageToken] = useState<string | null>(null)
  const [hasMore, setHasMore] = useState(true)
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(null)
  const [threadMessages, setThreadMessages] = useState<InboxMessage[]>([])
  const [viewMode, setViewMode] = useState<ViewMode>('list')
  const [err, setErr] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const catQuery: Record<Exclude<Category, 'all'>, string> = {
    unread: 'is:unread',
    important: 'is:important',
    recruiter: 'category:recruiter',
    interview: 'category:interview',
    deadline: 'category:deadline',
    professor: 'category:professor',
    newsletter: 'category:newsletter',
    other: 'category:other',
  }

  const loadInbox = useCallback(async (reset = false) => {
    if (!gmail?.connected) return
    setLoading(true)
    setErr(null)
    try {
      const catQ = category === 'all' ? '' : catQuery[category]
      const fullQuery = [query, catQ].filter(Boolean).join(' ')
      const token = reset ? null : pageToken
      const res = await api.get<{ messages: GmailMessage[]; next_page_token: string | null }>(
        `/gmail/messages?query=${encodeURIComponent(fullQuery)}&max_results=30${token ? `&page_token=${token}` : ''}`
      )
      // Enrich with label info
      const enriched: InboxMessage[] = res.messages.map(m => ({
        ...m,
        labels: m.labels || [],
        is_read: !(m.labels || []).includes('UNREAD'),
        is_important: (m.labels || []).includes('IMPORTANT'),
      }))
      if (reset) {
        setMessages(enriched)
        setPageToken(res.next_page_token)
      } else {
        setMessages(prev => [...prev, ...enriched])
        setPageToken(res.next_page_token)
      }
      setHasMore(!!res.next_page_token)
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [gmail?.connected, query, category, pageToken])

  const loadThread = useCallback(async (threadId: string) => {
    setSelectedThreadId(threadId)
    setViewMode('thread')
    try {
      const res = await api.get<{ messages: GmailMessage[] }>(`/gmail/threads/${threadId}`)
      setThreadMessages(res.messages.map(m => ({
        ...m,
        labels: m.labels || [],
        is_read: !(m.labels || []).includes('UNREAD'),
        is_important: (m.labels || []).includes('IMPORTANT'),
      })))
    } catch { /* */ }
  }, [])

  const backToList = useCallback(() => {
    setSelectedThreadId(null)
    setViewMode('list')
  }, [])

  useEffect(() => {
    api.get<GmailStatus>('/gmail/auth/status').then(setGmail).catch(() => setGmail({ connected: false }))
  }, [])

  useEffect(() => { if (gmail?.connected) { loadInbox(true) } }, [gmail?.connected])
  useEffect(() => { if (gmail?.connected) { loadInbox(true) } }, [query, category])

  if (!gmail?.connected) {
    return (
      <div>
        <h2 className="text-2xl font-semibold mb-1">Smart Inbox</h2>
        <p className="text-sm text-slate-500 mb-6">Gmail is not connected yet.</p>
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
        {err && <div className="mt-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      </div>
    )
  }

  const renderMessageRow = (m: InboxMessage, idx: number, inThread = false) => {
    const isSelected = selectedThreadId === m.thread_id && !inThread
    const cat = m.labels.find(l => l !== 'UNREAD' && l !== 'IMPORTANT' && !l.startsWith('CATEGORY_')) || 'other'
    return (
      <div
        key={idx}
        onClick={() => !inThread && m.thread_id && loadThread(m.thread_id)}
        className={`group cursor-pointer rounded-lg border p-3 transition-colors ${
          isSelected ? 'border-indigo-500/50 bg-indigo-500/10' : 'border-white/10 hover:border-white/20 hover:bg-white/5'
        }`}
      >
        <div className="flex items-start gap-3">
          <div className="flex flex-col items-center gap-1 shrink-0">
            <Circle size={8} className={m.is_read ? 'text-slate-600' : 'text-emerald-400'} />
            {m.is_important && <Star size={12} className="text-amber-400" />}
            {m.labels.includes('FLAGGED') && <Flag size={12} className="text-orange-400" />}
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 text-sm">
              <span className="font-medium text-slate-100 truncate block">{m.subject || '(no subject)'}</span>
              <span className="text-xs px-1.5 py-0.5 rounded bg-white/5 text-slate-400 whitespace-nowrap">{cat}</span>
            </div>
            <div className="flex items-center gap-2 text-xs text-slate-500 mt-0.5">
              <span className="truncate block">{m.from_addr}</span>
              <span>·</span>
              <time>{m.date ? new Date(m.date).toLocaleString() : 'unknown'}</time>
            </div>
            {m.snippet && <div className="text-xs text-slate-500 line-clamp-1 mt-1">{m.snippet}</div>}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] gap-4">
      {/* Toolbar */}
      <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
        <div>
          <h2 className="text-2xl font-semibold">Smart Inbox</h2>
          <p className="text-sm text-slate-500">Connected as {gmail.email} — {gmail.messages_total?.toLocaleString()} messages</p>
        </div>
        <div className="flex flex-wrap gap-2 w-full sm:w-auto">
          <div className="relative flex-1 sm:w-64 max-w-xs">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" size={16} />
            <input
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder="Search messages…"
              className="w-full rounded-lg bg-white/5 border border-white/10 pl-10 pr-3 py-2 text-sm outline-none focus:border-indigo-400"
            />
          </div>
          <div className="flex items-center gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
            {(['all', 'unread', 'important', 'recruiter', 'interview', 'deadline', 'professor', 'newsletter', 'other'] as Category[]).map(c => (
              <button
                key={c}
                onClick={() => setCategory(c)}
                className={`text-xs px-2.5 py-1.5 rounded-md transition ${category === c ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}
              >
                {c.charAt(0).toUpperCase() + c.slice(1)}
              </button>
            ))}
          </div>
          <div className="flex gap-1">
            <button onClick={() => setViewMode('list')} disabled={viewMode === 'list' || selectedThreadId != null}
              className={`rounded-lg px-3 py-2 text-sm ${viewMode === 'list' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
              <Mail size={16} />
            </button>
            <button onClick={() => setViewMode('thread')} disabled={viewMode === 'thread' || !selectedThreadId}
              className={`rounded-lg px-3 py-2 text-sm ${viewMode === 'thread' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
              <MailOpen size={16} />
            </button>
          </div>
        </div>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      {/* Content */}
      <div className="flex-1 overflow-hidden rounded-xl border border-white/10 bg-[#0d1220]">
        {viewMode === 'list' && (
          <div className="flex-1 overflow-y-auto p-4 space-y-2">
            {loading && messages.length === 0 && (
              <div className="flex items-center justify-center h-64">
                <Loader2 size={24} className="animate-spin text-indigo-400" />
              </div>
            )}
            {messages.length === 0 && !loading && (
              <div className="flex flex-col items-center justify-center h-64 text-center text-slate-500">
                <Mail size={36} className="mb-3 text-slate-600" />
                <p>No messages match your filters.</p>
              </div>
            )}
            {messages.map((m, i) => renderMessageRow(m, i))}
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
            <div ref={bottomRef} />
          </div>
        )}

        {viewMode === 'thread' && selectedThreadId && (
          <div className="flex flex-col h-full">
            <div className="flex items-center justify-between p-4 border-b border-white/10">
              <button onClick={backToList} className="flex items-center gap-2 text-sm text-slate-400 hover:text-slate-200">
                <ChevronLeft size={16} /> Back to inbox
              </button>
              <span className="text-sm text-slate-500">{threadMessages.length} message{threadMessages.length !== 1 ? 's' : ''} in thread</span>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {threadMessages.map((m, i) => renderMessageRow(m, i, true))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}