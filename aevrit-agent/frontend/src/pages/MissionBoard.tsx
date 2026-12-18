/** OBSIDIAN Mission Board — Autonomous DAG Task Planning & Checkpointed Execution (Phase 13). */
import { useCallback, useEffect, useState } from 'react'
import {
  Banner,
  Button,
  EmptyState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  inputClass,
} from '../components/ui'
import {
  CheckCircle2,
  ListChecks,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Square,
} from 'lucide-react'

interface TaskStep {
  id: number
  plan_id: string
  step_key: string
  title: string
  assigned_agent: string
  tool_name: string
  depends_on: string[]
  idempotent: boolean
  status: string
  attempt: number
  max_retries: number
  failure_class: string | null
  checkpoint: { checkpoint_seq?: number; saved_at?: string } | null
  deliverable: Record<string, unknown> | null
  error: string | null
}

interface TaskPlan {
  id: string
  goal: string
  status: string
  max_steps: number
  max_runtime_seconds: number
  max_tool_calls: number
  steps_executed: number
  tool_calls_used: number
  checkpoint_seq: number
  replan_count?: number
  max_replans?: number
  replan_history?: { revision: number; reason: string; timestamp: string }[]
  artifacts?: Record<string, unknown>[]
  goal_contract?: { required_deliverables?: string[]; optional_deliverables?: string[] }
  verification?: { verified?: boolean; verified_deliverables?: string[]; missing_deliverables?: string[]; checked_at?: string }
  error: string | null
  created_at: string | null
  steps?: TaskStep[]
}

const SAMPLE_GOAL = 'Prepare AI/ML internship shortlist, verify profile evidence, and draft follow-up plan.'

function toneForStatus(status: string): 'ok' | 'warn' | 'danger' | 'accent' | 'neutral' {
  if (status === 'succeeded') return 'ok'
  if (status === 'running' || status === 'planning') return 'accent'
  if (status === 'waiting' || status === 'approval_required' || status === 'interrupted' || status === 'partially_completed') return 'warn'
  if (status === 'failed' || status === 'cancelled') return 'danger'
  return 'neutral'
}

