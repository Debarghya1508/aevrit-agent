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
import { AnimatedNumber, SpotlightCard, StaggerGrid, StaggerItem } from '../components/motion'
import { Banner, Button, LoadingState, StatusBadge, Panel, PanelHeader, ProgressBar, EmptyState } from '../components/ui'
import {
  ArrowRight,
  ArrowUpRight,
  AudioLines,
  Briefcase,
  CalendarClock,
  CheckCircle2,
  Cpu,
  Mail,
  MessageSquare,
  ShieldAlert,
  Workflow,
  Zap,
} from 'lucide-react'

interface Health {
  ok: boolean
  app: string
  version: string
}

interface CalendarStatus {
  connected: boolean
  account_email?: string
  can_write_events?: boolean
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

function formatDate(d: string | null | undefined): string {
  if (!d) return ''
  const dt = new Date(d)
  return Number.isNaN(dt.getTime()) ? d : dt.toLocaleDateString()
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
  const [approvalsLocked, setApprovalsLocked] = useState(false)
  const [approvalSessionMissing, setApprovalSessionMissing] = useState(false)
  const [availability, setAvailability] = useState({ jobs: false, runs: false, opportunities: false, sessions: false })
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
      const [hRes, gRes, cRes, jRes, rRes, oRes, aRes, sRes, authRes] = await Promise.allSettled([
        api.get<Health>('/health'),
        api.get<GmailStatus>('/gmail/auth/status'),
        api.get<CalendarStatus>('/calendar/auth/status'),
        api.get<{ jobs: FlowJob[] }>('/flow/jobs'),
        api.get<{ runs: FlowRun[] }>('/flow/runs?limit=4'),
        api.get<{ opportunities: ScoredOpportunity[] }>('/career/opportunities?limit=5'),
        api.get<{ approvals: Approval[] }>('/approvals'),
        api.get<{ sessions: AgentSession[] }>('/agent/sessions'),
        api.get<{ valid: boolean }>('/human/session/status'),
      ])

      const healthVal = hRes.status === 'fulfilled' ? hRes.value : null
      setHealth(healthVal)
      const gmailState = gRes.status === 'fulfilled' ? gRes.value : null
      setGmail(gmailState)
      setCalendar(cRes.status === 'fulfilled' ? cRes.value : null)
      setAvailability({ jobs: jRes.status === 'fulfilled', runs: rRes.status === 'fulfilled', opportunities: oRes.status === 'fulfilled', sessions: sRes.status === 'fulfilled' })
      setJobs(jRes.status === 'fulfilled' ? jRes.value.jobs || [] : [])
      setRuns(rRes.status === 'fulfilled' ? rRes.value.runs || [] : [])
      setOpps(oRes.status === 'fulfilled' ? (oRes.value.opportunities || []).filter(o => o.source !== 'synthetic_fixture' && o.score) : [])
      const apList = aRes.status === 'fulfilled' ? aRes.value.approvals || [] : []
      setApprovals(apList)
      setApprovalsLocked(aRes.status === 'rejected')
      setApprovalSessionMissing(aRes.status === 'rejected' && authRes.status === 'fulfilled' && !authRes.value.valid)
      setSessions(sRes.status === 'fulfilled' ? sRes.value.sessions || [] : [])

      const pendingCount = apList.filter((a) => a.status === 'pending').length
      if (!healthVal?.ok) {
        setCoreStatus('offline', 'Local backend unreachable')
      } else if (pendingCount > 0) {
        setCoreStatus('awaiting_approval', `${pendingCount} action(s) awaiting review`)
      } else {
        setCoreStatus('standby', 'Backend available')
      }

      if (gmailState?.connected) {
        const [sumRes, dlRes] = await Promise.allSettled([
          api.get<InboxSummary>('/gmail/summary?max_results=5'),
          api.get<{ deadlines: Deadline[] }>('/gmail/deadlines'),
        ])
        setSummary(sumRes.status === 'fulfilled' ? sumRes.value : null)
        setDeadlines(dlRes.status === 'fulfilled' ? dlRes.value.deadlines || [] : [])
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
      return
    }
    setCommandInput('')
    onLaunchPrompt(text)
  }

