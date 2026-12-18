import { useCallback, useEffect, useState } from 'react'
import {
  api,
  type Approval,
  type Deadline,
  type FlowJob,
  type GmailStatus,
  type InboxSummary,
  type ScoredOpportunity,
} from '../lib/api'
import { type PageId } from '../components/Layout'
import { useUI } from '../lib/uiStore'
import { IntelligenceCore } from '../components/IntelligenceCore'
import { Banner, Button, LoadingState, StatusBadge, inputClass } from '../components/ui'
import {
  ArrowRight,
  ArrowUpRight,
  Briefcase,
  CalendarClock,
  CheckCircle2,
  Cpu,
  Mail,
  MessageSquare,
  ShieldAlert,
  Workflow,
} from 'lucide-react'

interface Health {
  ok: boolean
  app: string
  version: string
}

interface CalendarStatus {
  connected: boolean
  account_email?: string
}

interface AgentSession {
  id: string
  title: string
  updated_at: string
  last_status?: string | null
}

interface FlowRun {
  id: number
  job_name?: string
  status: string
  started_at: string | null
}

interface RuntimeCheck {
  available: boolean
  default_model?: string
  latency_ms?: number
  error?: string | null
}

function cleanTitle(s: string): string {
  return s.replace(/[\u034F\u200B-\u200D\uFEFF]/g, '').trim()
}