export default function MissionBoard() {
  const [plans, setPlans] = useState<TaskPlan[]>([])
  const [selected, setSelected] = useState<TaskPlan | null>(null)
  const [goal, setGoal] = useState('')
  const [planningMode, setPlanningMode] = useState<'deterministic' | 'dynamic'>('dynamic')
  const [maxSteps, setMaxSteps] = useState(12)
  const [submitting, setSubmitting] = useState(false)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  const loadPlans = useCallback(async () => {
    setErr(null)
    try {
      const res = await fetch('/api/tasks/plans')
      const data = await res.json()
      const list: TaskPlan[] = data.plans || []
      setPlans(list)
      setSelected((prev) => {
        if (!list.length) return null
        if (prev) {
          return list.find((p) => p.id === prev.id) || list[0]
        }
        return list[0]
      })
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadPlans()
  }, [loadPlans])

  // Poll gently only while a plan is actively running
  useEffect(() => {
    const anyRunning = plans.some((p) => p.status === 'running' || p.status === 'queued')
    if (!anyRunning) return
    const timer = window.setInterval(() => {
      void loadPlans()
    }, 1000)
    return () => window.clearInterval(timer)
  }, [plans, loadPlans])

  const handleLaunchPlan = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!goal.trim()) return
    setSubmitting(true)
    setErr(null)
    try {
      const res = await fetch('/api/tasks/plans', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          goal: goal.trim(),
          max_steps: maxSteps,
          background: false,
          planning_mode: planningMode,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to create task plan')
      setGoal('')
      setSelected(data)
      await loadPlans()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setSubmitting(false)
    }
  }

  const handleAction = async (planId: string, action: 'pause' | 'resume' | 'cancel') => {
    setErr(null)
    try {
      const url =
        action === 'resume'
          ? `/api/tasks/plans/${planId}/resume?background=false`
          : `/api/tasks/plans/${planId}/${action}`
      const res = await fetch(url, { method: 'POST' })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || `Failed to ${action} plan`)
      setSelected(data)
      await loadPlans()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Mission Board"
        subtitle="Autonomous DAG task decomposition, dependency tracking, persistent checkpoints, and restart recovery."
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge tone="accent">{plans.length} plans</StatusBadge>
            <Button variant="ghost" onClick={() => void loadPlans()}>
              <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
              Refresh
            </Button>
          </div>
        }
      />

      {err && <Banner tone="error">{err}</Banner>}

      <Panel>
        <PanelHeader
          title="Decompose & Execute Objective"
          subtitle="Validates DAG acyclicity, enforces step/tool/runtime budgets, and checkpoints every node"
          icon={<ListChecks className="w-4 h-4 text-[var(--accent-cyan)]" />}
          actions={
            <div className="flex gap-3">
            <button
              type="button"
              onClick={() => setGoal(SAMPLE_GOAL)}
              className="text-xs font-mono text-[var(--accent-cyan)] hover:underline"
            >
              Use Career+Research DAG sample
            </button>
            <button type="button" onClick={() => { setPlanningMode('deterministic'); setGoal('nexus knowledge: ') }} className="text-xs font-mono text-[var(--accent-cyan)] hover:underline">Use NEXUS Knowledge search</button>
            </div>
          }
        />
        <form onSubmit={handleLaunchPlan} className="p-4 flex flex-wrap gap-2 items-center">
          <input
            className={inputClass + ' flex-1 min-w-[260px]'}
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder="Enter a multi-step objective to decompose into a checkpointed DAG..."
          />
          <select
            className={inputClass}
            value={planningMode}
            onChange={(e) => setPlanningMode(e.target.value as 'deterministic' | 'dynamic')}
            aria-label="Planning mode"
          >
            <option value="dynamic">Dynamic LLM (Hermes)</option>
            <option value="deterministic">Deterministic Template</option>
          </select>
          <label className="flex items-center gap-1.5 text-xs font-mono text-[var(--text-muted)]">
            Max steps
            <input
              type="number"
              min={1}
              max={30}
              value={maxSteps}
              onChange={(e) => setMaxSteps(Number(e.target.value) || 12)}
              className={inputClass + ' w-16'}
            />
          </label>
          <Button type="submit" disabled={submitting || !goal.trim()}>
            <Play className="w-3.5 h-3.5 mr-1.5" />
            {submitting ? 'Executing DAG...' : 'Plan & Execute'}
          </Button>
        </form>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Plans List */}
        <Panel className="lg:col-span-1">
          <PanelHeader
            title="Objectives"
            subtitle="Checkpointed execution history"
            icon={<CheckCircle2 className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          {loading ? (
            <div className="p-6 text-xs font-mono text-[var(--text-muted)]">Loading plans...</div>
          ) : plans.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No task plans yet"
                description="Enter an objective above to build and execute a checkpointed DAG."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-subtle)] max-h-[460px] overflow-y-auto">
              {plans.map((p) => {
                const totalSteps = p.steps?.length || 0
                const doneSteps = (p.steps || []).filter((s) => s.status === 'succeeded').length
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setSelected(p)}
                    className={`w-full text-left p-3.5 space-y-1.5 hover:bg-[var(--surface-elevated)] ${
                      selected?.id === p.id ? 'bg-[var(--surface-elevated)] border-l-2 border-[var(--accent-cyan)]' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <StatusBadge tone={toneForStatus(p.status)}>{p.status}</StatusBadge>
                      <span className="text-[11px] font-mono text-[var(--text-muted)]">
                        {doneSteps}/{totalSteps} steps • ckpt #{p.checkpoint_seq}
                      </span>
                    </div>
                    <div className="text-xs text-[var(--text-primary)] line-clamp-2">{p.goal}</div>
                  </button>
                )
              })}
            </div>
          )}
        </Panel>

        {/* DAG Steps & Deliverables */}
        <Panel className="lg:col-span-2">
          <PanelHeader
            title="DAG Steps & Checkpoints"
            subtitle="Dependencies, assigned agents, retry/idempotency policy, and deliverables"
            icon={<ListChecks className="w-4 h-4 text-[var(--accent-cyan)]" />}
            actions={
              selected ? (
                <div className="flex items-center gap-1.5">
                  {selected.status === 'running' && (
                    <Button variant="ghost" onClick={() => void handleAction(selected.id, 'pause')}>
                      <Pause className="w-3.5 h-3.5 mr-1" />
                      Pause
                    </Button>
                  )}
                  {(selected.status === 'waiting' || selected.status === 'interrupted') && (
                    <Button variant="ghost" onClick={() => void handleAction(selected.id, 'resume')}>
                      <RotateCcw className="w-3.5 h-3.5 mr-1" />
                      Resume
                    </Button>
                  )}
                  {selected.status !== 'succeeded' && selected.status !== 'cancelled' && (
                    <Button variant="ghost" onClick={() => void handleAction(selected.id, 'cancel')}>
                      <Square className="w-3.5 h-3.5 mr-1" />
                      Cancel
                    </Button>
                  )}
                </div>
              ) : null
            }
          />

          {!selected ? (
            <div className="p-6">
              <EmptyState
                title="No plan selected"
                description="Select or create a task plan to inspect its DAG dependencies and checkpoints."
              />
            </div>
          ) : (
            <div className="p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-[var(--text-secondary)] bg-[var(--surface-base)] p-3 rounded border border-[var(--border-subtle)]">
                <span>
                  Budget: {selected.steps_executed}/{selected.max_steps} steps • {selected.tool_calls_used}/
                  {selected.max_tool_calls} tool calls
                </span>
                <span>Checkpoint seq: #{selected.checkpoint_seq}</span>
              </div>

              {selected.error && <Banner tone="error">{selected.error}</Banner>}

              {selected.verification && (
                <div className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono uppercase text-[11px] text-[var(--accent-cyan)]">
                      GoalContract Verification
                    </span>
                    <StatusBadge tone={selected.verification.verified ? 'ok' : 'warn'}>
                      {selected.verification.verified ? 'all deliverables verified' : 'incomplete deliverables'}
                    </StatusBadge>
                  </div>
                  <div className="font-mono text-[11px] text-[var(--text-secondary)]">
                    Verified: {(selected.verification.verified_deliverables || []).join(', ') || 'none'}
                  </div>
                  {selected.verification.missing_deliverables && selected.verification.missing_deliverables.length > 0 && (
                    <div className="font-mono text-[11px] text-[var(--status-warn)]">
                      Missing: {selected.verification.missing_deliverables.join(', ')}
                    </div>
                  )}
                </div>
              )}

              {selected.artifacts && selected.artifacts.length > 0 && (
                <div className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-2">
                  <div className="text-[11px] font-mono uppercase text-[var(--accent-cyan)]">
                    Generated Mission Artifacts ({selected.artifacts.length})
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {selected.artifacts.map((art, idx) => (
                      <pre
                        key={idx}
                        className="text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--surface-elevated)] p-2 rounded border border-[var(--border-subtle)] whitespace-pre-wrap break-all"
                      >
                        {JSON.stringify(art, null, 2)}
                      </pre>
                    ))}
                  </div>
                </div>
              )}

              {selected.replan_history && selected.replan_history.length > 0 && (
                <div className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-1 text-xs font-mono">
                  <div className="text-[var(--accent-cyan)]">
                    Replan History ({selected.replan_count ?? 0}/{selected.max_replans ?? 2})
                  </div>
                  {selected.replan_history.map((rp) => (
                    <div key={rp.revision} className="text-[var(--text-secondary)]">
                      Rev #{rp.revision}: {rp.reason}
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-3">
                {(selected.steps || []).map((st) => (
                  <div
                    key={st.id}
                    className="p-3.5 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono text-[var(--accent-cyan)]">{st.step_key}</span>
                          <span className="text-sm font-medium text-[var(--text-primary)]">{st.title}</span>
                        </div>
                        <div className="text-[11px] font-mono text-[var(--text-muted)]">
                          Agent: {st.assigned_agent.toUpperCase()} • Tool: {st.tool_name} •{' '}
                          {st.idempotent ? 'idempotent' : 'non-idempotent'} • attempt {st.attempt}
                        </div>
                      </div>
                      <StatusBadge tone={toneForStatus(st.status)}>{st.status}</StatusBadge>
                    </div>

                    {st.depends_on.length > 0 && (
                      <div className="text-[11px] font-mono text-[var(--text-muted)]">
                        Depends on: {st.depends_on.join(', ')}
                      </div>
                    )}

                    {st.checkpoint && (
                      <div className="text-[11px] font-mono text-[var(--status-ok)]">
                        Checkpoint #{st.checkpoint.checkpoint_seq} saved
                      </div>
                    )}

                    {st.error && <Banner tone="error">{st.error}</Banner>}

                    {st.deliverable && (
                      <pre className="text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--surface-elevated)] p-2.5 rounded border border-[var(--border-subtle)] overflow-x-auto max-h-40">
                        {JSON.stringify(st.deliverable, null, 2)}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}
