/** Agent Chat — conversational assistant backed by the Hermes runtime. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { Send, Plus, Bot, User, Clock, AlertCircle, Loader2 } from 'lucide-react'

interface Session { id: string; title: string; updated_at: string; last_status?: string | null }
interface Message {
  id: number
  role: 'user' | 'assistant' | 'system'
  content: string
  error?: string | null
  duration_ms?: number | null
  created_at: string
}

export default function AgentChat() {
  const [sessions, setSessions] = useState<Session[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const loadSessions = useCallback(async () => {
    try {
      const res = await api.get<{ sessions: Session[] }>('/agent/sessions')
      setSessions(res.sessions)
      if (res.sessions.length > 0 && !activeId) setActiveId(res.sessions[0].id)
    } catch (e) { setError(String(e)) }
  }, [activeId])

  const loadMessages = useCallback(async (sid: string) => {
    try {
      const res = await api.get<{ messages: Message[] }>(`/agent/sessions/${sid}/messages`)
      setMessages(res.messages)
    } catch (e) { setError(String(e)) }
  }, [])

  useEffect(() => { loadSessions() }, [loadSessions])
  useEffect(() => { if (activeId) loadMessages(activeId) }, [activeId, loadMessages])
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  async function newSession() {
    const s = await api.post<Session>('/agent/sessions', {})
    await loadSessions()
    setActiveId(s.id)
    setMessages([])
  }

  async function send() {
    if (!activeId || !input.trim() || sending) return
    const text = input.trim()
    setInput('')
    setSending(true)
    setError(null)
    // Optimistic user message
    setMessages(m => [...m, {
      id: Date.now(), role: 'user', content: text,
      created_at: new Date().toISOString(),
    }])
    try {
      await api.post(`/agent/sessions/${activeId}/messages`, { message: text, timeout_seconds: 180 })
      await loadMessages(activeId)
      await loadSessions()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      await loadMessages(activeId)
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="flex gap-4 h-[calc(100vh-4rem)]">
      {/* Sessions sidebar */}
      <div className="w-56 shrink-0 flex flex-col gap-2">
        <button
          onClick={newSession}
          className="flex items-center gap-2 rounded-lg bg-indigo-500/15 px-3 py-2 text-sm text-indigo-300 hover:bg-indigo-500/25"
        >
          <Plus size={15} /> New conversation
        </button>
        <div className="flex-1 overflow-y-auto">
          {sessions.map(s => (
            <button
              key={s.id}
              onClick={() => setActiveId(s.id)}
              className={`w-full text-left rounded-lg px-3 py-2 text-xs truncate ${
                activeId === s.id ? 'bg-white/10 text-slate-200' : 'text-slate-400 hover:bg-white/5'
              }`}
            >
              {s.title}
            </button>
          ))}
          {sessions.length === 0 && <p className="text-xs text-slate-500 px-3 py-2">No conversations yet.</p>}
        </div>
      </div>

      {/* Chat area */}
      <div className="flex-1 flex flex-col border border-white/10 rounded-xl bg-[#0d1220]">
        <div className="flex-1 overflow-y-auto p-4 flex flex-col gap-3">
          {messages.length === 0 && !sending && (
            <div className="flex-1 flex flex-col items-center justify-center text-center text-slate-500">
              <Bot size={36} className="mb-3 text-indigo-400/60" />
              <p className="text-sm">Start a conversation with your AEVRIT agent.</p>
              <p className="text-xs mt-1 text-slate-600">Powered by the official Hermes runtime with your Gmail, career and flow tools.</p>
            </div>
          )}
          {messages.map(m => (
            <div key={m.id} className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : ''}`}>
              {m.role !== 'user' && (
                <div className="h-7 w-7 shrink-0 rounded-full bg-indigo-500/20 flex items-center justify-center">
                  <Bot size={15} className="text-indigo-300" />
                </div>
              )}
              <div className={`max-w-[75%] rounded-xl px-3.5 py-2.5 text-sm ${
                m.role === 'user'
                  ? 'bg-indigo-500/20 text-slate-100'
                  : 'bg-white/5 text-slate-200'
              }`}>
                <div className="whitespace-pre-wrap">{m.content || (m.error ? '—' : '…')}</div>
                {m.error && (
                  <div className="mt-1.5 flex items-start gap-1.5 text-rose-300 text-xs">
                    <AlertCircle size={13} className="mt-0.5 shrink-0" />
                    <span>{m.error}</span>
                  </div>
                )}
                {m.duration_ms != null && m.role === 'assistant' && (
                  <div className="mt-1.5 flex items-center gap-1 text-[10px] text-slate-500">
                    <Clock size={10} /> {(m.duration_ms / 1000).toFixed(1)}s
                  </div>
                )}
              </div>
              {m.role === 'user' && (
                <div className="h-7 w-7 shrink-0 rounded-full bg-slate-700 flex items-center justify-center">
                  <User size={15} className="text-slate-300" />
                </div>
              )}
            </div>
          ))}
          {sending && (
            <div className="flex gap-2.5">
              <div className="h-7 w-7 shrink-0 rounded-full bg-indigo-500/20 flex items-center justify-center">
                <Loader2 size={15} className="text-indigo-300 animate-spin" />
              </div>
              <div className="rounded-xl bg-white/5 px-3.5 py-2.5 text-sm text-slate-400">
                Agent is thinking… (may take up to 3 minutes)
              </div>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {error && (
          <div className="mx-4 mb-2 rounded-lg bg-rose-500/10 border border-rose-500/20 px-3 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="border-t border-white/10 p-3 flex gap-2">
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
            placeholder={activeId ? 'Ask your agent to check mail, find internships, prepare a briefing…' : 'Create a conversation first'}
            disabled={!activeId || sending}
            className="flex-1 rounded-lg bg-white/5 border border-white/10 px-3.5 py-2.5 text-sm text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-500/50 disabled:opacity-50"
          />
          <button
            onClick={send}
            disabled={!activeId || sending || !input.trim()}
            className="rounded-lg bg-indigo-500 px-4 py-2.5 text-sm text-white hover:bg-indigo-400 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <Send size={16} />
          </button>
        </div>
      </div>
    </div>
  )
}