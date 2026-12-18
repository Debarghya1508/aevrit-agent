/** Agent Workspace — editorial conversational workspace with Context Inspector & Markdown formatting. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useUI } from '../lib/uiStore'
import { IntelligenceCoreEmblem } from '../components/IntelligenceCore'
import { Banner, Button, ConfirmDialog, StatusBadge, inputClass } from '../components/ui'
import {
  AlertCircle,
  Check,
  Clock,
  Copy,
  Loader2,
  PanelLeft,
  PanelRight,
  Plus,
  Search,
  Send,
  Trash2,
} from 'lucide-react'

interface Session {
  id: string
  title: string
  updated_at: string
  last_status?: string | null
  hermes_session_id?: string | null
}

interface Message {
  id: number
  role: 'user' | 'assistant' | 'system'
  content: string
  error?: string | null
  duration_ms?: number | null
  created_at: string
}

interface MemoryRef {
  id: number
  key: string
  value: string
}

interface SkillRef {
  id: number
  name: string
  status: string
}

const STARTER_PROMPTS = [
  'Summarize my recent emails and highlight any urgent deadlines.',
  'Review my top ranked career opportunities and suggest next steps.',
  'Check my scheduled Flow jobs and report any recent failures.',
]

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="my-3 overflow-hidden rounded border border-slate-200/12 bg-[#050609]">
      <div className="flex items-center justify-between border-b border-slate-200/8 px-3 py-1.5 text-[10px] font-mono-tech uppercase text-[#647182]">
        <span>{lang || 'code'}</span>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard.writeText(code)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
          className="inline-flex items-center gap-1 text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
        >
          {copied ? <Check size={11} /> : <Copy size={11} />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono-tech text-xs leading-relaxed text-[#F0F4F8]">
        <code>{code}</code>
      </pre>
    </div>
  )
}

/** Lightweight, safe editorial Markdown renderer for agent responses. */
function FormattedResponse({ content }: { content: string }) {
  const segments = content.split(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g)
  const nodes: React.ReactNode[] = []

  for (let i = 0; i < segments.length; i += 3) {
    const textPart = segments[i]
    const lang = segments[i + 1]
    const codePart = segments[i + 2]

    if (textPart) {
      nodes.push(
        <div key={`t-${i}`} className="whitespace-pre-wrap break-words text-[15px] leading-[1.7] text-[#F0F4F8]/95">
          {textPart}
        </div>
      )
    }
    if (codePart !== undefined) {
      nodes.push(<CodeBlock key={`c-${i}`} lang={lang || ''} code={codePart.trimEnd()} />)
    }
  }
  return <>{nodes}</>
}

