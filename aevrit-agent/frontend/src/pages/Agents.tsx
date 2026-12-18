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

const SAMPLE_OBJECTIVE =
  'Find relevant AI/ML internships, evaluate them against my verified profile, prepare a shortlist, and generate suitable application drafts.'

export default function Agents() {
  const [agents, setAgents] = useState<AgentSpec[]>([])
  const [missions, setMissions] = useState<MultiAgentMission[]>([])
  const [selectedMission, setSelectedMission] = useState<MultiAgentMission | null>(null)
  const [objective, setObjective] = useState('')
  const [running, setRunning] = useState(false)
  const [benchmarking, setBenchmarking] = useState(false)
  const [benchResult, setBenchResult] = useState<Record<string, unknown> | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const [aRes, mRes] = await Promise.all([
        fetch('/api/agents').then((r) => r.json()),
        fetch('/api/agents/missions').then((r) => r.json()),
      ])
      setAgents(aRes.agents || [])
      const mList: MultiAgentMission[] = mRes.missions || []
      setMissions(mList)
      if (mList.length > 0 && !selectedMission) {
        setSelectedMission(mList[0])
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [selectedMission])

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
        body: JSON.stringify({ objective: objective.trim() }),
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
      const targetObj = objective.trim() || SAMPLE_OBJECTIVE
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
          actions={
            <button
              type="button"
              onClick={() => setObjective(SAMPLE_OBJECTIVE)}
              className="text-xs font-mono text-[var(--accent-cyan)] hover:underline"
            >
              Use Career+Research+Comm benchmark
            </button>
          }
        />
        <form onSubmit={handleLaunchMission} className="p-4 flex gap-2">
          <input
            className={inputClass + ' flex-1'}
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="Describe a multi-step objective for AEVRIT PRIME to coordinate..."
          />
          <Button type="submit" disabled={running || !objective.trim()}>
            <Play className="w-3.5 h-3.5 mr-1.5" />
            {running ? 'Coordinating...' : 'Run Mission'}
          </Button>
          <Button type="button" variant="ghost" disabled={benchmarking} onClick={() => void handleBenchmark()}>
            {benchmarking ? 'Benchmarking...' : 'Benchmark Single vs Multi'}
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

      {/* Agent Registry */}
      <Panel>
        <PanelHeader
          title="Logical Agent Registry"
          subtitle="Shared Hermes/backend runtime with strict per-agent tool, memory, and budget policies"
          icon={<Cpu className="w-4 h-4 text-[var(--accent-cyan)]" />}
        />
        {loading ? (
          <div className="p-6 text-xs font-mono text-[var(--text-muted)]">Loading agent registry...</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 p-4">
            {agents.map((ag) => (
              <div
                key={ag.id}
                className="p-3.5 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-[var(--text-primary)]">{ag.name}</span>
                  <StatusBadge tone={ag.can_delegate ? 'accent' : 'neutral'}>
                    {ag.can_delegate ? 'supervisor' : 'specialist'}
                  </StatusBadge>
                </div>
                <div className="text-xs font-mono text-[var(--accent-cyan)]">{ag.role}</div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{ag.responsibility}</p>
                <div className="pt-1 border-t border-[var(--border-subtle)] text-[11px] font-mono text-[var(--text-muted)] space-y-0.5">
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
                      className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-[var(--surface-elevated)] text-[var(--text-secondary)] border border-[var(--border-subtle)]"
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

      {/* Recorded Delegations & Mission History */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Panel className="lg:col-span-1">
          <PanelHeader
            title="Mission History"
            subtitle="Persisted multi-agent executions"
            icon={<ShieldCheck className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          {missions.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No missions recorded yet"
                description="Run an objective above to record real supervisor-specialist delegations."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-subtle)] max-h-[420px] overflow-y-auto">
              {missions.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setSelectedMission(m)}
                  className={`w-full text-left p-3.5 space-y-1.5 hover:bg-[var(--surface-elevated)] ${
                    selectedMission?.id === m.id ? 'bg-[var(--surface-elevated)] border-l-2 border-[var(--accent-cyan)]' : ''
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge tone={m.status === 'completed' ? 'ok' : m.status === 'failed' ? 'danger' : 'warn'}>
                      {m.status}
                    </StatusBadge>
                    <span className="text-[11px] font-mono text-[var(--text-muted)]">{m.duration_ms ?? 0} ms</span>
                  </div>
                  <div className="text-xs text-[var(--text-primary)] line-clamp-2">{m.objective}</div>
                  <div className="text-[11px] font-mono text-[var(--text-muted)]">
                    Agents: {(m.selected_agents || []).join(', ')}
                  </div>
                </button>
              ))}
            </div>
          )}
        </Panel>

        <Panel className="lg:col-span-2">
          <PanelHeader
            title="Recorded Delegation Graph & Outputs"
            subtitle="Rendered strictly from real persisted AgentDelegation records"
            icon={<Wrench className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          {!selectedMission ? (
            <div className="p-6">
              <EmptyState
                title="No delegation selected"
                description="Launch or select a mission to inspect specialist delegations, tools used, and conflict resolutions."
              />
            </div>
          ) : (
            <div className="p-4 space-y-4">
              {selectedMission.final_summary && (
                <div className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] text-xs font-mono text-[var(--text-primary)] whitespace-pre-wrap">
                  {selectedMission.final_summary}
                </div>
              )}

              {selectedMission.conflicts_resolved && selectedMission.conflicts_resolved.length > 0 && (
                <div className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-elevated)] space-y-1">
                  <div className="text-[11px] font-mono uppercase text-[var(--accent-cyan)]">
                    Conflict & Policy Notes ({selectedMission.conflicts_resolved.length})
                  </div>
                  {selectedMission.conflicts_resolved.map((c, idx) => (
                    <div key={idx} className="text-xs text-[var(--text-secondary)]">
                      • {c}
                    </div>
                  ))}
                </div>
              )}

              <div className="space-y-3">
                {(selectedMission.delegations || []).map((del) => (
                  <div
                    key={del.id}
                    className="p-3.5 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs font-mono">
                        <span className="text-[var(--text-muted)]">{del.parent_agent_id.toUpperCase()} →</span>
                        <span className="font-semibold text-[var(--accent-cyan)]">{del.agent_id.toUpperCase()}</span>
                        <span className="text-[var(--text-muted)]">(depth {del.depth})</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge tone={del.status === 'completed' ? 'ok' : del.status === 'failed' ? 'danger' : 'warn'}>
                          {del.status}
                        </StatusBadge>
                        <span className="text-[11px] font-mono text-[var(--text-muted)]">{del.duration_ms ?? 0} ms</span>
                      </div>
                    </div>

                    {del.permitted_tools_used.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {del.permitted_tools_used.map((t) => (
                          <span
                            key={t}
                            className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-[var(--surface-elevated)] text-[var(--text-secondary)] border border-[var(--border-subtle)]"
                          >
                            {t}
                          </span>
                        ))}
                      </div>
                    )}

                    {del.error && <Banner tone="error">{del.error}</Banner>}

                    <pre className="text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--surface-elevated)] p-2.5 rounded border border-[var(--border-subtle)] overflow-x-auto max-h-48">
                      {JSON.stringify(del.output, null, 2)}
                    </pre>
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
