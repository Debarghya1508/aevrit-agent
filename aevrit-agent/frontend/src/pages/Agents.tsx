/** Multi-Agent Intelligence Workspace (Phase 12). */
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
import { Cpu, GitBranch, Play, ShieldCheck, Wrench } from 'lucide-react'

interface AgentSpec {
  id: string
  name: string
  role: string
  responsibility: string
  permitted_tools: string[]
  model_policy: string
  context_limit_chars: number
  memory_access_policy: string
  task_budget: number
  timeout_seconds: number
  can_delegate: boolean
}

interface AgentDelegation {
  id: number
  mission_id: string
  agent_id: string
  parent_agent_id: string
  depth: number
  task_description: string
  status: string
  permitted_tools_used: string[]
  output: Record<string, unknown>
  error: string | null
  duration_ms: number | null
}

interface MultiAgentMission {
  id: string
  objective: string
  supervisor_agent: string
  status: string
  selected_agents: string[]
  final_summary: string | null
  conflicts_resolved: string[]
  error: string | null
  duration_ms: number | null
  created_at: string | null
  delegations?: AgentDelegation[]
}

export default function Agents() {
  const [agents, setAgents] = useState<AgentSpec[]>([])
  const [missions, setMissions] = useState<MultiAgentMission[]>([])
  const [selectedMission, setSelectedMission] = useState<MultiAgentMission | null>(null)
  const [objective, setObjective] = useState('')
  const [useAiSynthesis, setUseAiSynthesis] = useState(true)
  const [running, setRunning] = useState(false)
  const [benchmarking, setBenchmarking] = useState(false)
  const [benchResult, setBenchResult] = useState<Record<string, unknown> | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const [agentResponse, missionResponse] = await Promise.all([fetch('/api/agents'), fetch('/api/agents/missions')])
      if (!agentResponse.ok || !missionResponse.ok) throw new Error('Agent registry or mission history is unavailable.')
      const [aRes, mRes] = await Promise.all([agentResponse.json(), missionResponse.json()])
      setAgents(aRes.agents || [])
      const mList: MultiAgentMission[] = mRes.missions || []
      setMissions(mList)
      setSelectedMission((previous) => previous ? (mList.find((mission) => mission.id === previous.id) || previous) : (mList[0] || null))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleLaunchMission = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!objective.trim()) return
    setRunning(true)
    setErr(null)
    try {
      const res = await fetch('/api/agents/missions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          objective: objective.trim(),
          use_model: useAiSynthesis,
          execution_mode: useAiSynthesis ? 'supervisor_multi_agent' : 'parallel_specialists',
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Mission failed')
      setObjective('')
      setSelectedMission(data)
      setMissions((prev) => [data, ...prev])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setRunning(false)
    }
  }

  const handleBenchmark = async () => {
    setBenchmarking(true)
    setErr(null)
    try {
      const targetObj = objective.trim()
      if (!targetObj) throw new Error('Enter an objective before benchmarking.')
      const res = await fetch('/api/agents/benchmark', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ objective: targetObj, use_model: false }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Benchmark failed')
      setBenchResult(data)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBenchmarking(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Multi-Agent Intelligence"
        subtitle="Supervisor-worker coordination across logical AEVRIT specialists with bounded budgets, tool policies, and recorded delegations."
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge tone="accent">{agents.length} logical agents</StatusBadge>
            <StatusBadge tone="neutral">{missions.length} missions</StatusBadge>
          </div>
        }
      />

      {err && <Banner tone="error">{err}</Banner>}

      {/* Objective Coordinator */}
      <Panel>
        <PanelHeader
          title="AEVRIT PRIME — Objective Coordinator"
          subtitle="Decomposes an objective, delegates bounded tasks in parallel, resolves conflicts, and records real tool evidence"
          icon={<GitBranch className="w-4 h-4 text-[var(--accent-cyan)]" />}
        />
        <form onSubmit={handleLaunchMission} className="p-4 flex flex-wrap items-center gap-2">
          <input
            className={inputClass + ' flex-1 min-w-[260px]'}
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            aria-label="Mission objective"
            placeholder="Describe a multi-step objective for AEVRIT PRIME to coordinate..."
          />
          <label className="flex items-center gap-1.5 text-xs text-[var(--obs-text-secondary)] px-1 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={useAiSynthesis}
              onChange={(e) => setUseAiSynthesis(e.target.checked)}
              className="accent-[var(--obs-cyan)]"
            />
            AI Answer (local when cloud is disabled)
          </label>
          <Button type="submit" disabled={running || !objective.trim()}>
            <Play className="w-3.5 h-3.5 mr-1.5" />
            {running ? 'Coordinating...' : 'Run Mission'}
          </Button>
          <Button type="button" variant="ghost" disabled={benchmarking || !objective.trim()} onClick={() => void handleBenchmark()}>
            {benchmarking ? 'Benchmarking...' : 'Benchmark (records a mission)'}
          </Button>
        </form>
        {benchResult && (
          <div className="px-4 pb-4">
            <pre className="text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--surface-base)] p-3 rounded border border-[var(--border-subtle)] whitespace-pre-wrap break-all">
              {JSON.stringify(benchResult, null, 2)}
            </pre>
          </div>
        )}
      </Panel>

      {/* Recorded Delegations & Mission History (shown right below launcher) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Panel className="lg:col-span-1">
          <PanelHeader
            title="Mission History"
            subtitle="Persisted multi-agent executions"
            icon={<ShieldCheck className="w-4 h-4 text-[var(--obs-cyan)]" />}
          />
          {missions.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No missions recorded yet"
                description="Run an objective above to record real supervisor-specialist delegations."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--obs-line-subtle)] max-h-[460px] overflow-y-auto">
              {missions.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setSelectedMission(m)}
                  className={`w-full text-left p-3.5 space-y-1.5 hover:bg-[var(--obs-interactive)] cursor-pointer ${
                    selectedMission?.id === m.id ? 'bg-[var(--obs-interactive)] border-l-2 border-[var(--obs-cyan)]' : ''
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge tone={m.status === 'completed' ? 'ok' : m.status === 'failed' ? 'danger' : 'warn'}>
                      {m.status}
                    </StatusBadge>
                    <span className="text-[11px] font-mono text-[var(--obs-text-muted)]">{m.duration_ms ?? 0} ms</span>
                  </div>
                  <div className="text-xs text-[var(--obs-text)] line-clamp-2">{m.objective}</div>
                  <div className="text-[11px] font-mono text-[var(--obs-text-muted)]">
                    Agents: {(m.selected_agents || []).join(', ')}
                  </div>
                </button>
              ))}
            </div>
          )}
        </Panel>

        <Panel className="lg:col-span-2">
          <PanelHeader
            title="Mission Answer & Delegation Outputs"
            subtitle="Rendered strictly from real persisted AgentDelegation records"
            icon={<Wrench className="w-4 h-4 text-[var(--obs-cyan)]" />}
          />
          {!selectedMission ? (
            <div className="p-6">
              <EmptyState
                title="No delegation selected"
                description="Launch or select a mission to inspect the synthesized answer, specialist outputs, tools used, and conflict resolutions."
              />
            </div>
          ) : (
            <div className="p-4 space-y-4">
              {selectedMission.final_summary && (
                <div className="p-4 border border-[var(--obs-cyan)]/35 rounded bg-[var(--obs-canvas)] space-y-2">
                  <div className="text-[10px] font-mono uppercase tracking-[0.14em] text-[var(--obs-cyan)]">
                    Final Answer — AEVRIT PRIME Synthesis
                  </div>
                  <div className="text-sm text-[var(--obs-text)] whitespace-pre-wrap leading-relaxed">
                    {selectedMission.final_summary}
                  </div>
                </div>
              )}

              {selectedMission.conflicts_resolved && selectedMission.conflicts_resolved.length > 0 && (
                <div className="p-3 border border-[var(--obs-line)] rounded bg-[var(--obs-canvas-2)] space-y-1">
                  <div className="text-[11px] font-mono uppercase text-[var(--obs-cyan)]">
                    Conflict & Policy Notes ({selectedMission.conflicts_resolved.length})
                  </div>
                  {selectedMission.conflicts_resolved.map((c, idx) => (
                    <div key={idx} className="text-xs text-[var(--obs-text-secondary)]">
                      • {c}
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-3">
                {(selectedMission.delegations || []).map((del) => (
                  <div
                    key={del.id}
                    className="p-3.5 border border-[var(--obs-line)] rounded bg-[var(--obs-canvas)] space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs font-mono">
                        <span className="text-[var(--obs-text-muted)]">{del.parent_agent_id.toUpperCase()} →</span>
                        <span className="font-semibold text-[var(--obs-cyan)]">{del.agent_id.toUpperCase()}</span>
                        <span className="text-[var(--obs-text-muted)]">(depth {del.depth})</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge tone={del.status === 'completed' ? 'ok' : del.status === 'failed' ? 'danger' : 'warn'}>
                          {del.status}
                        </StatusBadge>
                        <span className="text-[11px] font-mono text-[var(--obs-text-muted)]">{del.duration_ms ?? 0} ms</span>
                      </div>
                    </div>

                    {del.permitted_tools_used.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {del.permitted_tools_used.map((t) => (
                          <span
                            key={t}
                            className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-[var(--obs-canvas-2)] text-[var(--obs-text-secondary)] border border-[var(--obs-line-subtle)]"
                          >
                            {t}
                          </span>
                        ))}
                      </div>
                    )}

                    {del.error && <Banner tone="error">{del.error}</Banner>}

                    {del.status !== 'completed' ? (
                      <p className="text-xs text-[var(--obs-text-secondary)]">No specialist result is available.</p>
                    ) : Boolean(del.output?.model_analysis) ? (
                      <div className="text-xs text-[var(--obs-text)] whitespace-pre-wrap leading-relaxed bg-[var(--obs-canvas-2)] p-3 rounded border border-[var(--obs-line-subtle)]">
                        {String(del.output.model_analysis)}
                      </div>
                    ) : (
                      <div className="text-xs text-[var(--obs-text-secondary)] space-y-1 bg-[var(--obs-canvas-2)] p-3 rounded border border-[var(--obs-line-subtle)]">
                        {del.agent_id === 'career' && (
                          <>
                            <div>
                              Evaluated <strong className="text-[var(--obs-text)]">{String(del.output?.evaluated_count ?? 0)}</strong> opportunities against verified profile ({String(del.output?.verified_skills_count ?? 0)} skills).
                            </div>
                            {Array.isArray(del.output?.shortlist) &&
                              (del.output.shortlist as Array<Record<string, unknown>>).map((item, i) => (
                                <div key={i} className="truncate">
                                  • <strong className="text-[var(--obs-text)]">{String(item.title || '')}</strong>
                                  {item.company ? ` @ ${String(item.company)}` : ''}
                                </div>
                              ))}
                          </>
                        )}
                        {del.agent_id === 'comm' && (
                          <div>
                            Gmail: <strong className="text-[var(--obs-text)]">{del.output?.gmail_connected ? 'connected' : 'offline'}</strong> · Local drafts: <strong className="text-[var(--obs-text)]">{String(del.output?.existing_local_drafts ?? 0)}</strong> (approval-gated)
                          </div>
                        )}
                        {del.agent_id === 'flow' && (
                          <div>
                            Scheduled jobs: <strong className="text-[var(--obs-text)]">{Array.isArray(del.output?.scheduled_jobs) ? del.output.scheduled_jobs.length : 0}</strong> · Tracked deadlines: <strong className="text-[var(--obs-text)]">{Array.isArray(del.output?.upcoming_deadlines) ? del.output.upcoming_deadlines.length : 0}</strong>
                          </div>
                        )}
                        {del.agent_id === 'watch' && (
                          <div>
                            Health: <strong className="text-[var(--obs-text)]">{del.output?.health_ok ? 'OK' : 'Issues detected'}</strong> · Failed agent runs: {String(del.output?.failed_agent_runs ?? 0)} · Failed job runs: {String(del.output?.failed_job_runs ?? 0)}
                          </div>
                        )}
                        {(del.agent_id === 'research' || del.agent_id === 'knowledge') && (
                          <div>
                            {String(del.output?.summary || (del.output?.insufficient_evidence ? 'No matching local knowledge documents found yet.' : 'Completed grounded lookup.'))}
                          </div>
                        )}
                      </div>
                    )}

                    <details className="text-[11px]">
                      <summary className="cursor-pointer font-mono text-[var(--obs-text-muted)] hover:text-[var(--obs-text-secondary)]">
                        View raw tool data (JSON)
                      </summary>
                      <pre className="mt-2 font-mono text-[var(--obs-text-secondary)] bg-[var(--obs-canvas-2)] p-2.5 rounded border border-[var(--obs-line-subtle)] overflow-x-auto max-h-48">
                        {JSON.stringify(del.output, null, 2)}
                      </pre>
                    </details>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>
      </div>

      {/* Agent Registry */}
      <Panel>
        <PanelHeader
          title="Logical Agent Registry"
          subtitle="Shared Hermes/backend runtime with strict per-agent tool, memory, and budget policies"
          icon={<Cpu className="w-4 h-4 text-[var(--obs-cyan)]" />}
        />
        {loading ? (
          <div className="p-6 text-xs font-mono text-[var(--obs-text-muted)]">Loading agent registry...</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 p-4">
            {agents.map((ag) => (
              <div
                key={ag.id}
                className="p-3.5 border border-[var(--obs-line-subtle)] rounded bg-[var(--obs-canvas)] space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-[var(--obs-text)]">{ag.name}</span>
                  <StatusBadge tone={ag.can_delegate ? 'accent' : 'neutral'}>
                    {ag.can_delegate ? 'supervisor' : 'specialist'}
                  </StatusBadge>
                </div>
                <div className="text-xs font-mono text-[var(--obs-cyan)]">{ag.role}</div>
                <p className="text-xs text-[var(--obs-text-secondary)] leading-relaxed">{ag.responsibility}</p>
                <div className="pt-1 border-t border-[var(--obs-line-subtle)] text-[11px] font-mono text-[var(--obs-text-muted)] space-y-0.5">
                  <div>Model: {ag.model_policy}</div>
                  <div>Memory: {ag.memory_access_policy}</div>
                  <div>
                    Budget: {ag.task_budget} steps • {ag.timeout_seconds}s • {(ag.context_limit_chars / 1000).toFixed(0)}k chars
                  </div>
                </div>
                <div className="flex flex-wrap gap-1 pt-1">
                  {ag.permitted_tools.map((t) => (
                    <span
                      key={t}
                      className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-[var(--obs-canvas-2)] text-[var(--obs-text-secondary)] border border-[var(--obs-line-subtle)]"
                    >
                      {t}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  )
}
