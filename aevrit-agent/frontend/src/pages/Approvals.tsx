/** Split-Pane Approval Centre — hard-gated human review, inline edit & approve, Reject + Teach, and live SSE logs. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  api,
  type Approval,
  type ApprovalEventItem,
  type GmailStatus,
  type ResumeTailoringMeta,
  type RuntimeConfigData,
} from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  Input,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
} from '../components/ui'
import { RadialScoreGauge, useToast } from '../components/motion'
import {
  AlertCircle,
  BookOpen,
  Check,
  CheckCircle2,
  Edit3,
  FileText,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  UserCheck,
  X,
} from 'lucide-react'

const AGENT_FILTER_OPTIONS = ['all', 'professor_email', 'followup_email', 'job_apply', 'system_action'] as const
const PRIORITY_FILTER_OPTIONS = ['all', 'urgent', 'high', 'normal', 'low'] as const
const STATUS_FILTER_OPTIONS = ['all', 'pending', 'approved', 'executing', 'succeeded', 'needs_human_handoff', 'rejected', 'failed'] as const

const STEPPER_STAGES = [
  { key: 'pending', label: 'Pending' },
  { key: 'approved', label: 'Approved' },
  { key: 'queued', label: 'Queued' },
  { key: 'executing', label: 'Executing' },
  { key: 'terminal', label: 'Done' },
] as const

function stageIndexForStatus(status: string): number {
  if (status === 'pending') return 0
  if (status === 'approved') return 1
  if (status === 'queued') return 2
  if (status === 'executing') return 3
  return 4
}

export default function Approvals() {
  const { pushToast } = useToast()
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [runtimeCfg, setRuntimeCfg] = useState<RuntimeConfigData | null>(null)
  const [humanSession, setHumanSession] = useState<{ valid: boolean; account_email?: string } | null>(null)
  const [checkingSession, setCheckingSession] = useState(false)

  // Filters
  const [agentFilter, setAgentFilter] = useState<string>('all')
  const [priorityFilter, setPriorityFilter] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')

  // Selection & inline editing
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editSubject, setEditSubject] = useState('')
  const [editTo, setEditTo] = useState('')
  const [editBody, setEditBody] = useState('')
  const [dirty, setDirty] = useState(false)

  // Reject + Teach Agent modal
  const [rejectModalOpen, setRejectModalOpen] = useState(false)
  const [rejectFeedback, setRejectFeedback] = useState('')
  const [teachAgent, setTeachAgent] = useState(true)

  // Live SSE events
  const [events, setEvents] = useState<ApprovalEventItem[]>([])
  const eventSourceRef = useRef<EventSource | null>(null)
  const logEndRef = useRef<HTMLDivElement | null>(null)

  const [busy, setBusy] = useState(false)
  const [showPdfPreview, setShowPdfPreview] = useState(false)
  const [lightboxUrl, setLightboxUrl] = useState<{ url: string; filename: string } | null>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [events.length])

  const selected = approvals.find((a) => a.id === selectedId) || approvals[0] || null

  const checkHumanSession = useCallback(async () => {
    setCheckingSession(true)
    try {
      const res = await api.get<{ valid: boolean; account_email?: string }>('/human/session/status')
      setHumanSession(res)
    } catch {
      setHumanSession({ valid: false })
    } finally {
      setCheckingSession(false)
    }
  }, [])

  const initHumanSession = useCallback(async () => {
    setCheckingSession(true)
    setErr('')
    try {
      const gmail_status = await api.get<GmailStatus>('/gmail/auth/status')
      await api.post<{ expires_in: number }>('/human/session/init', { gmail_status })
      await checkHumanSession()
    } catch (e) {
      const detail = e instanceof Error ? e.message : ''
      setErr(
        detail
          ? `Human session initialization failed: ${detail}`
          : 'Human session initialization failed. Ensure Gmail is connected or retry browser authentication.'
      )
    } finally {
      setCheckingSession(false)
    }
  }, [checkHumanSession])

  const loadApprovals = useCallback(async () => {
    try {
      const params = new URLSearchParams()
      if (agentFilter !== 'all') params.set('agent_type', agentFilter)
      if (priorityFilter !== 'all') params.set('priority', priorityFilter)
      if (statusFilter !== 'all') params.set('status', statusFilter)
      const qs = params.toString()
      const res = await api.get<{ approvals: Approval[]; runtime_config?: RuntimeConfigData }>(
        `/approvals${qs ? `?${qs}` : ''}`
      )
      setApprovals(res.approvals || [])
      if (res.runtime_config) setRuntimeCfg(res.runtime_config)
    } catch (e) {
      const text = e instanceof Error ? e.message : String(e)
      if (!text.includes('401') && !text.toLowerCase().includes('human authorization')) {
        setErr(text)
      }
    }
  }, [agentFilter, priorityFilter, statusFilter])

  useEffect(() => {
    void loadApprovals()
    void checkHumanSession()
  }, [loadApprovals, checkHumanSession])

  // Sync editor fields when selected approval changes
  useEffect(() => {
    if (!selected) return
    setEditSubject(String(selected.payload?.subject || ''))
    setEditTo(String(selected.payload?.to || selected.recipient || ''))
    setEditBody(String(selected.payload?.body || ''))
    setDirty(false)
  }, [selected?.id, selected?.payload_hash])

  // Subscribe to SSE live event stream for selected approval
  useEffect(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close()
      eventSourceRef.current = null
    }
    if (!selected?.id || !humanSession?.valid) {
      setEvents([])
      return
    }
    const id = selected.id
    setEvents([])
    try {
      const es = new EventSource(`/api/approvals/${id}/stream`, { withCredentials: true })
      eventSourceRef.current = es
      es.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data) as ApprovalEventItem
          setEvents((prev) => (prev.some((p) => p.id === parsed.id) ? prev : [...prev, parsed]))
        } catch {
          // ignore malformed keepalives
        }
      }
      es.onerror = () => {
        es.close()
      }
    } catch {
      // Fallback: leave empty if EventSource unsupported
    }
    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
    }
  }, [selected?.id, humanSession?.valid])

  const saveInlineEdit = async () => {
    if (!selected) return
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      await api.patch(`/approvals/${selected.id}`, {
        payload: { to: editTo, subject: editSubject, body: editBody },
      })
      setDirty(false)
      setMsg('Draft updated. Canonical payload hash recomputed and prior token invalidated.')
      pushToast({ title: 'Draft saved', description: 'Payload hash recomputed & prior token cleared.', tone: 'success' })
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const editAndApprove = async () => {
    if (!selected) return
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      await api.post(`/approvals/${selected.id}/edit-and-approve`, {
        payload: { to: editTo, subject: editSubject, body: editBody },
      })
      setDirty(false)
      setMsg('Draft atomically updated, approved, and signed with a fresh HMAC token.')
      pushToast({ title: 'Edited & Approved', description: 'Fresh HMAC approval token signed.', tone: 'success' })
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const approveAndExecute = async () => {
    if (!selected) return
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      if (selected.status === 'pending') {
        await api.post(`/approvals/${selected.id}/decision`, { decision: 'approve' })
      }
      const res = await api.post<{ executed: boolean; dry_run?: boolean }>(`/approvals/${selected.id}/execute`)
      setMsg(
        res.dry_run
          ? `Approval ${selected.id.slice(0, 8)} simulated successfully (DRY_RUN=true).`
          : `Approval ${selected.id.slice(0, 8)} approved and executed.`
      )
      pushToast({
        title: res.dry_run ? 'DRY_RUN Simulation Complete' : 'Action Executed',
        description: `Approval ${selected.id.slice(0, 8)} processed.`,
        tone: res.dry_run ? 'info' : 'success',
      })
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const confirmReject = async () => {
    if (!selected) return
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      await api.post(`/approvals/${selected.id}/decision`, {
        decision: 'reject',
        user_feedback: rejectFeedback.trim() || undefined,
        teach_agent: teachAgent && Boolean(rejectFeedback.trim()),
      })
      setRejectModalOpen(false)
      setRejectFeedback('')
      setMsg(
        teachAgent && rejectFeedback.trim()
          ? 'Rejected and saved feedback into agent memory.'
          : 'Approval rejected.'
      )
      pushToast({
        title: 'Approval rejected',
        description: teachAgent && rejectFeedback.trim() ? 'Feedback saved to agent memory.' : undefined,
        tone: 'warn',
      })
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const statusTone = (status: string) => {
    if (status === 'succeeded' || status === 'completed' || status === 'approved') return 'ok'
    if (status === 'pending' || status === 'needs_human_handoff' || status === 'executing') return 'warn'
    if (status === 'rejected' || status === 'failed') return 'danger'
    return 'neutral'
  }

  const groundedSources = Array.isArray(selected?.payload?.grounded_sources)
    ? selected.payload.grounded_sources
    : []

  const screenshots = Array.isArray(selected?.execution_result?.screenshot_paths)
    ? selected.execution_result.screenshot_paths
    : []
  const resumeTailoring = (selected?.payload?.resume_tailoring || null) as ResumeTailoringMeta | null

  const toggleResumeVariant = async (useTailored: boolean) => {
    if (!selected || !resumeTailoring) return
    const nextPath = useTailored ? resumeTailoring.pdf_path : resumeTailoring.base_pdf_path
    if (!nextPath) return
    const pathKey =
      (selected.agent_type || selected.action_type) === 'professor_email'
        ? 'attachment_path'
        : 'resume_pdf_path'
    const nextPayload: Record<string, unknown> = {
      ...(selected.payload || {}),
      [pathKey]: nextPath,
      resume_tailoring: {
        ...resumeTailoring,
        using_tailored_pdf: useTailored,
      },
    }
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      await api.patch(`/approvals/${selected.id}`, { payload: nextPayload })
      setMsg(
        useTailored
          ? 'Switched to tailored 1-page PDF (payload_hash recomputed; prior token cleared).'
          : 'Switched to base master PDF (payload_hash recomputed; prior token cleared).'
      )
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const retailorPreview = async () => {
    if (!selected) return
    setBusy(true)
    setErr('')
    setMsg('')
    try {
      const res = await api.post<{ resume_tailoring: ResumeTailoringMeta }>(
        '/resumes/tailor-preview',
        { approval_id: selected.id }
      )
      setMsg(
        `Resume tailoring refreshed: ${res.resume_tailoring.status}` +
          (res.resume_tailoring.page_count ? ` (${res.resume_tailoring.page_count}p)` : '')
      )
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Approval Centre"
        subtitle="Cryptographically gated human-in-the-loop review with inline editing, citation checks, and live SSE execution logs."
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={runtimeCfg?.dry_run === false ? 'danger' : 'ok'} dot>
              {runtimeCfg?.dry_run === false ? 'LIVE MODE' : 'DRY_RUN SAFE'}
            </StatusBadge>
            {humanSession?.valid ? (
              <StatusBadge tone="ok" dot>
                {humanSession.account_email || 'session active'}
              </StatusBadge>
            ) : (
              <StatusBadge tone="warn" dot>
                Review session required
              </StatusBadge>
            )}
          </div>
        }
        actions={
          <Button variant="secondary" size="sm" onClick={() => { void loadApprovals(); void checkHumanSession() }}>
            <RefreshCw size={13} /> Refresh
          </Button>
        }
      />

      {err && <Banner tone="error" onDismiss={() => setErr('')}>{err}</Banner>}
      {msg && <Banner tone="success" onDismiss={() => setMsg('')}>{msg}</Banner>}

      {/* Human Session Gate */}
      {!humanSession?.valid && (
        <Panel>
          <PanelHeader
            title="Local Review Session"
            icon={<Shield size={15} className="text-[var(--obs-cyan)]" />}
            actions={checkingSession ? <Loader2 size={14} className="animate-spin text-[var(--obs-text-muted)]" /> : null}
          />
          <div className="space-y-3 p-5">
            <div className="flex items-start gap-2.5 text-sm text-[var(--obs-warn)]">
              <AlertCircle size={16} className="mt-0.5 shrink-0" />
              <div>
                <div className="font-medium">Start a local review session to inspect, edit, and approve actions</div>
                <p className="mt-1 text-xs text-[var(--obs-text-muted)]">
                  Approval tokens are HMAC-signed and single-use inside SQLite.
                </p>
              </div>
            </div>
            <Button variant="primary" size="sm" onClick={() => void initHumanSession()} loading={checkingSession}>
              <UserCheck size={14} /> Start review session
            </Button>
          </div>
        </Panel>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3 text-xs">
        <select
          aria-label="Filter by agent type"
          value={agentFilter}
          onChange={(e) => setAgentFilter(e.target.value)}
          className="rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-2.5 py-1.5 text-[var(--obs-text)]"
        >
          {AGENT_FILTER_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              Agent: {opt}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by priority"
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-2.5 py-1.5 text-[var(--obs-text)]"
        >
          {PRIORITY_FILTER_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              Priority: {opt}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-2.5 py-1.5 text-[var(--obs-text)]"
        >
          {STATUS_FILTER_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              Status: {opt}
            </option>
          ))}
        </select>
        {humanSession?.valid && (
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto"
            onClick={async () => {
              await api.del('/human/session')
              await checkHumanSession()
            }}
          >
            Lock Session
          </Button>
        )}
      </div>

      {/* Split-Pane Layout */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left Queue Pane */}
        <Panel className="lg:col-span-4">
          <PanelHeader
            title={`Queue (${approvals.length})`}
            icon={<ShieldAlert size={15} className="text-[var(--obs-warn)]" />}
          />
          <div className="max-h-[680px] divide-y divide-[var(--obs-line-subtle)] overflow-y-auto">
            {approvals.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={<CheckCircle2 size={22} className="text-[var(--obs-ok)]" />}
                  title="Queue is empty"
                  description="Proposed outreach emails, follow-ups, and job applications appear here for review."
                />
              </div>
            ) : (
              approvals.map((a) => {
                const isSelected = selected?.id === a.id
                const citCount = Array.isArray(a.payload?.grounded_sources) ? a.payload.grounded_sources.length : 0
                return (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => setSelectedId(a.id)}
                    className={`w-full p-3.5 text-left transition-colors cursor-pointer ${
                      isSelected
                        ? 'bg-[var(--obs-interactive)] border-l-2 border-l-[var(--obs-cyan)]'
                        : 'hover:bg-[var(--obs-elevated)]'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <StatusBadge tone={statusTone(a.status)}>{a.status}</StatusBadge>
                      <span className="font-mono-tech text-[10px] uppercase text-[var(--obs-text-muted)]">
                        {a.agent_type || a.action_type}
                      </span>
                    </div>
                    <div className="mt-1.5 truncate text-xs font-medium text-[var(--obs-text)]">
                      {String(a.payload?.subject || a.summary || a.action_type)}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-[var(--obs-text-muted)]">
                      {String(a.payload?.to || a.recipient || a.payload?.application_url || '')}
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] font-mono-tech text-[var(--obs-text-muted)]">
                      {a.match_score != null && (
                        <RadialScoreGauge score={a.match_score} size={28} strokeWidth={3} label="Fit score" />
                      )}
                      {a.model_used && (
                        <span className="rounded bg-[var(--obs-canvas)] px-1.5 py-0.5 truncate max-w-[120px]">
                          {a.model_used}
                        </span>
                      )}
                      {citCount > 0 && (
                        <span className="rounded bg-[var(--obs-canvas)] px-1.5 py-0.5 text-[var(--obs-ok)]">
                          {citCount} cited
                        </span>
                      )}
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </Panel>

        {/* Right Detail / Editor / SSE Pane */}
        <div className="space-y-4 lg:col-span-8">
          {!selected ? (
            <Panel>
              <div className="p-10">
                <EmptyState
                  title="Select an approval request"
                  description="Choose an item from the queue to inspect payload fields, grounded citations, live logs, or execute."
                />
              </div>
            </Panel>
          ) : (
            <>
              <Panel>
                <PanelHeader
                  title={String(selected.payload?.subject || selected.summary || selected.action_type)}
                  subtitle={`ID: ${selected.id} • Hash: ${(selected.payload_hash || '').slice(0, 12)}…`}
                  actions={
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusBadge tone={statusTone(selected.status)}>{selected.status}</StatusBadge>
                      {selected.priority && (
                        <StatusBadge tone={selected.priority === 'urgent' ? 'danger' : 'neutral'}>
                          {selected.priority}
                        </StatusBadge>
                      )}
                      {selected.has_approval_token && <StatusBadge tone="ok">HMAC signed</StatusBadge>}
                    </div>
                  }
                />
                <div className="space-y-4 p-5">
                  {/* State-Machine Stepper Pill */}
                  <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)]/70 px-3 py-2 text-[10px] font-mono-tech">
                    {STEPPER_STAGES.map((st, idx) => {
                      const activeIdx = stageIndexForStatus(selected.status)
                      const isRejectedOrFailed = selected.status === 'rejected' || selected.status === 'failed'
                      const isHandoff = selected.status === 'needs_human_handoff'
                      const reached = idx <= activeIdx
                      const label =
                        st.key === 'terminal'
                          ? isRejectedOrFailed
                            ? selected.status
                            : isHandoff
                              ? 'handoff'
                              : selected.status === 'succeeded' || selected.status === 'completed'
                                ? 'completed'
                                : 'done'
                          : st.label
                      const tone =
                        st.key === 'terminal' && reached
                          ? isRejectedOrFailed
                            ? 'text-[var(--obs-critical)] border-[var(--obs-critical)]/40 bg-[var(--obs-critical-soft)]'
                            : isHandoff
                              ? 'text-[var(--obs-warn)] border-[var(--obs-warn)]/40 bg-[var(--obs-warn-soft)]'
                              : 'text-[var(--obs-ok)] border-[var(--obs-ok)]/40 bg-[var(--obs-ok-soft)]'
                          : idx === activeIdx
                            ? 'text-[var(--obs-cyan)] border-[var(--obs-cyan)]/45 bg-[var(--obs-cyan-soft)]'
                            : reached
                              ? 'text-[var(--obs-ok)] border-[var(--obs-ok)]/30 bg-[var(--obs-ok-soft)]'
                              : 'text-[var(--obs-text-muted)] border-[var(--obs-line-subtle)]'
                      return (
                        <div key={st.key} className="flex items-center gap-1.5">
                          <span className={`rounded-full border px-2 py-0.5 uppercase ${tone}`}>
                            {label}
                          </span>
                          {idx < STEPPER_STAGES.length - 1 && (
                            <span
                              className={`inline-block h-[1.5px] w-4 rounded-full transition-colors duration-300 ${
                                idx < activeIdx ? 'bg-[var(--obs-ok)]/70' : 'bg-[var(--obs-line)]'
                              }`}
                              aria-hidden="true"
                            />
                          )}
                        </div>
                      )
                    })}
                  </div>

                  {/* Inline Editor */}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Recipient / Target</label>
                      <Input
                        value={editTo}
                        disabled={selected.status !== 'pending'}
                        onChange={(e) => {
                          setEditTo(e.target.value)
                          setDirty(true)
                        }}
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Subject</label>
                      <Input
                        value={editSubject}
                        disabled={selected.status !== 'pending'}
                        onChange={(e) => {
                          setEditSubject(e.target.value)
                          setDirty(true)
                        }}
                      />
                    </div>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">
                      Body / Draft Content {selected.status === 'pending' ? '(editable)' : '(locked)'}
                    </label>
                    <textarea
                      rows={8}
                      value={editBody}
                      disabled={selected.status !== 'pending'}
                      onChange={(e) => {
                        setEditBody(e.target.value)
                        setDirty(true)
                      }}
                      className="w-full rounded-lg border border-[var(--obs-line)] bg-[var(--obs-nav)] p-3 text-xs leading-relaxed text-[var(--obs-text-secondary)] focus:border-[var(--obs-cyan)] focus:outline-none disabled:opacity-70"
                    />
                  </div>

                  {/* Grounded Citations */}
                  {groundedSources.length > 0 && (
                    <div className="rounded-lg border border-[var(--obs-ok)]/25 bg-[var(--obs-elevated)] p-3 space-y-1.5">
                      <div className="flex items-center gap-1.5 text-[11px] font-medium text-[var(--obs-ok)]">
                        <BookOpen size={13} /> Verified Grounded Citations ({groundedSources.length})
                      </div>
                      <ul className="space-y-1 text-[11px] text-[var(--obs-text-secondary)]">
                        {groundedSources.map((src, i) => (
                          <li key={i} className="font-mono-tech">
                            [{src.source_api}:{src.external_id}] {src.title || ''} {src.year ? `(${src.year})` : ''}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Resume Tailoring & PDF Diff */}
                  {selected?.action_type === 'skill_update' && (
                    <div className="rounded-lg border border-[var(--obs-line)] bg-[var(--obs-elevated)] p-3 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-xs font-medium text-[var(--obs-text)]">
                          <ShieldCheck size={13} className="text-[var(--obs-cyan)]" />
                          <span>
                            SKILL.md Diff Proposal:{' '}
                            <code className="font-mono text-[var(--obs-cyan)]">
                              {String(selected.payload?.skill_name || '')}
                            </code>
                          </span>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {Boolean(selected.payload?.is_rollback) && (
                            <StatusBadge tone="warn">Rollback</StatusBadge>
                          )}
                          {Array.isArray(selected.payload?.safety_checks_passed) &&
                            selected.payload.safety_checks_passed.length > 0 && (
                              <StatusBadge tone="ok">
                                {selected.payload.safety_checks_passed.length} safety checks passed
                              </StatusBadge>
                            )}
                        </div>
                      </div>
                      {Boolean(selected.payload?.rationale) && (
                        <p className="text-[11px] text-[var(--obs-text-secondary)]">
                          {String(selected.payload.rationale)}
                        </p>
                      )}
                      <div className="max-h-64 overflow-auto rounded border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)] p-2 font-mono text-[11px] leading-relaxed">
                        {String(selected.payload?.unified_diff || '')
                          .split('\n')
                          .map((line, idx) => {
                            const cls = line.startsWith('+') && !line.startsWith('+++')
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : line.startsWith('-') && !line.startsWith('---')
                                ? 'bg-rose-500/15 text-rose-300'
                                : line.startsWith('@@')
                                  ? 'text-[var(--obs-cyan)]'
                                  : 'text-[var(--obs-text-secondary)]'
                            return (
                              <div key={idx} className={`whitespace-pre-wrap px-1 ${cls}`}>
                                {line || ' '}
                              </div>
                            )
                          })}
                      </div>
                    </div>
                  )}

                  {resumeTailoring && (
                    <div className="rounded-lg border border-[var(--obs-line)] bg-[var(--obs-elevated)] p-3 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 text-[11px] font-medium text-[var(--obs-text)]">
                          <FileText size={13} className="text-[var(--obs-cyan)]" />
                          <span>Resume Tailoring</span>
                          <StatusBadge
                            tone={
                              resumeTailoring.status === 'compiled_1page'
                                ? 'ok'
                                : resumeTailoring.status === 'skipped'
                                  ? 'neutral'
                                  : 'warn'
                            }
                          >
                            {resumeTailoring.status}
                          </StatusBadge>
                          <span className="font-mono-tech text-[10px] text-[var(--obs-text-muted)]">
                            compiler: {resumeTailoring.compiler_used || 'none'}
                            {resumeTailoring.page_count != null ? ` · ${resumeTailoring.page_count}p` : ''}
                            {resumeTailoring.pdf_sha256 ? ` · sha256:${resumeTailoring.pdf_sha256.slice(0, 10)}` : ''}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {selected.status === 'pending' && humanSession?.valid && (
                            <Button variant="secondary" size="sm" loading={busy} onClick={() => void retailorPreview()}>
                              <RefreshCw size={12} /> Re-tailor
                            </Button>
                          )}
                          {resumeTailoring.pdf_filename && (
                            <>
                              <Button
                                variant="secondary"
                                size="sm"
                                onClick={() => setShowPdfPreview((v) => !v)}
                              >
                                {showPdfPreview ? 'Hide PDF' : 'Preview PDF'}
                              </Button>
                              <a
                                href={`/api/artifacts/resumes/${encodeURIComponent(resumeTailoring.pdf_filename)}`}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center rounded-md border border-[var(--obs-line)] bg-[var(--obs-nav)] px-2.5 py-1 text-[11px] font-medium text-[var(--obs-cyan)] hover:border-[var(--obs-cyan)]"
                              >
                                Open PDF
                              </a>
                            </>
                          )}
                        </div>
                      </div>

                      {resumeTailoring.warning && (
                        <div className="text-[11px] text-[var(--obs-warn)]">{resumeTailoring.warning}</div>
                      )}

                      {selected.status === 'pending' && humanSession?.valid && resumeTailoring.pdf_path && resumeTailoring.base_pdf_path && (
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            variant={resumeTailoring.using_tailored_pdf ? 'primary' : 'secondary'}
                            size="sm"
                            loading={busy}
                            onClick={() => void toggleResumeVariant(true)}
                          >
                            Use Tailored PDF
                          </Button>
                          <Button
                            variant={!resumeTailoring.using_tailored_pdf ? 'primary' : 'secondary'}
                            size="sm"
                            loading={busy}
                            onClick={() => void toggleResumeVariant(false)}
                          >
                            Use Base Master PDF
                          </Button>
                        </div>
                      )}

                      {Array.isArray(resumeTailoring.keywords_highlighted) &&
                        resumeTailoring.keywords_highlighted.length > 0 && (
                          <div className="flex flex-wrap gap-1">
                            {resumeTailoring.keywords_highlighted.map((kw, idx) => (
                              <span
                                key={idx}
                                className="rounded bg-[var(--obs-nav)] px-2 py-0.5 font-mono-tech text-[10px] text-[var(--obs-cyan)] border border-[var(--obs-cyan)]/25"
                              >
                                {kw}
                              </span>
                            ))}
                          </div>
                        )}

                      {showPdfPreview && resumeTailoring.pdf_filename && (
                        <div className="overflow-hidden rounded border border-[var(--obs-line)] bg-black/40">
                          <iframe
                            title={`Tailored resume ${resumeTailoring.pdf_filename}`}
                            src={`/api/artifacts/resumes/${encodeURIComponent(resumeTailoring.pdf_filename)}`}
                            className="h-96 w-full"
                          />
                        </div>
                      )}

                      {Array.isArray(resumeTailoring.section_diffs) &&
                        resumeTailoring.section_diffs.length > 0 && (
                          <div className="space-y-2">
                            {resumeTailoring.section_diffs.map((diff, idx) => (
                              <div key={idx} className="grid grid-cols-1 gap-2 sm:grid-cols-2 text-[11px]">
                                <div className="rounded border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)] p-2">
                                  <div className="mb-1 font-mono-tech text-[10px] uppercase text-[var(--obs-text-muted)]">
                                    {diff.section} · before
                                  </div>
                                  <pre className="whitespace-pre-wrap font-mono-tech text-[10px] text-[var(--obs-text-muted)]">
                                    {diff.before}
                                  </pre>
                                </div>
                                <div className="rounded border border-[var(--obs-ok)]/25 bg-[var(--obs-canvas)] p-2">
                                  <div className="mb-1 font-mono-tech text-[10px] uppercase text-[var(--obs-ok)]">
                                    {diff.section} · after
                                  </div>
                                  <pre className="whitespace-pre-wrap font-mono-tech text-[10px] text-[var(--obs-text-secondary)]">
                                    {diff.after}
                                  </pre>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                    </div>
                  )}

                  {/* User Feedback Banner */}
                  {selected.user_feedback && (
                    <div className="rounded-lg border border-[var(--obs-warn)]/30 bg-[var(--obs-elevated)] p-3 text-xs text-[var(--obs-text-secondary)]">
                      <strong className="text-[var(--obs-warn)]">Rejection Feedback:</strong> {selected.user_feedback}
                    </div>
                  )}

                  {/* Action Buttons */}
                  {humanSession?.valid && (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {selected.status === 'pending' && dirty && (
                        <>
                          <Button variant="secondary" size="sm" onClick={() => void saveInlineEdit()} loading={busy}>
                            <Edit3 size={13} /> Save Draft
                          </Button>
                          <Button variant="primary" size="sm" onClick={() => void editAndApprove()} loading={busy}>
                            <Sparkles size={13} /> Edit &amp; Approve
                          </Button>
                        </>
                      )}
                      {(selected.status === 'pending' || selected.status === 'approved') && (
                        <Button variant="success" size="sm" onClick={() => void approveAndExecute()} loading={busy}>
                          <Check size={13} /> {runtimeCfg?.dry_run === false ? 'Approve & Execute' : 'Approve & Simulate (DRY_RUN)'}
                        </Button>
                      )}
                      {selected.status === 'pending' && (
                        <Button variant="danger" size="sm" onClick={() => setRejectModalOpen(true)} disabled={busy}>
                          <X size={13} /> Reject + Teach
                        </Button>
                      )}
                    </div>
                  )}
                </div>
              </Panel>

              {/* Screenshot Preview Slot */}
              <Panel>
                <PanelHeader
                  title="Execution Screenshots"
                  icon={<ImageIcon size={15} className="text-[var(--obs-cyan)]" />}
                />
                <div className="p-4 text-xs text-[var(--obs-text-muted)]">
                  {screenshots.length === 0 ? (
                    'No screenshots captured yet. Playwright dry-run/live runs attach verification screenshots here.'
                  ) : (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      {screenshots.map((p, idx) => {
                        const filename = String(p).split(/[\\/]/).pop() || ''
                        const imgUrl = `/api/artifacts/screenshots/${encodeURIComponent(filename)}`
                        return (
                          <div key={idx} className="space-y-1.5 rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] p-2">
                            <button
                              type="button"
                              onClick={() => setLightboxUrl({ url: imgUrl, filename })}
                              className="group block w-full overflow-hidden rounded border border-[var(--obs-line-subtle)] cursor-zoom-in"
                              title="Click to zoom screenshot"
                            >
                              <img
                                src={imgUrl}
                                alt={`Execution screenshot ${filename}`}
                                className="max-h-64 w-full object-contain bg-black/40 transition-transform duration-200 group-hover:scale-[1.02]"
                                loading="lazy"
                              />
                            </button>
                            <div className="flex items-center justify-between gap-2 font-mono-tech text-[10px] text-[var(--obs-text-muted)]">
                              <span className="truncate">{filename}</span>
                              <a href={imgUrl} target="_blank" rel="noreferrer" className="text-[var(--obs-cyan)] hover:underline shrink-0">
                                Raw
                              </a>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              </Panel>

              {/* Live SSE Execution Log Stream */}
              <Panel>
                <PanelHeader
                  title={`Live Execution Log (${events.length})`}
                  icon={<Terminal size={15} className="text-[var(--obs-cyan)]" />}
                />
                <div className="max-h-56 overflow-y-auto bg-[var(--obs-canvas)] p-3 font-mono-tech text-[11px] space-y-1">
                  {events.length === 0 ? (
                    <div className="text-[var(--obs-text-muted)]">Awaiting SSE events for this approval…</div>
                  ) : (
                    events.map((ev) => (
                      <div key={ev.id} className="flex gap-2 leading-snug">
                        <span className="shrink-0 text-[var(--obs-text-muted)]">
                          {ev.created_at ? new Date(ev.created_at).toLocaleTimeString() : '--:--:--'}
                        </span>
                        <span
                          className={
                            ev.level === 'error'
                              ? 'text-[var(--obs-critical)]'
                              : ev.level === 'warning'
                                ? 'text-[var(--obs-warn)]'
                                : 'text-[var(--obs-cyan)]'
                          }
                        >
                          [{ev.stage}]
                        </span>
                        <span className="text-[var(--obs-text-secondary)]">{ev.message}</span>
                      </div>
                    ))
                  )}
                  <div ref={logEndRef} />
                </div>
              </Panel>
            </>
          )}
        </div>
      </div>

      {/* Screenshot Lightbox Modal */}
      <AnimatePresence>
        {lightboxUrl && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setLightboxUrl(null)}
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
            role="dialog"
            aria-modal="true"
            aria-label="Screenshot preview"
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.94 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
              onClick={(e) => e.stopPropagation()}
              className="max-h-[90vh] w-full max-w-5xl overflow-hidden rounded-xl obs-glass-modal"
            >
              <div className="flex items-center justify-between border-b border-[var(--obs-line)] px-4 py-2.5 text-xs">
                <span className="font-mono-tech text-[var(--obs-text-secondary)] truncate">{lightboxUrl.filename}</span>
                <button
                  type="button"
                  onClick={() => setLightboxUrl(null)}
                  className="rounded p-1 text-[var(--obs-text-muted)] hover:text-[var(--obs-text)] cursor-pointer"
                  aria-label="Close screenshot preview"
                >
                  <X size={16} />
                </button>
              </div>
              <div className="max-h-[82vh] overflow-auto bg-black/70 p-3 flex items-center justify-center">
                <img
                  src={lightboxUrl.url}
                  alt={lightboxUrl.filename}
                  className="max-h-[78vh] w-auto object-contain rounded"
                />
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Reject + Teach Agent Modal */}
      {rejectModalOpen && selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-xl border border-[var(--obs-line)] bg-[var(--obs-nav)] p-5 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-[var(--obs-text)]">Reject &amp; Teach Agent</h3>
              <button
                type="button"
                onClick={() => setRejectModalOpen(false)}
                className="text-[var(--obs-text-muted)] hover:text-[var(--obs-text)] cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>
            <p className="text-xs text-[var(--obs-text-muted)]">
              Explain why you rejected this draft. If enabled below, the feedback is stored in persistent memory
              tagged with <code className="font-mono-tech text-[var(--obs-cyan)]">{selected.agent_type || 'system_action'}</code>.
            </p>
            <textarea
              rows={4}
              value={rejectFeedback}
              onChange={(e) => setRejectFeedback(e.target.value)}
              placeholder="e.g., Too generic — mention my NeurIPS workshop paper and keep under 140 words."
              className="w-full rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] p-3 text-xs text-[var(--obs-text)] focus:border-[var(--obs-cyan)] focus:outline-none"
            />
            <label className="flex items-center gap-2 text-xs text-[var(--obs-text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={teachAgent}
                onChange={(e) => setTeachAgent(e.target.checked)}
              />
              Save feedback to agent memory (Teach Agent)
            </label>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => setRejectModalOpen(false)}>
                Cancel
              </Button>
              <Button variant="danger" size="sm" onClick={() => void confirmReject()} loading={busy}>
                Confirm Rejection
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