  const pendingApprovals = approvals.filter((a) => a.status === 'pending')
  const enabledJobs = jobs.filter((j) => j.enabled)

  if (loading && !health) {
    return <LoadingState label="Initializing command space…" />
  }

  return (
    <div className="space-y-6 animate-slide-up">
      {error && <Banner tone="error">{error}</Banner>}

      {runtime && (
        <Banner tone={runtime.available ? 'success' : 'warn'} onDismiss={() => setRuntime(null)}>
          {runtime.available ? (
            <>
              Hermes runtime verified — model{' '}
              <span className="font-mono-tech">{runtime.default_model}</span> responded in{' '}
              <span className="tabular-nums">{runtime.latency_ms ?? 0}ms</span>.
            </>
          ) : (
            <>Hermes runtime check failed: {runtime.error || 'unavailable'}</>
          )}
        </Banner>
      )}

      <section className="obs-command-hero" aria-labelledby="command-title">
        <div className="obs-command-content">
          <p className="obs-command-date">{new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}</p>
          <h1 id="command-title">Your intelligence.<br /><span>In focus.</span></h1>
          <p className="obs-command-description">One place to ask, plan, and act on the work that matters.</p>
          <form onSubmit={submitCommand} className="obs-command-composer">
            <textarea rows={2} value={commandInput} onChange={e => setCommandInput(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}
              placeholder="What would you like to work on?" aria-label="Send instruction to AEVRIT" />
            <div className="obs-composer-actions">
              <span>Shift + Enter for a new line</span>
              <Button type="submit" variant="primary" disabled={!commandInput.trim()}>Ask AEVRIT <ArrowRight size={17} /></Button>
            </div>
          </form>
          <div className="obs-command-shortcuts">
            <Button variant="secondary" size="sm" onClick={() => onNavigate('chat')}><AudioLines size={14} /> Open voice workspace</Button>
            <Button variant="secondary" size="sm" onClick={() => onLaunchPrompt('Give me my brief')}> <Zap size={14} /> Give me my brief</Button>
            <Button variant="ghost" size="sm" onClick={() => onNavigate('inbox')}><Mail size={14} /> Check important emails</Button>
            <Button variant="ghost" size="sm" onClick={() => onNavigate('calendar')}><CalendarClock size={14} /> My schedule</Button>
            <Button variant="ghost" size="sm" onClick={() => onNavigate('career')}><Briefcase size={14} /> Find opportunities</Button>
          </div>
        </div>
        <div className="obs-command-core">
          <IntelligenceCore state={coreState} detail={coreDetail} lowPower={lowPowerCore} size={240} />
          <Button variant="ghost" size="sm" onClick={probeHermes} loading={checkingRuntime}><Cpu size={13} /> {runtime?.available ? `Hermes: ${runtime.default_model}` : 'Check AI runtime'}</Button>
        </div>
      </section>
      {/* Cinematic KPI Strip */}
      <StaggerGrid className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StaggerItem>
          <SpotlightCard padding="sm" onClick={() => onNavigate('approvals')}>
            <div className="aevrit-label">Pending Approvals</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <AnimatedNumber
                value={approvalsLocked ? 0 : pendingApprovals.length}
                className="font-display text-2xl font-semibold text-[var(--obs-text)]"
              />
              <StatusBadge tone={approvalsLocked ? 'warn' : pendingApprovals.length > 0 ? 'warn' : 'ok'}>
                {approvalsLocked ? 'Locked' : pendingApprovals.length > 0 ? 'Review' : 'Clear'}
              </StatusBadge>
            </div>
          </SpotlightCard>
        </StaggerItem>
        <StaggerItem>
          <SpotlightCard padding="sm" onClick={() => onNavigate('career')}>
            <div className="aevrit-label">Ranked Opportunities</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <AnimatedNumber value={opps.length} className="font-display text-2xl font-semibold text-[var(--obs-text)]" />
              <span className="font-mono-tech text-[10px] text-[var(--obs-cyan)]">ATS</span>
            </div>
          </SpotlightCard>
        </StaggerItem>
        <StaggerItem>
          <SpotlightCard padding="sm" onClick={() => onNavigate('flow')}>
            <div className="aevrit-label">Active Flows</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <div className="font-display text-2xl font-semibold tabular-nums text-[var(--obs-text)]">
                <AnimatedNumber value={enabledJobs.length} />
                <span className="text-sm font-normal text-[var(--obs-text-muted)]">/{jobs.length}</span>
              </div>
              <span className="font-mono-tech text-[10px] text-[var(--obs-ok)]">CRON</span>
            </div>
          </SpotlightCard>
        </StaggerItem>
        <StaggerItem>
          <SpotlightCard padding="sm" onClick={() => onNavigate('chat')}>
            <div className="aevrit-label">Agent Sessions</div>
            <div className="mt-1.5 flex items-baseline justify-between">
              <AnimatedNumber value={sessions.length} className="font-display text-2xl font-semibold text-[var(--obs-text)]" />
              <span className="font-mono-tech text-[10px] text-[var(--obs-cool)]">HERMES</span>
            </div>
          </SpotlightCard>
        </StaggerItem>
      </StaggerGrid>

      <div className="obs-home-section-heading"><div><h2>Today at a glance</h2><p>Recent information from your connected workspaces.</p></div><Button variant="secondary" size="sm" loading={loading} onClick={() => void loadAll()}>Refresh overview</Button></div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 obs-home-content">
        <div className="space-y-6 lg:col-span-7">
          {/* Operational Attention */}
          <section className="space-y-5">
            <Panel>
              <PanelHeader
                title="Attention Required"
                icon={<ShieldAlert size={12} className={pendingApprovals.length > 0 ? 'text-[var(--obs-warn)]' : 'text-[var(--obs-text-muted)]'} />}
                actions={
                  <button
                    type="button"
                    onClick={() => onNavigate('approvals')}
                    className="inline-flex items-center gap-1 text-xs text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
                  >
                    Approvals <ArrowUpRight size={12} />
                  </button>
                }
              />
              {approvalsLocked ? (
                <div className="flex flex-wrap items-center justify-between gap-2 py-1 text-sm text-[var(--obs-text-secondary)]">
                  <span>{approvalSessionMissing ? 'Approval Centre session required to view pending actions.' : 'Approval status is unavailable. Open Approval Centre to check.'}</span>
                  <Button variant="secondary" size="sm" onClick={() => onNavigate('approvals')}>
                    Open Approvals
                  </Button>
                </div>
              ) : pendingApprovals.length > 0 ? (
                <ul className="divide-y divide-[var(--obs-line-subtle)]">
                  {pendingApprovals.slice(0, 3).map((a) => (
                    <li key={a.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-1">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-[var(--obs-text)]">
                          {a.payload.subject || a.action_type.replaceAll('_', ' ')}
                        </div>
                        <div className="mt-0.5 truncate text-xs text-[var(--obs-text-secondary)]">
                          {a.payload.to ? `To: ${a.payload.to}` : 'Review the proposed action'}
                        </div>
                      </div>
                      <StatusBadge tone="warn">Pending</StatusBadge>
                    </li>
                  ))}
                </ul>
              ) : (
                <div className="flex items-center gap-2 py-1 text-sm text-[var(--obs-text-secondary)]">
                  <CheckCircle2 size={14} className="text-[var(--obs-ok)] shrink-0" />
                  <span>No external actions awaiting approval.</span>
                </div>
              )}
            </Panel>

            {/* Inbox Briefing */}
            <Panel>
              <PanelHeader
                title="Inbox Briefing"
                icon={<Mail size={12} className="text-[var(--obs-cyan)]" />}
                actions={
                  <button
                    type="button"
                    onClick={() => onNavigate('inbox')}
                    className="inline-flex items-center gap-1 text-xs text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
                  >
                    Smart Inbox <ArrowUpRight size={12} />
                  </button>
                }
              />
              {summary && summary.top.length > 0 ? (
                <ul className="divide-y divide-[var(--obs-line-subtle)]">
                  {summary.top.slice(0, 4).map((m, i) => (
                    <li key={i} className="py-2 first:pt-0">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="truncate text-sm text-[var(--obs-text)]">
                          {m.subject || '(No subject)'}
                        </span>
                        <span className="shrink-0 font-mono-tech text-[11px] text-[var(--obs-text-muted)] tabular-nums">
                          {formatDate(m.date)}
                        </span>
                      </div>
                      <div className="mt-0.5 truncate text-xs text-[var(--obs-text-secondary)]">{m.from}</div>
                    </li>
                  ))}
                </ul>
              ) : summary ? (
                <p className="text-sm text-[var(--obs-text-secondary)]">No recent messages in this summary.</p>
              ) : gmail?.connected ? (
                <div className="flex items-center justify-between gap-3 py-1 text-sm text-[var(--obs-text-secondary)]">
                  <span>Connected. Inbox summary unavailable. Open Smart Inbox to retry.</span>
                  <Button variant="secondary" size="sm" onClick={() => onNavigate('inbox')}>
                    Open Inbox
                  </Button>
                </div>
              ) : (
                <div className="flex items-center justify-between gap-3 py-1 text-sm text-[var(--obs-text-secondary)]">
                  <span>{gmail ? 'Gmail is disconnected.' : 'Gmail status is unavailable.'}</span>
                  <Button variant="secondary" size="sm" onClick={() => onNavigate('connect')}>
                    Connect
                  </Button>
                </div>
              )}
            </Panel>

            {/* Deadlines */}
            {deadlines.length > 0 && (
              <Panel>
                <PanelHeader
                  title="Deadline mentions in email"
                  subtitle="Message dates are shown when no deadline has been extracted."
                  icon={<CalendarClock size={12} className="text-[var(--obs-warn)]" />}
                  actions={
                    <button
                      type="button"
                      onClick={() => onNavigate('calendar')}
                      className="inline-flex items-center gap-1 text-xs text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
                    >
                      Calendar <ArrowUpRight size={12} />
                    </button>
                  }
                />
                <ul className="divide-y divide-[var(--obs-line-subtle)]">
                  {deadlines.slice(0, 4).map((d, idx) => (
                    <li key={d.id ?? d.message_id ?? idx} className="flex items-center justify-between gap-3 py-2 first:pt-0">
                      <div className="min-w-0">
                        <div className="truncate text-sm text-[var(--obs-text)]">
                          {cleanTitle(d.title || d.subject || d.context || 'Deadline mentioned in email')}
                        </div>
                        {(d.company || d.from) && (
                          <div className="truncate text-xs text-[var(--obs-text-secondary)]">
                            {d.company || d.from}
                          </div>
                        )}
                      </div>
                      <StatusBadge tone="warn" className="shrink-0">
                        {d.deadline ? `Due ${formatDate(d.deadline)}` : d.date ? `Email ${formatDate(d.date)}` : 'Date unknown'}
                      </StatusBadge>
                    </li>
                  ))}
                </ul>
              </Panel>
            )}
          </section>
        </div>

        {/* CONTEXTUAL INTELLIGENCE RAIL (5 cols) */}
        <aside className="space-y-6 lg:col-span-5 lg:border-l lg:border-[var(--obs-line-subtle)] lg:pl-6">
          {/* Ranked Opportunities */}
          <Panel>
            <PanelHeader
              title="Ranked Opportunities"
              icon={<Briefcase size={12} className="text-[var(--obs-cyan)]" />}
              actions={
                <button
                  type="button"
                  onClick={() => onNavigate('career')}
                  className="inline-flex items-center gap-1 text-xs text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
                >
                  Career <ArrowUpRight size={12} />
                </button>
              }
            />
            {opps.length > 0 ? (
              <ul className="space-y-3">
                {opps.slice(0, 4).map((o) => {
                  const pct = Math.round(o.score.total * 100)
                  return (
                    <li key={o.id} className="space-y-1.5">
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="truncate text-sm text-[var(--obs-text)]">
                          {cleanTitle(o.title)}
                        </span>
                        <span className="shrink-0 font-mono-tech text-xs text-[var(--obs-cyan)] tabular-nums">
                          {pct}%
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <span className="min-w-0 flex-1 truncate text-xs text-[var(--obs-text-muted)]">
                          {o.company || o.source}
                        </span>
                        <ProgressBar value={pct} max={100} className="w-20 shrink-0" />
                      </div>
                    </li>
                  )
                })}
              </ul>
            ) : (
              <EmptyState
                icon={<Briefcase size={24} />}
                title={availability.opportunities ? "No opportunities ranked" : "Opportunities unavailable"}
                description="Run discovery in Career Intelligence to populate your ranked list."
              />
            )}
          </Panel>

          {/* Recent Conversations */}
          <Panel>
            <PanelHeader
              title="Recent Conversations"
              icon={<MessageSquare size={12} className="text-[var(--obs-text-muted)]" />}
              actions={
                <button
                  type="button"
                  onClick={() => onNavigate('chat')}
                  className="inline-flex items-center gap-1 text-xs text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
                >
                  Workspace <ArrowUpRight size={12} />
                </button>
              }
            />
            {sessions.length > 0 ? (
              <ul className="divide-y divide-[var(--obs-line-subtle)]">
                {sessions.slice(0, 4).map((s) => (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => onNavigate('chat')}
                      className="flex w-full items-center justify-between gap-3 py-2 text-left text-xs hover:text-[var(--obs-cyan)] transition-colors cursor-pointer"
                    >
                      <span className="truncate text-[var(--obs-text)]">{s.title}</span>
                      <span className="shrink-0 font-mono-tech text-[11px] text-[var(--obs-text-muted)] tabular-nums">
                        {formatDate(s.updated_at)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={<MessageSquare size={24} />}
                title={availability.sessions ? "No conversations yet" : "Conversation history unavailable"}
                description="Start a session in Agent Workspace to begin."
              />
            )}
          </Panel>

          {/* Recent Automation Outcomes */}
          <Panel>
            <PanelHeader
              title={availability.jobs ? `Automation (${enabledJobs.length}/${jobs.length})` : "Automation unavailable"}
              icon={<Workflow size={12} className="text-[var(--obs-text-muted)]" />}
              actions={
                <button
                  type="button"
                  onClick={() => onNavigate('flow')}
                  className="inline-flex items-center gap-1 text-xs text-[var(--obs-text-secondary)] hover:text-[var(--obs-cyan)] cursor-pointer"
                >
                  Mission Control <ArrowUpRight size={12} />
                </button>
              }
            />
            {runs.length > 0 ? (
              <ul className="divide-y divide-[var(--obs-line-subtle)] text-xs">
                {runs.slice(0, 4).map((r) => (
                  <li key={r.id} className="flex items-center justify-between gap-2 py-2 first:pt-0">
                    <span className="truncate text-[var(--obs-text)]">{r.job_name || `Run #${r.id}`}</span>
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
              <p className="text-xs text-[var(--obs-text-muted)]">
                {availability.runs ? 'No recent automation runs.' : 'Run history unavailable.'}
              </p>
            )}
          </Panel>

          {/* System Status Card */}
          <Panel elevated className="bg-[var(--obs-elevated)] border-[var(--obs-line)]">
            <PanelHeader title="System Status" icon={<Zap size={12} className="text-[var(--obs-cyan)]" />} />
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="text-[var(--obs-text-secondary)]">Backend</span>
                <span className={`font-mono-tech ${health?.ok ? 'text-[var(--obs-ok)]' : 'text-[var(--obs-critical)]'}`}>
                  {health?.ok ? `v${health.version}` : 'OFFLINE'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--obs-text-secondary)]">Gmail</span>
                <span className={`font-mono-tech ${gmail?.connected ? 'text-[var(--obs-ok)]' : 'text-[var(--obs-text-muted)]'}`}>
                  {gmail ? (gmail.connected ? 'Connected' : 'Disconnected') : 'Unavailable'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--obs-text-secondary)]">Calendar</span>
                <span className={`font-mono-tech ${calendar?.connected ? 'text-[var(--obs-ok)]' : 'text-[var(--obs-text-muted)]'}`}>
                  {calendar ? (calendar.connected ? 'Connected' : 'Disconnected') : 'Unavailable'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--obs-text-secondary)]">Core</span>
                <span className="font-mono-tech text-[var(--obs-cyan)]">{coreState.toUpperCase()}</span>
              </div>
              {lowPowerCore && (
                <div className="flex items-center gap-1.5 text-xs text-[var(--obs-warn)]">
                  <Zap size={10} /> Low-power mode active
                </div>
              )}
            </div>
          </Panel>
        </aside>
      </div>
    </div>
  )
}