export default function AgentChat({
  initialPrompt,
  onClearInitialPrompt,
}: {
  initialPrompt?: string | null
  onClearInitialPrompt?: () => void
}) {
  const { setCoreStatus } = useUI()

  const [sessions, setSessions] = useState<Session[]>([])
  const [sessionSearch, setSessionSearch] = useState('')
  const [activeId, setActiveId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [showSessionsMobile, setShowSessionsMobile] = useState(false)
  const [showInspector, setShowInspector] = useState(true)
  const [memoryRefs, setMemoryRefs] = useState<MemoryRef[]>([])
  const [skills, setSkills] = useState<SkillRef[]>([])

  const bottomRef = useRef<HTMLDivElement>(null)
  const consumedPromptRef = useRef<string | null>(null)

  const loadSessions = useCallback(async () => {
    try {
      const res = await api.get<{ sessions: Session[] }>('/agent/sessions')
      setSessions(res.sessions)
      setActiveId((prev) => prev ?? (res.sessions.length > 0 ? res.sessions[0].id : null))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])

  const loadMessages = useCallback(async (sid: string) => {
    try {
      const res = await api.get<{ messages: Message[] }>(`/agent/sessions/${sid}/messages`)
      setMessages(res.messages)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    void loadSessions()
    Promise.allSettled([
      api.get<{ entries: MemoryRef[] }>('/memory?category=approved_preference&limit=5'),
      api.get<{ skills: SkillRef[] }>('/skills'),
    ]).then(([mRes, sRes]) => {
      if (mRes.status === 'fulfilled') setMemoryRefs(mRes.value.entries || [])
      if (sRes.status === 'fulfilled') setSkills(sRes.value.skills || [])
    })
  }, [loadSessions])

  useEffect(() => {
    if (activeId) void loadMessages(activeId)
  }, [activeId, loadMessages])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  const send = useCallback(
    async (overrideText?: string, forceNewSession = false) => {
      const text = (overrideText ?? input).trim()
      if (!text || sending) return

      let targetSessionId = forceNewSession ? null : activeId
      if (!targetSessionId) {
        try {
          const s = await api.post<Session>('/agent/sessions', {})
          targetSessionId = s.id
          setActiveId(s.id)
          setMessages([])
        } catch (e) {
          setError(e instanceof Error ? e.message : String(e))
          return
        }
      }

      if (!overrideText) setInput('')
      setSending(true)
      setError(null)
      setCoreStatus('processing', 'Executing Hermes turn…')

      setMessages((m) => [
        ...m,
        {
          id: Date.now(),
          role: 'user',
          content: text,
          created_at: new Date().toISOString(),
        },
      ])

      try {
        await api.post(`/agent/sessions/${targetSessionId}/messages`, {
          message: text,
          timeout_seconds: 180,
        })
        await loadMessages(targetSessionId)
        await loadSessions()
        setCoreStatus('completed', 'Turn completed')
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e)
        setError(msg)
        setCoreStatus('error', msg)
        await loadMessages(targetSessionId)
      } finally {
        setSending(false)
      }
    },
    [activeId, input, loadMessages, loadSessions, sending, setCoreStatus]
  )

  useEffect(() => {
    if (initialPrompt && consumedPromptRef.current !== initialPrompt) {
      consumedPromptRef.current = initialPrompt
      onClearInitialPrompt?.()
      void send(initialPrompt, true)
    }
  }, [initialPrompt, onClearInitialPrompt, send])

  async function newSession() {
    setCreating(true)
    setError(null)
    try {
      const s = await api.post<Session>('/agent/sessions', {})
      await loadSessions()
      setActiveId(s.id)
      setMessages([])
      setShowSessionsMobile(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setCreating(false)
    }
  }

  async function deleteSession(sid: string) {
    try {
      await api.del(`/agent/sessions/${sid}`)
      setConfirmDeleteId(null)
      if (activeId === sid) {
        setActiveId(null)
        setMessages([])
      }
      await loadSessions()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  const filteredSessions = useMemo(() => {
    const q = sessionSearch.trim().toLowerCase()
    if (!q) return sessions
    return sessions.filter((s) => s.title.toLowerCase().includes(q))
  }, [sessionSearch, sessions])

  const activeSession = sessions.find((s) => s.id === activeId)
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')

  const sessionIndex = (
    <div className="flex h-full flex-col bg-[#080B10]">
      <div className="flex items-center justify-between border-b border-slate-200/8 px-3 py-2.5">
        <span className="aevrit-label">Sessions</span>
        <Button variant="secondary" size="sm" onClick={newSession} loading={creating}>
          <Plus size={12} /> New
        </Button>
      </div>
      <div className="border-b border-slate-200/8 p-2">
        <div className="relative">
          <Search
            size={12}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#647182]"
          />
          <input
            value={sessionSearch}
            onChange={(e) => setSessionSearch(e.target.value)}
            placeholder="Filter sessions…"
            aria-label="Filter conversations"
            className={`${inputClass} pl-7 py-1 text-xs`}
          />
        </div>
      </div>
      <div className="flex-1 divide-y divide-slate-200/6 overflow-y-auto">
        {filteredSessions.map((s) => {
          const isActive = activeId === s.id
          return (
            <div
              key={s.id}
              className={`group relative flex items-center gap-1.5 px-3 py-2.5 transition-colors ${
                isActive
                  ? 'bg-[#10151D] text-[#F0F4F8]'
                  : 'text-[#A0AAB8] hover:bg-[#10151D]/50 hover:text-[#F0F4F8]'
              }`}
            >
              {isActive && (
                <span
                  className="absolute left-0 top-2 bottom-2 w-[2px] bg-[#00BFFF]"
                  aria-hidden="true"
                />
              )}
              <button
                type="button"
                onClick={() => {
                  setActiveId(s.id)
                  setShowSessionsMobile(false)
                }}
                className="min-w-0 flex-1 text-left cursor-pointer"
              >
                <div className="truncate text-xs font-medium">{s.title || 'Untitled session'}</div>
                <div className="mt-0.5 flex items-center gap-2 font-mono-tech text-[10px] text-[#647182] tabular-nums">
                  <span>{new Date(s.updated_at).toLocaleDateString()}</span>
                  {s.last_status && <span>{s.last_status}</span>}
                </div>
              </button>
              <button
                type="button"
                onClick={() => setConfirmDeleteId(s.id)}
                className="shrink-0 rounded p-1 text-[#647182] opacity-75 hover:bg-[#FF646E]/15 hover:text-[#FF646E] hover:opacity-100 cursor-pointer"
                aria-label={`Delete conversation ${s.title}`}
                title="Delete conversation"
              >
                <Trash2 size={12} />
              </button>
            </div>
          )
        })}
        {filteredSessions.length === 0 && (
          <p className="px-3 py-6 text-center text-xs text-[#647182]">No matching sessions.</p>
        )}
      </div>
    </div>
  )

  return (
    <div className="flex h-[calc(100vh-8.5rem)] flex-col lg:h-[calc(100vh-8.25rem)]">
      {/* Workspace Header */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/8 pb-3">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="font-display text-xl font-medium tracking-tight text-[#F0F4F8]">
            Agent Workspace
          </h1>
          {activeSession?.hermes_session_id ? (
            <StatusBadge tone="accent" dot>
              Hermes session
            </StatusBadge>
          ) : (
            <StatusBadge tone="neutral">Synchronous turn</StatusBadge>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            className="md:hidden"
            onClick={() => setShowSessionsMobile((v) => !v)}
          >
            <PanelLeft size={13} />
            Sessions ({sessions.length})
          </Button>
          <Button
            variant={showInspector ? 'secondary' : 'ghost'}
            size="sm"
            className="hidden xl:inline-flex"
            onClick={() => setShowInspector((v) => !v)}
          >
            <PanelRight size={13} />
            Inspector
          </Button>
        </div>
      </div>

      {/* 3-Region Workspace */}
      <div className="flex min-h-0 flex-1 overflow-hidden rounded-md border border-slate-200/10 bg-[#080B10]">
        {/* Left: Session Navigator */}
        <aside className="hidden w-58 shrink-0 border-r border-slate-200/8 md:block">
          {sessionIndex}
        </aside>

        {showSessionsMobile && (
          <div className="fixed inset-0 z-40 flex md:hidden">
            <div className="fixed inset-0 bg-black/75" onClick={() => setShowSessionsMobile(false)} />
            <aside className="relative z-10 h-full w-64 border-r border-slate-200/12">
              {sessionIndex}
            </aside>
          </div>
        )}

        {/* Center: Conversation & Composer */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#050609]">
          <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
            <div className="mx-auto max-w-3xl space-y-6">
              {messages.length === 0 && !sending && (
                <div className="py-10">
                  <div className="aevrit-label mb-2">Ready</div>
                  <h2 className="font-display text-xl font-normal text-[#F0F4F8]">
                    {activeId ? 'What should AEVRIT work on?' : 'Start a new session'}
                  </h2>
                  <p className="mt-1.5 text-sm text-[#A0AAB8]">
                    Turns execute through the local Hermes runtime with access to Gmail, Career,
                    Memory, and Flow tools.
                  </p>
                  <div className="mt-5 flex flex-col gap-2">
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => void send(prompt)}
                        className="rounded border border-slate-200/10 bg-[#080B10] px-3.5 py-2.5 text-left text-xs text-[#A0AAB8] transition-colors hover:border-[#71DFFF]/40 hover:text-[#F0F4F8] cursor-pointer"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((m) => {
                if (m.role === 'user') {
                  return (
                    <div
                      key={m.id}
                      className="rounded-r border-l-2 border-[#00BFFF] bg-[#080B10] px-4 py-3"
                    >
                      <div className="aevrit-label mb-1 text-[#71DFFF]">You</div>
                      <div className="whitespace-pre-wrap break-words text-sm leading-relaxed text-[#F0F4F8]">
                        {m.content}
                      </div>
                    </div>
                  )
                }

                return (
                  <div key={m.id} className="space-y-2 border-b border-slate-200/6 pb-5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="aevrit-label flex items-center gap-2 text-[#A0AAB8]">
                        <IntelligenceCoreEmblem size={14} state={m.error ? 'error' : 'standby'} />
                        AEVRIT
                      </span>
                      {m.duration_ms != null && (
                        <span className="inline-flex items-center gap-1 font-mono-tech text-[10px] text-[#647182] tabular-nums">
                          <Clock size={10} />
                          {(m.duration_ms / 1000).toFixed(1)}s
                        </span>
                      )}
                    </div>
                    <FormattedResponse content={m.content || (m.error ? '—' : '…')} />
                    {m.error && (
                      <div className="mt-2 flex items-start gap-2 rounded border border-[#FF646E]/25 bg-[#FF646E]/8 px-3 py-2 text-xs text-[#FF646E]">
                        <AlertCircle size={13} className="mt-0.5 shrink-0" />
                        <span>{m.error}</span>
                      </div>
                    )}
                  </div>
                )
              })}

              {sending && (
                <div className="flex items-center gap-2.5 border-l-2 border-[#71DFFF]/50 pl-4 py-2 text-sm text-[#A0AAB8]">
                  <Loader2 size={14} className="animate-spin text-[#71DFFF] shrink-0" />
                  <span>Executing Hermes turn… Response will appear when tool calls complete.</span>
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </div>

          {error && (
            <div className="mx-auto w-full max-w-3xl px-4 pb-2 sm:px-8">
              <Banner tone="error" onDismiss={() => setError(null)}>
                {error}
              </Banner>
            </div>
          )}

          {/* Command Composer */}
          <div className="border-t border-slate-200/8 bg-[#080B10] px-4 py-3 sm:px-8">
            <div className="mx-auto flex max-w-3xl items-end gap-2">
              <textarea
                rows={2}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    void send()
                  }
                }}
                placeholder="Ask AEVRIT… (Enter to send)"
                disabled={sending}
                aria-label="Message AEVRIT agent"
                className={`${inputClass} min-h-[54px] resize-none leading-snug`}
              />
              <Button
                variant="primary"
                onClick={() => void send()}
                disabled={sending || !input.trim()}
                aria-label="Send message"
                className="h-10 px-4 shrink-0"
              >
                <Send size={14} />
                <span className="hidden sm:inline">Send</span>
              </Button>
            </div>
          </div>
        </div>

        {/* Right: Collapsible Context Inspector */}
        {showInspector && (
          <aside className="hidden w-64 shrink-0 border-l border-slate-200/8 bg-[#080B10] p-4 xl:flex xl:flex-col xl:gap-5 overflow-y-auto">
            <div>
              <div className="aevrit-label mb-2">Session Context</div>
              <dl className="space-y-1.5 text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-[#647182]">Turns</dt>
                  <dd className="font-mono-tech text-[#F0F4F8] tabular-nums">{messages.length}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-[#647182]">Last Duration</dt>
                  <dd className="font-mono-tech text-[#F0F4F8] tabular-nums">
                    {lastAssistant?.duration_ms != null
                      ? `${(lastAssistant.duration_ms / 1000).toFixed(1)}s`
                      : '—'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-[#647182]">Hermes ID</dt>
                  <dd className="truncate font-mono-tech text-[11px] text-[#A0AAB8]">
                    {activeSession?.hermes_session_id ? activeSession.hermes_session_id.slice(0, 10) : 'unbound'}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="border-t border-slate-200/8 pt-4">
              <div className="aevrit-label mb-2">Approved Memory ({memoryRefs.length})</div>
              {memoryRefs.length > 0 ? (
                <ul className="space-y-1.5 text-xs">
                  {memoryRefs.map((m) => (
                    <li key={m.id} className="truncate text-[#A0AAB8]">
                      <span className="font-mono-tech text-[#71DFFF]">{m.key}:</span> {m.value}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-[#647182]">No approved preferences loaded.</p>
              )}
            </div>

            <div className="border-t border-slate-200/8 pt-4">
              <div className="aevrit-label mb-2">Active Skills ({skills.filter((s) => s.status === 'active').length})</div>
              <div className="flex flex-wrap gap-1.5">
                {skills
                  .filter((s) => s.status === 'active')
                  .slice(0, 6)
                  .map((s) => (
                    <StatusBadge key={s.id} tone="neutral">
                      {s.name}
                    </StatusBadge>
                  ))}
              </div>
            </div>

            <div className="mt-auto border-t border-slate-200/8 pt-3 text-[11px] text-[#647182] leading-relaxed">
              Live token streaming and intermediate tool traces are not emitted by the synchronous backend endpoint.
            </div>
          </aside>
        )}
      </div>

      <ConfirmDialog
        open={confirmDeleteId !== null}
        title="Delete conversation?"
        description="This permanently removes the conversation and its local message history."
        confirmLabel="Delete"
        onConfirm={() => {
          if (confirmDeleteId) void deleteSession(confirmDeleteId)
        }}
        onCancel={() => setConfirmDeleteId(null)}
      />
    </div>
  )
}
