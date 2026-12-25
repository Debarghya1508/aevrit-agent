/** Agent Workspace — real-time SSE execution, Context Inspector & Markdown formatting. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useUI } from '../lib/uiStore'
import { IntelligenceCoreEmblem } from '../components/IntelligenceCore'
import { useToast } from '../components/motion'
import AevritVoiceBar from '../components/AevritVoiceBar'
import VoiceControls from '../components/VoiceControls'
import { Banner, Button, ConfirmDialog, StatusBadge, Panel, PanelHeader, inputClass } from '../components/ui'
import {
  AlertCircle,
  Check,
  Clock,
  Copy,
  Loader2,
  PanelLeft,
  PanelRight,
  Plus,
  RotateCcw,
  Search,
  Send,
  Square,
  Trash2,
  Wrench,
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
  meta?: { brief?: BriefData | null; gmail_search?: { sources?: { title: string; source_url?: string | null }[] } } | null
  created_at: string
}

interface BriefItem {
  id?: number | string
  title?: string
  company?: string
  sender?: string
  from?: string
  subject?: string
  category?: string
  preview?: string
  timestamp?: string | null
  received_at?: string | null
  thread_id?: string
  source_url?: string | null
  kind?: string
  deadline?: string | null
  action_type?: string
  recipient?: string
  created_at?: string | null
  status?: string
  [k: string]: unknown
}

interface BriefSection {
  status: 'ok' | 'empty' | 'disconnected' | 'error'
  error?: string
  blocker?: string
  note?: string
  count?: number
  items?: BriefItem[]
  top?: BriefItem[]
  recent?: BriefItem[]
  events?: BriefItem[]
  conversations?: BriefItem[]
  categories?: Record<string, number>
  important_count?: number
  account?: { name?: string; email?: string } | null
  scopes?: string[]
  can_publish?: boolean
  api_limits?: string
  webhook?: { status?: string; connected?: boolean }
  last_synced?: string | null
}

interface BriefData {
  kind: 'brief'
  generated_at: string
  sections: Record<string, BriefSection>
}

interface AgentRun {
  id: string
  session_id: string
  user_message: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled' | 'interrupted'
  model?: string | null
  hermes_session_id?: string | null
  external_action_occurred?: boolean
  tokens?: { input?: number; output?: number; total?: number } | null
  duration_ms?: number | null
  error?: string | null
  created_at?: string | null
}

interface RunEvent {
  id: number
  run_id: string
  seq: number
  event_type: string
  payload: Record<string, unknown>
  created_at: string | null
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
    <div className="my-3 overflow-hidden rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)]">
      <div className="flex items-center justify-between border-b border-[var(--obs-line-subtle)] px-3 py-1.5 text-[10px] font-mono-tech uppercase text-[var(--obs-text-muted)]">
        <span>{lang || 'code'}</span>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard.writeText(code)
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          }}
          className="inline-flex items-center gap-1 text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
        >
          {copied ? <Check size={11} /> : <Copy size={11} />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono-tech text-xs leading-relaxed text-[var(--obs-text)]">
        <code>{code}</code>
      </pre>
    </div>
  )
}

const SECTION_LABELS: Record<string, string> = {
  mail: 'MAIL',
  linkedin: 'LINKEDIN',
  calendar: 'CALENDAR',
  deadlines: 'DEADLINES',
  approvals: 'APPROVALS',
}

function SectionStateBadge({ s }: { s: BriefSection }) {
  if (s.status === 'ok') return <StatusBadge tone="ok">available</StatusBadge>
  if (s.status === 'empty') return <StatusBadge tone="neutral">empty</StatusBadge>
  if (s.status === 'disconnected') return <StatusBadge tone="warn">not connected</StatusBadge>
  const detail = String(s.error || '').toLowerCase()
  if (
    detail.includes('approval centre') ||
    detail.includes('authorization required') ||
    detail.includes('401')
  ) {
    return <StatusBadge tone="warn">auth required</StatusBadge>
  }
  return <StatusBadge tone="danger">error</StatusBadge>
}

function BriefCard({ brief, onNavigate, onRefresh, refreshing }: { brief: BriefData; onNavigate?: (page: string) => void; onRefresh?: () => void; refreshing?: boolean }) {
  const sections = brief.sections || {}
  const deepLink: Record<string, string> = {
    mail: 'inbox',
    linkedin: 'connect',
    calendar: 'calendar',
    deadlines: 'career',
    approvals: 'approvals',
  }
  return (
    <div className="my-2 overflow-hidden rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas-2)]">
      <div className="flex items-center justify-between border-b border-[var(--obs-line-subtle)] px-3 py-2">
        <span className="aevrit-label text-[var(--obs-cyan)]">Command Centre Brief</span>
        <div className="flex items-center gap-3">
          <span className="font-mono-tech text-[10px] text-[var(--obs-text-muted)] tabular-nums">
            generated {new Date(brief.generated_at).toLocaleTimeString()}
          </span>
          {onRefresh && <button type="button" disabled={refreshing} onClick={onRefresh} className="text-xs text-[var(--obs-cyan)] hover:underline disabled:opacity-50">Refresh brief</button>}
        </div>
      </div>
      <div className="divide-y divide-[var(--obs-line-subtle)]">
        {Object.entries(sections).map(([key, s]) => (
          <div key={key} className="px-3 py-2.5">
            <div className="mb-1 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="aevrit-label">{SECTION_LABELS[key] || key}</span>
                <SectionStateBadge s={s} />
              </div>
              {deepLink[key] && (
                <button
                  type="button"
                  onClick={() => onNavigate?.(deepLink[key])}
                  className="text-[10px] text-[var(--obs-cyan)] hover:underline cursor-pointer"
                >
                  Open →
                </button>
              )}
            </div>
            {s.status === 'ok' && (
              <ul className="space-y-1 text-xs text-[var(--obs-text)]/90">
                {(s.top || s.recent || s.events || s.items || []).slice(0, 5).map((it, i) => (
                  <li key={i} className="flex gap-1.5">
                    <span className="text-[var(--obs-text-muted)]">•</span>
                    <span className="min-w-0 truncate">
                      {it.category ? <span className="text-[var(--obs-cool)]">[{String(it.category)}] </span> : null}
                      {it.kind ? <span className="text-[var(--obs-cool)]">[{it.kind}] </span> : null}
                      <span>{String(it.sender || it.from || it.company || '')}</span>
                      <span>{it.sender || it.from || it.company ? ': ' : ''}{String(it.subject || it.title || it.summary || it.preview || it.action_type || '')}</span>
                      {it.timestamp ? <span className="text-[var(--obs-text-muted)]"> · {String(it.timestamp).slice(0, 16).replace('T', ' ')}</span> : null}
                      {it.received_at ? <span className="text-[var(--obs-text-muted)]"> · {String(it.received_at).slice(0, 16).replace('T', ' ')}</span> : null}
                      {it.deadline ? <span className="text-[var(--obs-warn)]"> · {String(it.deadline).slice(0, 10)}</span> : null}
                      {it.start ? <span className="text-[var(--obs-text-muted)]"> · {String(it.start).slice(0, 16).replace('T', ' ')}</span> : null}
                      {key === 'mail' && it.thread_id && (
                        <a href={`https://mail.google.com/mail/u/0/#all/${encodeURIComponent(it.thread_id)}`} target="_blank" rel="noreferrer" className="ml-2 text-[var(--obs-cyan)] hover:underline">Open Gmail thread</a>
                      )}
                      {key === 'calendar' && typeof it.source_url === 'string' && /^https:\/\/calendar\.google\.com(?:[/:?#]|$)/i.test(it.source_url) && (
                        <a href={it.source_url} target="_blank" rel="noreferrer" className="ml-2 text-[var(--obs-cyan)] hover:underline">Open Calendar event</a>
                      )}
                    </span>
                  </li>
                ))}
                {s.count != null && (s.top || s.events || s.items || []).length === 0 && (
                  <li className="text-[var(--obs-text-muted)]">{s.count} tracked · details in workspace</li>
                )}
              </ul>
            )}
            {s.status === 'empty' && (
              <p className="text-xs text-[var(--obs-text-muted)]">{s.note || 'Nothing here yet.'}</p>
            )}
            {s.status === 'disconnected' && (
              <p className="text-xs text-[var(--obs-warn)]/90">{s.blocker || 'Not connected. Connect from Social Connections.'}</p>
            )}
            {s.status === 'error' && (
              <p className="text-xs text-[var(--obs-critical)]">{s.error || 'Source unavailable.'}</p>
            )}
            {s.status === 'ok' && s.note && (
              <p className="mt-1 text-[10px] text-[var(--obs-text-muted)]">{s.note}</p>
            )}
            {key === 'linkedin' && s.status === 'ok' && s.api_limits && (
              <p className="mt-1 text-[10px] text-[var(--obs-text-muted)]">{s.api_limits}</p>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

function FormattedResponse({ content }: { content: string }) {
  const segments = content.split(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g)
  const nodes: React.ReactNode[] = []

  for (let i = 0; i < segments.length; i += 3) {
    const textPart = segments[i]
    const lang = segments[i + 1]
    const codePart = segments[i + 2]

    if (textPart) {
      nodes.push(
        <div
          key={`t-${i}`}
          className="whitespace-pre-wrap break-words text-[15px] leading-[1.7] text-[var(--obs-text)]/95"
        >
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

function formatDate(d: string | null | undefined): string {
  if (!d) return ''
  const dt = new Date(d)
  return Number.isNaN(dt.getTime()) ? d : dt.toLocaleDateString()
}

export default function AgentChat({
  initialPrompt,
  onClearInitialPrompt,
  initialDraft,
  onClearInitialDraft,
  onNavigate,
}: {
  initialPrompt?: string | null
  onClearInitialPrompt?: () => void
  initialDraft?: string | null
  onClearInitialDraft?: () => void
  onNavigate?: (page: string) => void
}) {
  const { setCoreStatus } = useUI()
  const { pushToast } = useToast()

  const [sessions, setSessions] = useState<Session[]>([])
  const [sessionSearch, setSessionSearch] = useState('')
  const [activeId, setActiveId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [runs, setRuns] = useState<AgentRun[]>([])
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const [streamText, setStreamText] = useState('')
  const [runEvents, setRunEvents] = useState<RunEvent[]>([])
  const [cancelling, setCancelling] = useState(false)
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lastPrompt, setLastPrompt] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [showSessionsMobile, setShowSessionsMobile] = useState(false)
  const [showInspector, setShowInspector] = useState(false)
  const [briefData, setBriefData] = useState<BriefData | null>(null)
  const [memoryRefs, setMemoryRefs] = useState<MemoryRef[]>([])
  const [skills, setSkills] = useState<SkillRef[]>([])
  const [chatMode, setChatMode] = useState<'auto' | 'local' | 'hermes'>('auto')
  const [localModel, setLocalModel] = useState<string | null>(null)
  const [pendingCount, setPendingCount] = useState<number>(0)
  const [routerStatus, setRouterStatus] = useState<{ dry_run?: boolean; allow_cloud?: boolean; primary?: string }>({})
  const [quickBusy, setQuickBusy] = useState<string | null>(null)
  const [quickNotice, setQuickNotice] = useState<{ tone: 'info' | 'success' | 'error'; text: string } | null>(null)

  const refreshConsoleTelemetry = useCallback(async () => {
    const [apRes, rtRes, cfgRes] = await Promise.allSettled([
      api.get<{ approvals: unknown[] }>('/approvals?status=pending'),
      api.get<{ providers?: Record<string, unknown>; default_model?: string; allow_cloud_processing?: boolean }>('/models/status'),
      api.get<{ dry_run?: boolean; allow_cloud_processing?: boolean }>('/config/runtime'),
    ])
    if (apRes.status === 'fulfilled') {
      setPendingCount(Array.isArray(apRes.value.approvals) ? apRes.value.approvals.length : 0)
    }
    const dryRun = cfgRes.status === 'fulfilled' ? cfgRes.value.dry_run : undefined
    const allowCloud =
      rtRes.status === 'fulfilled' && rtRes.value.allow_cloud_processing != null
        ? rtRes.value.allow_cloud_processing
        : cfgRes.status === 'fulfilled'
          ? cfgRes.value.allow_cloud_processing
          : undefined
    const primary = rtRes.status === 'fulfilled' ? rtRes.value.default_model || 'multi-model' : undefined
    setRouterStatus({ dry_run: dryRun, allow_cloud: allowCloud, primary })
  }, [])

  const [lastMission, setLastMission] = useState<{
    id: string
    objective: string
    status: string
    execution_mode_used?: string
    allow_stage_approvals?: boolean
    staged_approval_ids?: string[]
    duration_ms?: number | null
    final_summary?: string | null
    delegations?: Array<{
      id: number
      agent_id: string
      status: string
      duration_ms: number | null
      permitted_tools_used: string[]
      error: string | null
    }>
  } | null>(null)
  const [allowStageApprovals, setAllowStageApprovals] = useState(false)

  const runQuickAction = useCallback(
    async (key: string, label: string, endpoint: string, body: Record<string, unknown> = {}) => {
      setQuickBusy(key)
      setQuickNotice({ tone: 'info', text: `Running ${label}…` })
      try {
        await api.post(endpoint, body)
        setQuickNotice({ tone: 'success', text: `${label} completed (stage-only / read-only).` })
        await refreshConsoleTelemetry()
      } catch (e) {
        setQuickNotice({ tone: 'error', text: `${label} failed: ${e instanceof Error ? e.message : String(e)}` })
      } finally {
        setQuickBusy(null)
      }
    },
    [refreshConsoleTelemetry]
  )

  const runMultiAgentMission = useCallback(async () => {
    const objective =
      input.trim() ||
      'Review latest arXiv preprints, professor outreach readiness, job hunter status, and prep dossiers'
    setQuickBusy('mission')
    setQuickNotice({
      tone: 'info',
      text: `Running PRIME mission (${allowStageApprovals ? 'Stage-Only' : 'Read-Only'})…`,
    })
    try {
      const res = await api.post<NonNullable<typeof lastMission>>('/agents/missions', {
        objective,
        use_model: false,
        allow_stage_approvals: allowStageApprovals,
      })
      setLastMission(res)
      setShowInspector(true)
      const stagedCount = res.staged_approval_ids?.length ?? 0
      setQuickNotice({
        tone: res.status === 'failed' ? 'error' : 'success',
        text: `PRIME mission ${res.status} (${res.delegations?.length ?? 0} specialist(s)${stagedCount ? `, ${stagedCount} staged` : ''}).`,
      })
      pushToast({
        title: `Multi-Agent Mission: ${res.status}`,
        description: `${res.execution_mode_used || 'coordinated'} · ${res.delegations?.length ?? 0} specialist(s)${stagedCount ? ` · ${stagedCount} pending approval(s)` : ' · Read-only'}`,
        tone: res.status === 'failed' ? 'error' : 'success',
      })
      await refreshConsoleTelemetry()
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setQuickNotice({ tone: 'error', text: `Mission failed: ${msg}` })
      pushToast({ title: 'Multi-Agent Mission Failed', description: msg, tone: 'error' })
    } finally {
      setQuickBusy(null)
    }
  }, [allowStageApprovals, input, pushToast, refreshConsoleTelemetry])

  useEffect(() => {
    if (initialDraft) {
      setInput(initialDraft)
      setChatMode('local')
      onClearInitialDraft?.()
    }
  }, [initialDraft, onClearInitialDraft])

  useEffect(() => {
    void api
      .get<{ ollama_available: boolean; default_local_model: string | null }>('/agent/engines')
      .then((res) => setLocalModel(res.ollama_available ? res.default_local_model : null))
      .catch(() => setLocalModel(null))
    void refreshConsoleTelemetry()
  }, [refreshConsoleTelemetry])

  const bottomRef = useRef<HTMLDivElement>(null)
  const consumedPromptRef = useRef<string | null>(null)
  const esRef = useRef<EventSource | null>(null)

  const closeStream = useCallback(() => {
    if (esRef.current) {
      esRef.current.close()
      esRef.current = null
    }
  }, [])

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

  const subscribeToRun = useCallback(
    (runId: string, sid: string) => {
      closeStream()
      setActiveRunId(runId)
      setSending(true)
      setStreamText('')
      setRunEvents([])
      setBriefData(null)

      const es = new EventSource(`/api/agent/runs/${runId}/stream`)
      esRef.current = es

      const handleEvent = (rawEv: MessageEvent) => {
        try {
          const ev = JSON.parse(rawEv.data) as RunEvent
          setRunEvents((prev) => (prev.some((x) => x.seq === ev.seq) ? prev : [...prev, ev]))

          if (ev.event_type === 'run_started') {
            setCoreStatus('processing', `Run ${runId.slice(0, 8)} active`)
          } else if (ev.event_type === 'response_delta') {
            const delta = String(ev.payload.delta || '')
            setStreamText((prev) => prev + delta)
          } else if (ev.event_type === 'brief_ready') {
            setBriefData(ev.payload.brief as BriefData | null)
            setCoreStatus('processing', 'Brief assembled')
          } else if (ev.event_type === 'tool_started') {
            const tName = String(ev.payload.name || 'tool')
            setCoreStatus('tool_execution', `Running ${tName}`)
          } else if (ev.event_type === 'tool_completed') {
            setCoreStatus('processing', 'Synthesizing response…')
          } else if (ev.event_type === 'approval_required') {
            setCoreStatus('awaiting_approval', 'Approval required')
          } else if (ev.event_type === 'run_completed') {
            setCoreStatus('completed', 'Run completed')
            closeStream()
            setSending(false)
            setActiveRunId(null)
            setStreamText('')
            void loadMessages(sid)
            void loadSessions()
            void api.get<{ runs: AgentRun[] }>(`/agent/sessions/${sid}/runs`).then((r) => setRuns(r.runs || []))
          } else if (ev.event_type === 'run_failed' || ev.event_type === 'run_cancelled') {
            const isCancel = ev.event_type === 'run_cancelled'
            if (isCancel) {
              const ext = Boolean(ev.payload.external_action_occurred)
              setError(
                ext
                  ? 'Run cancelled. Note: an external action had already been triggered before cancellation.'
                  : 'Run cancelled. No external actions were executed.'
              )
              setCoreStatus('standby', 'Run cancelled')
            } else {
              const errMsg = String(ev.payload.error || 'Execution failed')
              setError(errMsg)
              setCoreStatus('error', errMsg)
            }
            closeStream()
            setSending(false)
            setActiveRunId(null)
            setStreamText('')
            void loadMessages(sid)
            void loadSessions()
            void api.get<{ runs: AgentRun[] }>(`/agent/sessions/${sid}/runs`).then((r) => setRuns(r.runs || []))
          }
        } catch {
          /* ignore malformed SSE payload */
        }
      }

      ;[
        'run_started',
        'response_delta',
        'brief_ready',
        'tool_started',
        'tool_completed',
        'artifact_created',
        'approval_required',
        'run_completed',
        'run_failed',
        'run_cancelled',
      ].forEach((t) => es.addEventListener(t, handleEvent))

      es.onerror = () => {
        void api
          .get<AgentRun>(`/agent/runs/${runId}`)
          .then((r) => {
            if (['completed', 'failed', 'cancelled', 'interrupted'].includes(r.status)) {
              closeStream()
              setSending(false)
              setActiveRunId(null)
              setStreamText('')
              void loadMessages(sid)
            }
          })
          .catch(() => {})
      }
    },
    [closeStream, loadMessages, loadSessions, setCoreStatus]
  )

  const loadSessionRuns = useCallback(
    async (sid: string) => {
      try {
        const res = await api.get<{ runs: AgentRun[] }>(`/agent/sessions/${sid}/runs`)
        const list = res.runs || []
        setRuns(list)
        const active = list.find((r) => r.status === 'queued' || r.status === 'running')
        if (active && activeRunId !== active.id) {
          subscribeToRun(active.id, sid)
        }
      } catch {
        /* ignore */
      }
    },
    [activeRunId, subscribeToRun]
  )

  useEffect(() => {
    void loadSessions()
    Promise.allSettled([
      api.get<{ entries: MemoryRef[] }>('/memory?category=approved_preference&limit=5'),
      api.get<{ skills: SkillRef[] }>('/skills'),
    ]).then(([mRes, sRes]) => {
      if (mRes.status === 'fulfilled') setMemoryRefs(mRes.value.entries || [])
      if (sRes.status === 'fulfilled') setSkills(sRes.value.skills || [])
    })
    return () => closeStream()
  }, [closeStream, loadSessions])

  useEffect(() => {
    if (activeId) {
      closeStream()
      setSending(false)
      setActiveRunId(null)
      setStreamText('')
      setRunEvents([])
      void loadMessages(activeId)
      void loadSessionRuns(activeId)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamText, sending])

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
      setLastPrompt(text)
      setError(null)
      setSending(true)
      setCoreStatus('processing', 'Dispatching run…')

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
        const run = await api.post<AgentRun>(`/agent/sessions/${targetSessionId}/runs`, {
          message: text,
          timeout_seconds: 180,
          mode: chatMode,
        })
        subscribeToRun(run.id, targetSessionId)
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e)
        setError(msg)
        setSending(false)
        setCoreStatus('error', msg)
      }
    },
    [activeId, chatMode, input, sending, setCoreStatus, subscribeToRun]
  )

  const handleCancelRun = async () => {
    if (!activeRunId || cancelling) return
    setCancelling(true)
    try {
      await api.post(`/agent/runs/${activeRunId}/cancel`)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setCancelling(false)
    }
  }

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
        closeStream()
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
  const latestRun = runs[0] || null
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')

  const sessionIndex = (
    <div className="flex h-full flex-col bg-[var(--obs-canvas-2)]">
      <div className="flex items-center justify-between border-b border-[var(--obs-line-subtle)] px-3 py-2.5">
        <span className="aevrit-label">Sessions</span>
        <Button variant="secondary" size="sm" onClick={newSession} loading={creating}>
          <Plus size={12} /> New
        </Button>
      </div>
      <div className="border-b border-[var(--obs-line-subtle)] p-2">
        <div className="relative">
          <Search
            size={12}
            className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--obs-text-muted)]"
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
      <div className="flex-1 divide-y divide-[var(--obs-line-subtle)] overflow-y-auto">
        {filteredSessions.map((s) => {
          const isActive = activeId === s.id
          return (
            <div
              key={s.id}
              className={`group relative flex items-center gap-1.5 px-3 py-2.5 transition-colors ${
                isActive
                  ? 'bg-[var(--obs-interactive)] text-[var(--obs-text)]'
                  : 'text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)]/50 hover:text-[var(--obs-text)]'
              }`}
            >
              {isActive && (
                <span
                  className="absolute left-0 top-2 bottom-2 w-[2px] bg-[var(--obs-cyan-active)]"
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
                <div className="mt-0.5 flex items-center gap-2 font-mono-tech text-[10px] text-[var(--obs-text-muted)] tabular-nums">
                  <span>{formatDate(s.updated_at)}</span>
                  {s.last_status && <span>{s.last_status}</span>}
                </div>
              </button>
              <button
                type="button"
                onClick={() => setConfirmDeleteId(s.id)}
                className="shrink-0 rounded p-1 text-[var(--obs-text-muted)] opacity-75 hover:bg-[var(--obs-critical-soft)] hover:text-[var(--obs-critical)] hover:opacity-100 cursor-pointer"
                aria-label={`Delete conversation ${s.title}`}
                title="Delete conversation"
              >
                <Trash2 size={12} />
              </button>
            </div>
          )
        })}
        {filteredSessions.length === 0 && (
          <p className="px-3 py-6 text-center text-xs text-[var(--obs-text-muted)]">No matching sessions.</p>
        )}
      </div>
    </div>
  )

  return (
    <div className="obs-agent-workspace flex min-h-[calc(100dvh-8.5rem)] flex-col">
      {/* Workspace Header */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--obs-line-subtle)] pb-3">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="font-display text-xl font-medium tracking-tight text-[var(--obs-text)]">
            Agent Workspace
          </h1>
          {sending ? (
            <StatusBadge tone="accent" dot>
              Streaming SSE
            </StatusBadge>
          ) : activeSession?.hermes_session_id ? (
            <StatusBadge tone="ok" dot>
              Hermes continuity
            </StatusBadge>
          ) : (
            <StatusBadge tone="neutral">Ready</StatusBadge>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onNavigate?.('approvals')}
            className="cursor-pointer"
            title="Open Approval Center"
          >
            <StatusBadge tone={pendingCount > 0 ? 'warn' : 'ok'} dot>
              {pendingCount} pending approvals
            </StatusBadge>
          </button>
          <StatusBadge tone={routerStatus.dry_run === false ? 'danger' : 'cool'}>
            {routerStatus.dry_run === false ? 'LIVE MODE' : 'DRY_RUN'}
          </StatusBadge>
          <StatusBadge tone={routerStatus.allow_cloud === false ? 'warn' : 'neutral'}>
            Router: {routerStatus.primary || 'active'}
          </StatusBadge>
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

      {/* Phase 5 Command Console Quick Triggers */}
      <div className="mb-3 flex flex-wrap items-center gap-2 rounded border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas-2)] px-3 py-2">
        <span className="aevrit-label mr-1 text-[var(--obs-text-muted)]">Quick Actions</span>
        <Button
          variant="secondary"
          size="sm"
          loading={quickBusy === 'jobs'}
          disabled={quickBusy !== null}
          onClick={() => void runQuickAction('jobs', 'Discover Jobs', '/job-hunter/discover', {})}
        >
          Discover Jobs
        </Button>
        <Button
          variant="secondary"
          size="sm"
          loading={quickBusy === 'profs'}
          disabled={quickBusy !== null}
          onClick={() => void runQuickAction('profs', 'Discover Professors', '/prof-outreach/discover', {})}
        >
          Discover Professors
        </Button>
        <Button
          variant="secondary"
          size="sm"
          loading={quickBusy === 'sweep'}
          disabled={quickBusy !== null}
          onClick={() => void runQuickAction('sweep', 'Run Follow-Up Sweep', '/prof-outreach/followup-sweep', {})}
        >
          Run Follow-Up Sweep
        </Button>
        <Button
          variant="secondary"
          size="sm"
          loading={quickBusy === 'gmail'}
          disabled={quickBusy !== null}
          onClick={() => void runQuickAction('gmail', 'Sync Gmail', '/job-hunter/track-gmail', {})}
        >
          Sync Gmail
        </Button>
        <div className="mx-1 h-4 w-px bg-[var(--obs-line)] hidden sm:block" aria-hidden="true" />
        <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--obs-text-secondary)] cursor-pointer select-none">
          <input
            type="checkbox"
            checked={allowStageApprovals}
            onChange={(e) => setAllowStageApprovals(e.target.checked)}
            className="accent-sky-400"
          />
          <span>Stage pending approvals</span>
        </label>
        <StatusBadge tone={allowStageApprovals ? 'warn' : 'ok'}>
          {allowStageApprovals ? 'Stage-Only' : 'Read-Only'}
        </StatusBadge>
        <Button
          variant="primary"
          size="sm"
          loading={quickBusy === 'mission'}
          disabled={quickBusy !== null}
          onClick={() => void runMultiAgentMission()}
        >
          Run Multi-Agent
        </Button>
        {quickNotice && (
          <span
            className={`ml-auto text-xs ${
              quickNotice.tone === 'error'
                ? 'text-[var(--obs-critical)]'
                : quickNotice.tone === 'success'
                  ? 'text-[var(--obs-ok)]'
                  : 'text-[var(--obs-cyan)]'
            }`}
          >
            {quickNotice.text}
          </span>
        )}
      </div>

      {/* Phase 6C/7B Hands-Free Voice HUD (separate from desktop VoiceControls below) */}
      <AevritVoiceBar onNavigate={onNavigate} conversationEmpty={messages.length === 0} />

      {/* 3-Region Workspace */}
      <div className="obs-chat-shell flex min-h-[460px] h-[calc(100dvh-16rem)] flex-1 overflow-hidden border border-[var(--obs-line)] bg-[var(--obs-canvas-2)]">
        {/* Left: Session Navigator */}
        <aside className="hidden w-58 shrink-0 border-r border-[var(--obs-line-subtle)] md:block">
          {sessionIndex}
        </aside>

        {showSessionsMobile && (
          <div className="fixed inset-0 z-40 flex md:hidden">
            <div className="fixed inset-0 bg-black/75" onClick={() => setShowSessionsMobile(false)} />
            <aside className="relative z-10 h-full w-64 border-r border-[var(--obs-line)]">
              {sessionIndex}
            </aside>
          </div>
        )}

        {/* Center: Conversation & Composer */}
        <div className="obs-conversation flex min-w-0 flex-1 flex-col">
          <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
            <div className="mx-auto max-w-3xl space-y-6">
              {messages.length === 0 && !sending && (
                <div className="py-10">
                  <div className="aevrit-label mb-2">Ready</div>
                  <h2 className="font-display text-xl font-normal text-[var(--obs-text)]">
                    {activeId ? 'What should AEVRIT work on?' : 'Start a new session'}
                  </h2>
                  <p className="mt-1.5 text-sm text-[var(--obs-text-secondary)]">
                    Ask a question or begin a task. Available models and tools depend on your connections and settings.
                  </p>
                  <div className="mt-5 flex flex-col gap-2">
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => void send(prompt)}
                        className="rounded border border-[var(--obs-line)] bg-[var(--obs-canvas-2)] px-3.5 py-2.5 text-left text-xs text-[var(--obs-text-secondary)] transition-colors hover:border-[var(--obs-cyan)]/40 hover:text-[var(--obs-text)] cursor-pointer"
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
                      className="obs-message-user px-4 py-3"
                    >
                      <div className="aevrit-label mb-1 text-[var(--obs-cyan)]">You</div>
                      <div className="whitespace-pre-wrap break-words text-sm leading-relaxed text-[var(--obs-text)]">
                        {m.content}
                      </div>
                    </div>
                  )
                }

                return (
                  <div key={m.id} className="obs-message-response space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="aevrit-label flex items-center gap-2 text-[var(--obs-text-secondary)]">
                        <IntelligenceCoreEmblem size={14} state={m.error ? 'error' : 'standby'} />
                        AEVRIT
                      </span>
                      {m.duration_ms != null && (
                        <span className="inline-flex items-center gap-1 font-mono-tech text-[10px] text-[var(--obs-text-muted)] tabular-nums">
                          <Clock size={10} />
                          {(m.duration_ms / 1000).toFixed(1)}s
                        </span>
                      )}
                    </div>
                    {m.meta?.brief ? (
                      <BriefCard brief={m.meta.brief} onNavigate={onNavigate} refreshing={sending} onRefresh={() => void send('Give me my brief')} />
                    ) : (
                      <>
                        <FormattedResponse content={m.content || (m.error ? '—' : '…')} />
                        {m.meta?.gmail_search?.sources?.map((source, index) => source.source_url && /^https:\/\/mail\.google\.com\/mail\/u\/0\/#all\/[A-Za-z0-9_-]+$/.test(source.source_url) ? (
                          <a key={`${source.source_url}-${index}`} href={source.source_url} target="_blank" rel="noreferrer" className="block text-xs text-[var(--obs-cyan)] hover:underline">Open Gmail thread: {source.title}</a>
                        ) : null)}
                      </>
                    )}
                    {m.error && (
                      <div className="mt-2 flex items-start gap-2 rounded border border-[var(--obs-critical)]/25 bg-[var(--obs-critical-soft)] px-3 py-2 text-xs text-[var(--obs-critical)]">
                        <AlertCircle size={13} className="mt-0.5 shrink-0" />
                        <span>{m.error}</span>
                      </div>
                    )}
                  </div>
                )
              })}

              {sending && (
                <div className="obs-message-response space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="aevrit-label flex items-center gap-2 text-[var(--obs-cyan)]">
                      <Loader2 size={12} className="animate-spin" />
                      AEVRIT · LIVE RUN
                    </span>
                    {runEvents.some((e) => e.event_type === 'tool_started') && (
                      <span className="inline-flex items-center gap-1 font-mono-tech text-[10px] text-[var(--obs-cool)]">
                        <Wrench size={10} />
                        {String(
                          [...runEvents]
                            .reverse()
                            .find((e) => e.event_type === 'tool_started')?.payload.name || 'tool'
                        )}
                      </span>
                    )}
                  </div>
                  {briefData && <BriefCard brief={briefData} onNavigate={onNavigate} />}
                  {streamText ? (
                    <FormattedResponse content={streamText} />
                  ) : (
                    <p className="text-sm text-[var(--obs-text-secondary)]">
                      Hermes runtime executing… streaming events as available.
                    </p>
                  )}
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </div>

          {error && (
            <div className="mx-auto w-full max-w-3xl px-4 pb-2 sm:px-8">
              <Banner tone="error" onDismiss={() => setError(null)}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{error}</span>
                  {lastPrompt && !sending && (
                    <Button variant="secondary" size="sm" onClick={() => void send(lastPrompt)}>
                      <RotateCcw size={12} /> Retry
                    </Button>
                  )}
                </div>
              </Banner>
            </div>
          )}

          {/* Command Composer */}
          <div className="obs-chat-composer border-t border-[var(--obs-line-subtle)] bg-[var(--obs-canvas-2)] px-4 py-3 sm:px-8">
            <div className="mx-auto mb-2 flex max-w-3xl flex-wrap items-center justify-between gap-2 text-[11px]">
              <div className="flex items-center gap-1 rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] p-0.5 font-mono-tech">
                {(['auto', 'local', 'hermes'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setChatMode(m)}
                    className={`rounded px-2 py-0.5 uppercase tracking-wider transition-colors ${
                      chatMode === m
                        ? 'bg-[var(--obs-cyan)]/20 text-[var(--obs-cyan)]'
                        : 'text-[var(--obs-text-muted)] hover:text-[var(--obs-text-secondary)]'
                    }`}
                  >
                    {m === 'local' ? 'Fast Local' : m === 'hermes' ? 'Hermes Tools' : 'Auto'}
                  </button>
                ))}
              </div>
              <span className="font-mono-tech text-[var(--obs-text-muted)]">
                {localModel
                  ? `Local model available: ${localModel}`
                  : 'Local Ollama offline — local mode is blocked'}
              </span>
            </div>
            <VoiceControls onTranscript={(text) => setInput((previous) => previous.trim() ? `${previous.trim()} ${text}` : text)} onAutoSubmit={(text) => void send(text)} onNavigate={onNavigate} response={lastAssistant?.content || ''} responseId={lastAssistant?.id ?? null} sessionId={activeId} processing={sending} />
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
              {sending && activeRunId ? (
                <Button
                  variant="danger"
                  onClick={() => void handleCancelRun()}
                  loading={cancelling}
                  aria-label="Stop generation"
                  className="h-10 px-4 shrink-0"
                >
                  <Square size={13} />
                  <span className="hidden sm:inline">Stop</span>
                </Button>
              ) : (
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
              )}
            </div>
          </div>
        </div>

        {/* Right: Collapsible Context & Execution Inspector */}
        {showInspector && (
          <aside className="hidden w-64 shrink-0 border-l border-[var(--obs-line-subtle)] bg-[var(--obs-canvas-2)] p-4 xl:flex xl:flex-col xl:gap-5 overflow-y-auto">
            <Panel>
              <PanelHeader title="Execution details" />
              <dl className="space-y-1.5 text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-[var(--obs-text-muted)]">Run Status</dt>
                  <dd className="font-mono-tech text-[var(--obs-cyan)]">
                    {sending ? 'running' : latestRun?.status || 'idle'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-[var(--obs-text-muted)]">Last Duration</dt>
                  <dd className="font-mono-tech text-[var(--obs-text)] tabular-nums">
                    {lastAssistant?.duration_ms != null
                      ? `${(lastAssistant.duration_ms / 1000).toFixed(1)}s`
                      : latestRun?.duration_ms != null
                        ? `${(latestRun.duration_ms / 1000).toFixed(1)}s`
                        : '—'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-[var(--obs-text-muted)]">Tokens</dt>
                  <dd className="font-mono-tech text-[var(--obs-text)] tabular-nums">
                    {latestRun?.tokens?.total ?? '—'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-[var(--obs-text-muted)]">Hermes ID</dt>
                  <dd className="truncate font-mono-tech text-[11px] text-[var(--obs-text-muted)]">
                    {activeSession?.hermes_session_id
                      ? activeSession.hermes_session_id.slice(0, 10)
                      : 'unbound'}
                  </dd>
                </div>
              </dl>
            </Panel>

            {lastMission && (
              <Panel>
                <PanelHeader
                  title="Multi-Agent Delegation Trace"
                  actions={
                    <StatusBadge tone={lastMission.allow_stage_approvals ? 'warn' : 'ok'}>
                      {lastMission.allow_stage_approvals ? 'Stage-Only' : 'Read-Only'}
                    </StatusBadge>
                  }
                />
                <div className="space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2 font-mono-tech text-[10px] text-[var(--obs-text-muted)]">
                    <span className="truncate">{lastMission.execution_mode_used || 'coordinated'}</span>
                    <span className="tabular-nums">{lastMission.duration_ms ?? 0}ms</span>
                  </div>
                  <div className="space-y-1.5">
                    {(lastMission.delegations || []).map((d) => (
                      <div
                        key={d.id}
                        className="rounded border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)]/70 p-2 space-y-1"
                      >
                        <div className="flex items-center justify-between gap-1.5">
                          <span className="font-mono-tech text-[11px] font-medium text-[var(--obs-cyan)]">
                            {d.agent_id}
                          </span>
                          <StatusBadge
                            tone={
                              d.status === 'completed'
                                ? 'ok'
                                : d.status === 'failed'
                                  ? 'danger'
                                  : 'cool'
                            }
                          >
                            {d.status}
                          </StatusBadge>
                        </div>
                        <div className="flex flex-wrap gap-1 font-mono-tech text-[9px] text-[var(--obs-text-muted)]">
                          {(d.permitted_tools_used || []).map((t) => (
                            <span
                              key={t}
                              className="rounded border border-[var(--obs-line-subtle)] px-1 py-0.5"
                            >
                              {t}
                            </span>
                          ))}
                          {d.duration_ms != null && (
                            <span className="ml-auto tabular-nums">{d.duration_ms}ms</span>
                          )}
                        </div>
                        {d.error && (
                          <p className="text-[10px] text-[var(--obs-critical)]">{d.error}</p>
                        )}
                      </div>
                    ))}
                  </div>
                  {(lastMission.staged_approval_ids?.length ?? 0) > 0 && (
                    <button
                      type="button"
                      onClick={() => onNavigate?.('approvals')}
                      className="text-[11px] font-medium text-[var(--obs-cyan)] hover:underline cursor-pointer"
                    >
                      Open Approval Centre ({lastMission.staged_approval_ids!.length} staged) →
                    </button>
                  )}
                </div>
              </Panel>
            )}

            {runEvents.length > 0 && (
              <Panel>
                <PanelHeader title={`Live Event Stream (${runEvents.length})`} />
                <ul className="max-h-36 space-y-1 overflow-y-auto font-mono-tech text-[10px] text-[var(--obs-text-secondary)]">
                  {runEvents.slice(-10).map((ev) => (
                    <li key={ev.seq} className="flex items-center justify-between gap-2">
                      <span className="truncate text-[var(--obs-cyan)]">{ev.event_type}</span>
                      <span className="text-[var(--obs-text-muted)]">#{ev.seq}</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}

            <Panel>
              <PanelHeader title={`Approved Memory (${memoryRefs.length})`} />
              {memoryRefs.length > 0 ? (
                <ul className="space-y-1.5 text-xs">
                  {memoryRefs.map((m) => (
                    <li key={m.id} className="truncate text-[var(--obs-text-secondary)]">
                      <span className="font-mono-tech text-[var(--obs-cyan)]">{m.key}:</span> {m.value}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-[var(--obs-text-muted)]">No approved preferences loaded.</p>
              )}
            </Panel>

            <Panel>
              <PanelHeader title={`Active Skills (${skills.filter((s) => s.status === 'active').length})`} />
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
            </Panel>
          </aside>
        )}
      </div>

      <ConfirmDialog
        open={confirmDeleteId !== null}
        title="Delete conversation?"
        description="This permanently removes the conversation, its runs, and its local message history."
        confirmLabel="Delete"
        onConfirm={() => {
          if (confirmDeleteId) void deleteSession(confirmDeleteId)
        }}
        onCancel={() => setConfirmDeleteId(null)}
      />
    </div>
  )
}
