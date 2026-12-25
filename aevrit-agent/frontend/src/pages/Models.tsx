/** OBSIDIAN Model Routing Workspace — Privacy-Aware & Hardware-Qualified Routing (Phase 17). */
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
import { Cpu, GitCompare, Sliders } from 'lucide-react'
import { type LLMUsageSummary } from '../lib/api'

interface ProviderInfo {
  id: string
  name: string
  kind: string
  configured: boolean
  available: boolean
  allow_cloud_processing?: boolean
  models: (string | { name: string; size_gb: number; fits_rtx3050_6gb: boolean; qualification: string })[]
  note?: string
}

interface ProvidersStatus {
  hardware: { gpu: string; vram_gb: number; safe_budget_gb: number }
  allow_cloud_processing: boolean
  providers: ProviderInfo[]
}

interface RouteLog {
  id: number
  task_label: string
  complexity: string
  sensitivity: string
  decision: string
  provider: string
  model: string
  allowed: boolean
  reason: string
  latency_ms: number
}

export default function Models() {
  const [status, setStatus] = useState<ProvidersStatus | null>(null)
  const [logs, setLogs] = useState<RouteLog[]>([])
  const [taskLabel, setTaskLabel] = useState('summarize_private_inbox')
  const [complexity, setComplexity] = useState<'deterministic' | 'lightweight' | 'complex_reasoning'>('lightweight')
  const [sensitivity, setSensitivity] = useState<'public' | 'private' | 'restricted'>('private')
  const [lastDecision, setLastDecision] = useState<RouteLog | null>(null)
  const [evaluating, setEvaluating] = useState(false)
  const [capabilities, setCapabilities] = useState<Record<string, Record<string, unknown>>>({})
  const [usage, setUsage] = useState<LLMUsageSummary | null>(null)
  const [benchTarget, setBenchTarget] = useState('qwen2.5:3b-instruct-q4_K_M')
  const [benchOutput, setBenchOutput] = useState<Record<string, unknown> | null>(null)
  const [benchmarking, setBenchmarking] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setErr(null)
    try {
      const [pRes, lRes, cRes, uRes] = await Promise.all([
        fetch('/api/routing/providers').then((r) => r.json()),
        fetch('/api/routing/logs').then((r) => r.json()),
        fetch('/api/routing/capabilities').then((r) => r.json()),
        fetch('/api/models/usage').then((r) => r.json()).catch(() => null),
      ])
      setStatus(pRes)
      setLogs(lRes.logs || [])
      setCapabilities(cRes.capabilities || {})
      if (uRes) setUsage(uRes)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleEvaluate = async (e: React.FormEvent) => {
    e.preventDefault()
    setEvaluating(true)
    setErr(null)
    try {
      const res = await fetch('/api/routing/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          task_label: taskLabel.trim() || 'manual_check',
          complexity,
          sensitivity,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Routing evaluation failed')
      setLastDecision(data)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setEvaluating(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Model Routing"
        subtitle="Deterministic-first, privacy-guarded routing across local RTX 3050 6GB qualification and authorized cloud providers."
        actions={
          status ? (
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge tone="accent">
                {status.hardware.gpu} ({status.hardware.vram_gb}GB / {status.hardware.safe_budget_gb}GB safe)
              </StatusBadge>
              <StatusBadge tone={status.allow_cloud_processing ? 'warn' : 'ok'}>
                {status.allow_cloud_processing ? 'Cloud Allowed' : 'Cloud Blocked for Private'}
              </StatusBadge>
            </div>
          ) : null
        }
      />

      {err && <Banner tone="error">{err}</Banner>}
      {usage?.cloud_warning && (
        <Banner tone="warn">
          {usage.cloud_warning}
        </Banner>
      )}

      {/* Multi-Model Router Telemetry */}
      {usage && (
        <Panel>
          <PanelHeader
            title="Multi-Model Router Usage & Cost Telemetry"
            subtitle="Live aggregates from llm_usage_logs across Hermes, Gemini, and OpenAI"
            icon={<Sliders className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-4">
            <div className="p-3 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)]">
              <div className="text-[11px] text-[var(--text-muted)]">Total Requests</div>
              <div className="text-lg font-mono font-semibold text-[var(--text-primary)]">{usage.total_requests}</div>
            </div>
            <div className="p-3 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)]">
              <div className="text-[11px] text-[var(--text-muted)]">Estimated Cost</div>
              <div className="text-lg font-mono font-semibold text-[var(--obs-cyan)]">
                ${Number(usage.total_cost_usd || 0).toFixed(4)}
              </div>
            </div>
            <div className="p-3 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)]">
              <div className="text-[11px] text-[var(--text-muted)]">Prompt Tokens</div>
              <div className="text-lg font-mono font-semibold text-[var(--text-primary)]">{usage.total_prompt_tokens}</div>
            </div>
            <div className="p-3 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)]">
              <div className="text-[11px] text-[var(--text-muted)]">Completion Tokens</div>
              <div className="text-lg font-mono font-semibold text-[var(--text-primary)]">{usage.total_completion_tokens}</div>
            </div>
          </div>
        </Panel>
      )}

      {/* Configured Providers */}
      <Panel>
        <PanelHeader
          title="Configured Providers & Local Qualification"
          subtitle="Live loopback probe for Ollama alongside configured Hermes cloud provider"
          icon={<Cpu className="w-4 h-4 text-[var(--accent-cyan)]" />}
        />
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 p-4">
          {(status?.providers || []).map((p) => (
            <div
              key={p.id}
              className="p-3.5 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium text-[var(--text-primary)]">{p.name}</span>
                <StatusBadge tone={p.available ? 'ok' : p.configured ? 'warn' : 'neutral'}>
                  {p.available ? 'available' : p.configured ? 'offline' : 'not_configured'}
                </StatusBadge>
              </div>
              <div className="text-[11px] font-mono text-[var(--text-muted)]">Kind: {p.kind}</div>
              {p.note && <div className="text-xs text-[var(--text-secondary)]">{p.note}</div>}
              {p.models.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1">
                  {p.models.map((m, i) => (
                    <span
                      key={i}
                      className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-[var(--surface-elevated)] text-[var(--text-secondary)] border border-[var(--border-subtle)]"
                    >
                      {typeof m === 'string' ? m : `${m.name} (${m.size_gb}GB • ${m.qualification})`}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </Panel>

      {/* Policy Evaluator & Decision Log */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Panel className="lg:col-span-1">
          <PanelHeader
            title="Policy Evaluator"
            subtitle="Test deterministic, local, cloud & safe-refusal rules"
            icon={<Sliders className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          <form onSubmit={handleEvaluate} className="p-4 space-y-3">
            <input
              className={inputClass + ' w-full'}
              value={taskLabel}
              onChange={(e) => setTaskLabel(e.target.value)}
              placeholder="Task label..."
            />
            <select
              className={inputClass + ' w-full'}
              value={complexity}
              onChange={(e) => setComplexity(e.target.value as typeof complexity)}
            >
              <option value="deterministic">deterministic (no LLM)</option>
              <option value="lightweight">lightweight</option>
              <option value="complex_reasoning">complex_reasoning</option>
            </select>
            <select
              className={inputClass + ' w-full'}
              value={sensitivity}
              onChange={(e) => setSensitivity(e.target.value as typeof sensitivity)}
            >
              <option value="public">public</option>
              <option value="private">private</option>
              <option value="restricted">restricted</option>
            </select>
            <Button type="submit" disabled={evaluating} className="w-full justify-center">
              {evaluating ? 'Evaluating...' : 'Evaluate & Log Route'}
            </Button>

            {lastDecision && (
              <div className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-1 text-xs">
                <div className="flex items-center justify-between">
                  <StatusBadge tone={lastDecision.allowed ? 'ok' : 'danger'}>
                    {lastDecision.decision}
                  </StatusBadge>
                  <span className="font-mono text-[var(--text-muted)]">{lastDecision.latency_ms} ms</span>
                </div>
                <div className="font-mono text-[var(--accent-cyan)]">
                  {lastDecision.provider} / {lastDecision.model}
                </div>
                <div className="text-[var(--text-secondary)]">{lastDecision.reason}</div>
              </div>
            )}
          </form>
        </Panel>

        <Panel className="lg:col-span-2">
          <PanelHeader
            title="Recorded Routing Decisions"
            subtitle="Measured latency & policy enforcement audit trail"
            icon={<GitCompare className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          {logs.length === 0 ? (
            <div className="p-6">
              <EmptyState
                title="No routing decisions logged yet"
                description="Run the Policy Evaluator on the left to record a deterministic, local, cloud, or safe-refusal decision."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-subtle)] max-h-[380px] overflow-y-auto">
              {logs.map((l) => (
                <div key={l.id} className="p-3 flex items-start justify-between gap-3 text-xs">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-[var(--text-primary)]">{l.task_label}</span>
                      <StatusBadge tone="neutral">{l.complexity}</StatusBadge>
                      <StatusBadge tone={l.sensitivity === 'public' ? 'neutral' : 'warn'}>{l.sensitivity}</StatusBadge>
                    </div>
                    <div className="font-mono text-[11px] text-[var(--accent-cyan)]">
                      {l.provider} • {l.model}
                    </div>
                    <div className="text-[var(--text-secondary)]">{l.reason}</div>
                  </div>
                  <div className="flex flex-col items-end gap-1 shrink-0">
                    <StatusBadge tone={l.allowed ? 'ok' : 'danger'}>{l.decision}</StatusBadge>
                    <span className="font-mono text-[11px] text-[var(--text-muted)]">{l.latency_ms} ms</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      {/* INFERENCE Capability Registry & Live Local Probe */}
      <Panel>
        <PanelHeader
          title="Provider Capability Registry & Local RTX 3050 Benchmark"
          subtitle="Tool support, structured JSON, context limits, and live Ollama availability probe"
          icon={<Cpu className="w-4 h-4 text-[var(--accent-cyan)]" />}
          actions={
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Local benchmark model"
                className={inputClass + ' text-xs'}
                value={benchTarget}
                onChange={(e) => setBenchTarget(e.target.value)}
              >
                <option value="qwen2.5:3b-instruct-q4_K_M">qwen2.5:3b-instruct-q4_K_M</option>
                <option value="llama3.2:3b-instruct-q4_K_M">llama3.2:3b-instruct-q4_K_M</option>
                <option value="phi3:mini-4k-instruct-q4">phi3:mini-4k-instruct-q4</option>
              </select>
              <Button
                type="button"
                variant="ghost"
                disabled={benchmarking}
                onClick={async () => {
                  setBenchmarking(true)
                  try {
                    const res = await fetch('/api/routing/benchmark', {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ model: benchTarget }),
                    })
                    setBenchOutput(await res.json())
                  } finally {
                    setBenchmarking(false)
                  }
                }}
              >
                {benchmarking ? 'Probing...' : 'Probe Local Ollama'}
              </Button>
            </div>
          }
        />
        <div className="p-4 space-y-3">
          {benchOutput && (
            <pre className="text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--surface-base)] p-3 rounded border border-[var(--border-subtle)] overflow-x-auto">
              {JSON.stringify(benchOutput, null, 2)}
            </pre>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
            {Object.entries(capabilities).map(([name, cap]) => (
              <div key={name} className="p-2.5 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)] text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[var(--text-primary)] truncate">{name}</span>
                  <StatusBadge tone={cap.fits_rtx3050_6gb ? 'ok' : 'danger'}>
                    {cap.fits_rtx3050_6gb ? `${String(cap.est_vram_gb)}GB` : `${String(cap.est_vram_gb)}GB >5GB`}
                  </StatusBadge>
                </div>
                <div className="text-[11px] font-mono text-[var(--text-muted)]">
                  {String(cap.privacy_tier)} • tools:{String(cap.supports_tools)} • json:{String(cap.supports_structured_json)}
                </div>
              </div>
            ))}
          </div>
        </div>
      </Panel>
    </div>
  )
}