export default function Overview({
  onNavigate,
  onLaunchPrompt,
}: {
  onNavigate: (page: PageId) => void
  onLaunchPrompt: (prompt: string) => void
}) {
  const { coreState, coreDetail, lowPowerCore, setCoreStatus } = useUI()

  const [health, setHealth] = useState<Health | null>(null)
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null)
  const [summary, setSummary] = useState<InboxSummary | null>(null)
  const [deadlines, setDeadlines] = useState<Deadline[]>([])
  const [jobs, setJobs] = useState<FlowJob[]>([])
  const [runs, setRuns] = useState<FlowRun[]>([])
  const [opps, setOpps] = useState<ScoredOpportunity[]>([])
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [sessions, setSessions] = useState<AgentSession[]>([])
  const [runtime, setRuntime] = useState<RuntimeCheck | null>(null)
  const [checkingRuntime, setCheckingRuntime] = useState(false)
  const [commandInput, setCommandInput] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [hRes, gRes, cRes, jRes, rRes, oRes, aRes, sRes] = await Promise.allSettled([
        api.get<Health>('/health'),
        api.get<GmailStatus>('/gmail/auth/status'),
        api.get<CalendarStatus>('/calendar/auth/status'),
        api.get<{ jobs: FlowJob[] }>('/flow/jobs'),
        api.get<{ runs: FlowRun[] }>('/flow/runs?limit=4'),
        api.get<{ opportunities: ScoredOpportunity[] }>('/career/opportunities?limit=5'),
        api.get<{ approvals: Approval[] }>('/approvals'),
        api.get<{ sessions: AgentSession[] }>('/agent/sessions'),
      ])

      const healthVal = hRes.status === 'fulfilled' ? hRes.value : null
      if (healthVal) setHealth(healthVal)
      const gmailState = gRes.status === 'fulfilled' ? gRes.value : { connected: false }
      setGmail(gmailState)
      setCalendar(cRes.status === 'fulfilled' ? cRes.value : { connected: false })
      setJobs(jRes.status === 'fulfilled' ? jRes.value.jobs || [] : [])
      setRuns(rRes.status === 'fulfilled' ? rRes.value.runs || [] : [])
      setOpps(oRes.status === 'fulfilled' ? oRes.value.opportunities || [] : [])
      const apList = aRes.status === 'fulfilled' ? aRes.value.approvals || [] : []
      setApprovals(apList)
      setSessions(sRes.status === 'fulfilled' ? sRes.value.sessions || [] : [])

      const pendingCount = apList.filter((a) => a.status === 'pending').length
      if (!healthVal?.ok) {
        setCoreStatus('offline', 'Local backend unreachable')
      } else if (pendingCount > 0) {
        setCoreStatus('awaiting_approval', `${pendingCount} action(s) awaiting review`)
      } else {
        setCoreStatus('standby', 'Local Hermes runtime ready')
      }

      if (gmailState.connected) {
        const [sumRes, dlRes] = await Promise.allSettled([
          api.get<InboxSummary>('/gmail/summary?max_results=5'),
          api.get<{ deadlines: Deadline[] }>('/gmail/deadlines'),
        ])
        if (sumRes.status === 'fulfilled') setSummary(sumRes.value)
        if (dlRes.status === 'fulfilled') setDeadlines(dlRes.value.deadlines || [])
      } else {
        setSummary(null)
        setDeadlines([])
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setError(msg)
      setCoreStatus('error', msg)
    } finally {
      setLoading(false)
    }
  }, [setCoreStatus])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const probeHermes = async () => {
    setCheckingRuntime(true)
    setCoreStatus('processing', 'Probing Hermes runtime…')
    try {
      const res = await api.get<RuntimeCheck>('/agent/runtime')
      setRuntime(res)
      if (res.available) {
        setCoreStatus('completed', `${res.default_model || 'Hermes'} verified (${res.latency_ms ?? 0}ms)`)
      } else {
        setCoreStatus('error', res.error || 'Hermes unavailable')
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setRuntime({ available: false, error: msg })
      setCoreStatus('error', msg)
    } finally {
      setCheckingRuntime(false)
    }
  }

  const submitCommand = (e: React.FormEvent) => {
    e.preventDefault()
    const text = commandInput.trim()
    if (!text) {
      onNavigate('chat')
      return
    }
    setCommandInput('')
    onLaunchPrompt(text)
  }

  const pendingApprovals = approvals.filter((a) => a.status === 'pending')
  const enabledJobs = jobs.filter((j) => j.enabled)

  return (
    <div className="space-y-6">
      {error && <Banner tone="error">{error}</Banner>}

      {runtime && (
        <Banner tone={runtime.available ? 'success' : 'warn'} onDismiss={() => setRuntime(null)}>
          {runtime.available ? (
            <span>
              Hermes runtime verified — model{' '}
              <span className="font-mono-tech">{runtime.default_model}</span> responded in{' '}
              <span className="tabular-nums">{runtime.latency_ms ?? 0}ms</span>.
            </span>
          ) : (
            <span>Hermes runtime check failed: {runtime.error || 'unavailable'}</span>
          )}
        </Banner>
      )}

      {loading && !health ? (
        <LoadingState label="Initializing command space…" />
      ) : (
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* MAIN INTELLIGENCE & OPERATIONAL REGION (7 cols) */}
          <div className="space-y-7 lg:col-span-7">
            {/* Spatial Intelligence Core + Direct Command Bar */}
            <section className="flex flex-col items-center border-b border-slate-200/8 pb-6">
              <IntelligenceCore
                state={coreState}
                detail={coreDetail}
                lowPower={lowPowerCore}
                size={210}
              />

              <form onSubmit={submitCommand} className="mt-5 flex w-full flex-col gap-2 sm:flex-row">
                <input
                  value={commandInput}
                  onChange={(e) => setCommandInput(e.target.value)}
                  placeholder="Ask AEVRIT to synthesize briefings, evaluate roles, or draft…"
                  aria-label="Send instruction to AEVRIT"
                  className={`${inputClass} flex-1 py-2.5 text-sm`}
                />
                <Button type="submit" variant="primary" className="shrink-0">
                  Invoke <ArrowRight size={14} />
                </Button>
              </form>

              <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                <Button variant="secondary" size="sm" onClick={probeHermes} loading={checkingRuntime}>
                  <Cpu size={12} />
                  {runtime?.available ? `Hermes: ${runtime.default_model}` : 'Verify Hermes'}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    onLaunchPrompt('Summarize my recent emails and highlight urgent deadlines.')
                  }
                >
                  Brief Inbox
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    onLaunchPrompt('Review my top ranked career opportunities and recommend next steps.')
                  }
                >
                  Analyze Roles
                </Button>
                <Button variant="ghost" size="sm" onClick={() => onNavigate('chat')}>
                  <MessageSquare size={12} /> Agent Workspace
                </Button>
              </div>
            </section>

            {/* Operational Attention */}
            <section className="space-y-5">
              <div>
                <div className="mb-2.5 flex items-center justify-between border-b border-slate-200/8 pb-2">
                  <h2 className="aevrit-label flex items-center gap-2">
                    <ShieldAlert
                      size={12}
                      className={pendingApprovals.length > 0 ? 'text-[#F2BC68]' : 'text-[#647182]'}
                    />
                    Attention Required
                  </h2>
                  <button
                    type="button"
                    onClick={() => onNavigate('approvals')}
                    className="inline-flex items-center gap-1 text-xs text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
                  >
                    Approvals <ArrowUpRight size={12} />
                  </button>
                </div>

                {pendingApprovals.length > 0 ? (
                  <ul className="divide-y divide-slate-200/8">
                    {pendingApprovals.slice(0, 3).map((a) => (
                      <li
                        key={a.id}
                        className="flex items-center justify-between gap-3 py-2.5 first:pt-1"
                      >
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-[#F0F4F8]">
                            {a.payload.subject}
                          </div>
                          <div className="mt-0.5 truncate text-xs text-[#A0AAB8]">
                            To: {a.payload.to}
                          </div>
                        </div>
                        <StatusBadge tone="warn">Pending</StatusBadge>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="flex items-center gap-2 py-1 text-sm text-[#A0AAB8]">
                    <CheckCircle2 size={14} className="text-[#54D6A0] shrink-0" />
                    <span>No external actions awaiting approval.</span>
                  </div>
                )}
              </div>

              {/* Inbox Briefing */}
              <div>
                <div className="mb-2.5 flex items-center justify-between border-b border-slate-200/8 pb-2">
                  <h2 className="aevrit-label flex items-center gap-2">
                    <Mail size={12} className="text-[#71DFFF]" />
                    Inbox Briefing
                  </h2>
                  <button
                    type="button"
                    onClick={() => onNavigate('inbox')}
                    className="inline-flex items-center gap-1 text-xs text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
                  >
                    Smart Inbox <ArrowUpRight size={12} />
                  </button>
                </div>

                {summary ? (
                  <ul className="divide-y divide-slate-200/8">
                    {summary.top.slice(0, 4).map((m, i) => (
                      <li key={i} className="py-2 first:pt-0">
                        <div className="flex items-baseline justify-between gap-3">
                          <span className="truncate text-sm text-[#F0F4F8]">
                            {m.subject || '(No subject)'}
                          </span>
                          <span className="shrink-0 font-mono-tech text-[11px] text-[#647182] tabular-nums">
                            {m.date ? new Date(m.date).toLocaleDateString() : ''}
                          </span>
                        </div>
                        <div className="mt-0.5 truncate text-xs text-[#A0AAB8]">{m.from}</div>
                      </li>
                    ))}
                  </ul>
                ) : gmail?.connected ? (
                  <div className="flex items-center justify-between gap-3 py-1 text-sm text-[#A0AAB8]">
                    <span>Connected as {gmail.email}. Open Smart Inbox to read threads.</span>
                    <Button variant="secondary" size="sm" onClick={() => onNavigate('inbox')}>
                      Open Inbox
                    </Button>
                  </div>
                ) : (
                  <div className="flex items-center justify-between gap-3 py-1 text-sm text-[#A0AAB8]">
                    <span>Gmail is disconnected.</span>
                    <Button variant="secondary" size="sm" onClick={() => onNavigate('connect')}>
                      Connect
                    </Button>
                  </div>
                )}
              </div>

              {/* Deadlines */}
              {deadlines.length > 0 && (
                <div>
                  <div className="mb-2.5 flex items-center justify-between border-b border-slate-200/8 pb-2">
                    <h2 className="aevrit-label flex items-center gap-2">
                      <CalendarClock size={12} className="text-[#F2BC68]" />
                      Upcoming Deadlines
                    </h2>
                    <button
                      type="button"
                      onClick={() => onNavigate('calendar')}
                      className="inline-flex items-center gap-1 text-xs text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
                    >
                      Calendar <ArrowUpRight size={12} />
                    </button>
                  </div>
                  <ul className="divide-y divide-slate-200/8">
                    {deadlines.slice(0, 4).map((d, idx) => (
                      <li
                        key={d.id ?? idx}
                        className="flex items-center justify-between gap-3 py-2 first:pt-0"
                      >
                        <div className="min-w-0">
                          <div className="truncate text-sm text-[#F0F4F8]">{d.title}</div>
                          {d.company && (
                            <div className="truncate text-xs text-[#A0AAB8]">{d.company}</div>
                          )}
                        </div>
                        <StatusBadge tone="warn">{d.deadline || d.date || 'Upcoming'}</StatusBadge>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          </div>

          {/* CONTEXTUAL INTELLIGENCE RAIL (5 cols) */}
          <aside className="space-y-7 lg:col-span-5 lg:border-l lg:border-slate-200/8 lg:pl-8">
            {/* Ranked Opportunities */}
            <section>
              <div className="mb-3 flex items-center justify-between border-b border-slate-200/8 pb-2">
                <h2 className="aevrit-label flex items-center gap-2">
                  <Briefcase size={12} className="text-[#71DFFF]" />
                  Ranked Opportunities
                </h2>
                <button
                  type="button"
                  onClick={() => onNavigate('career')}
                  className="inline-flex items-center gap-1 text-xs text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
                >
                  Career <ArrowUpRight size={12} />
                </button>
              </div>
              {opps.length > 0 ? (
                <ul className="space-y-3.5">
                  {opps.slice(0, 4).map((o) => {
                    const pct = Math.round(o.score.total * 100)
                    return (
                      <li key={o.id} className="space-y-1.5">
                        <div className="flex items-baseline justify-between gap-3">
                          <span className="truncate text-sm text-[#F0F4F8]">
                            {cleanTitle(o.title)}
                          </span>
                          <span className="shrink-0 font-mono-tech text-xs text-[#71DFFF] tabular-nums">
                            {pct}%
                          </span>
                        </div>
                        <div className="flex items-center justify-between gap-3">
                          <span className="truncate text-xs text-[#647182]">
                            {o.company || o.source}
                          </span>
                          <div className="h-[3px] w-24 overflow-hidden rounded-full bg-[#151D27] shrink-0">
                            <div
                              className="h-full bg-[#71DFFF]"
                              style={{ width: `${Math.min(100, pct)}%` }}
                            />
                          </div>
                        </div>
                      </li>
                    )
                  })}
                </ul>
              ) : (
                <p className="text-sm text-[#647182]">
                  No opportunities ranked yet. Run discovery in Career Intelligence.
                </p>
              )}
            </section>

            {/* Recent Conversations */}
            <section>
              <div className="mb-2.5 flex items-center justify-between border-b border-slate-200/8 pb-2">
                <h2 className="aevrit-label flex items-center gap-2">
                  <MessageSquare size={12} className="text-[#A0AAB8]" />
                  Recent Conversations
                </h2>
                <button
                  type="button"
                  onClick={() => onNavigate('chat')}
                  className="inline-flex items-center gap-1 text-xs text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
                >
                  Workspace <ArrowUpRight size={12} />
                </button>
              </div>
              {sessions.length > 0 ? (
                <ul className="divide-y divide-slate-200/8">
                  {sessions.slice(0, 4).map((s) => (
                    <li key={s.id}>
                      <button
                        type="button"
                        onClick={() => onNavigate('chat')}
                        className="flex w-full items-center justify-between gap-3 py-2 text-left text-xs hover:text-[#71DFFF] transition-colors cursor-pointer"
                      >
                        <span className="truncate text-[#F0F4F8]">{s.title}</span>
                        <span className="shrink-0 font-mono-tech text-[11px] text-[#647182] tabular-nums">
                          {new Date(s.updated_at).toLocaleDateString()}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-[#647182]">No conversations yet.</p>
              )}
            </section>

            {/* Recent Automation Outcomes */}
            <section>
              <div className="mb-2.5 flex items-center justify-between border-b border-slate-200/8 pb-2">
                <h2 className="aevrit-label flex items-center gap-2">
                  <Workflow size={12} className="text-[#A0AAB8]" />
                  Automation ({enabledJobs.length}/{jobs.length})
                </h2>
                <button
                  type="button"
                  onClick={() => onNavigate('flow')}
                  className="inline-flex items-center gap-1 text-xs text-[#A0AAB8] hover:text-[#71DFFF] cursor-pointer"
                >
                  Mission Control <ArrowUpRight size={12} />
                </button>
              </div>
              {runs.length > 0 ? (
                <ul className="divide-y divide-slate-200/8 text-xs">
                  {runs.slice(0, 4).map((r) => (
                    <li key={r.id} className="flex items-center justify-between gap-2 py-2 first:pt-0">
                      <span className="truncate text-[#F0F4F8]">{r.job_name || `Run #${r.id}`}</span>
                      <StatusBadge
                        tone={
                          r.status === 'success'
                            ? 'ok'
                            : r.status === 'failed' || r.status === 'interrupted'
                              ? 'danger'
                              : 'neutral'
                        }
                      >
                        {r.status}
                      </StatusBadge>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-[#647182]">
                  Calendar: {calendar?.connected ? 'Connected (read-only)' : 'Disconnected'}
                </p>
              )}
            </section>
          </aside>
        </div>
      )}
    </div>
  )
}
