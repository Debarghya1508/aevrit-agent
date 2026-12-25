/** Aevrit Flow — Automation Centre (durable schedules, recovery, non-overlapping runs & history). */
import { useCallback, useEffect, useState } from 'react'
import { api, type FlowJob } from '../lib/api'
import {
  Banner,
  Button,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  Input,
  Select,
} from '../components/ui'
import { Ban, Play, Plus, Power, RefreshCw, RotateCcw, Sparkles } from 'lucide-react'

interface FlowRun {
  id: number
  job_id: number
  job_name?: string
  status: string
  attempt?: number
  trigger_type?: string
  started_at: string | null
  finished_at: string | null
  error: string | null
  output: Record<string, unknown> | null
}

export default function Flow() {
  const [jobs, setJobs] = useState<FlowJob[]>([])
  const [workflows, setWorkflows] = useState<string[]>([])
  const [runs, setRuns] = useState<FlowRun[]>([])
  const [showCreate, setShowCreate] = useState(false)

  // New / custom job form
  const [jobName, setJobName] = useState('')
  const [workflow, setWorkflow] = useState('daily_productivity_summary')
  const [schedType, setSchedType] = useState<'interval' | 'cron' | 'once'>('interval')
  const [minutes, setMinutes] = useState('60')
  const [hour, setHour] = useState('9')
  const [minute, setMinute] = useState('0')
  const [runAt, setRunAt] = useState('')
  const [timezone, setTimezone] = useState('Asia/Kolkata')
  const [missedPolicy, setMissedPolicy] = useState('run_once')

  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')

  // Phase 27: AEVRIT FORGE NL Workflow Builder
  const [forgePrompt, setForgePrompt] = useState('')
  const [forgeResult, setForgeResult] = useState('')
  const [forgePreview, setForgePreview] = useState<{
    spec: {
      name: string
      trigger_type: string
      cron_spec: Record<string, unknown>
      steps: { step_key: string; title: string; tool_name: string; depends_on: string[] }[]
    }
    dry_run: { dry_run: boolean; external_writes: boolean; step_count: number; trace: { step_key: string; simulated_status: string }[] }
  } | null>(null)
  const [forgeList, setForgeList] = useState<
    { id: string; name: string; natural_language_prompt: string; version: number; status: string; scheduled_job_id: number | null; spec: { steps: { tool_name: string }[] } }[]
  >([])
  const [forgeLoading, setForgeLoading] = useState(false)

  const loadForge = useCallback(async () => {
    try {
      const res = await fetch('/api/forge/workflows').then((r) => r.json())
      setForgeList(res.workflows || [])
    } catch {
      /* ignore */
    }
  }, [])

  const load = useCallback(async () => {
    try {
      const [jRes, rRes] = await Promise.all([
        api.get<{ jobs: FlowJob[]; workflows?: string[] }>('/flow/jobs'),
        api.get<{ runs: FlowRun[] }>('/flow/runs?limit=25'),
      ])
      setJobs(jRes.jobs || [])
      if (jRes.workflows) setWorkflows(jRes.workflows)
      setRuns(rRes.runs || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    void load()
    void loadForge()
  }, [load, loadForge])

  const toggle = async (name: string, enabled: boolean) => {
    setErr('')
    setNotice('')
    try {
      await api.post(`/flow/jobs/${name}/toggle`, { enabled })
      setNotice(`Job '${name}' ${enabled ? 'resumed' : 'paused'}.`)
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const cancelJob = async (name: string) => {
    setErr('')
    setNotice('')
    try {
      await api.post(`/flow/jobs/${name}/cancel`)
      setNotice(`Cancelled job '${name}'.`)
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const runNow = async (name: string) => {
    setErr('')
    setNotice('')
    try {
      const out = await api.post<{
        ok?: boolean
        skipped?: boolean
        reason?: string
        error?: string
      }>(`/flow/run/${name}`)
      if (out.skipped) {
        setNotice(`Job '${name}' skipped (${out.reason || 'overlap prevented'}).`)
      } else if (out.ok === false) {
        setErr(`Job '${name}' failed: ${out.error || 'unknown error'}`)
      } else {
        setNotice(`Job '${name}' completed cleanly.`)
      }
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const createJob = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!jobName.trim()) return
    setErr('')
    setNotice('')
    const schedule_spec =
      schedType === 'interval'
        ? { type: 'interval', minutes: Math.max(1, Number(minutes) || 30) }
        : schedType === 'once'
          ? { type: 'once', run_at: runAt }
          : { type: 'cron', hour: Number(hour) || 0, minute: Number(minute) || 0 }
    try {
      await api.post('/flow/jobs', {
        name: jobName.trim(),
        workflow,
        schedule_spec,
        timezone,
        missed_policy: missedPolicy,
        max_retries: 2,
        enabled: true,
      })
      setNotice(`Saved scheduled job '${jobName.trim()}'.`)
      setJobName('')
      setShowCreate(false)
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const statusTone = (status: string | null, enabled: boolean) => {
    if (!enabled) return 'neutral' as const
    if (status === 'success') return 'ok' as const
    if (status === 'failed' || status === 'interrupted') return 'danger' as const
    return 'accent' as const
  }

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Aevrit Flow"
        subtitle="Durable APScheduler workflows with restart recovery, overlap prevention, bounded retries, and missed-job policies."
        meta={
          <StatusBadge tone="accent" dot>
            {jobs.filter((j) => j.enabled).length}/{jobs.length} active
          </StatusBadge>
        }
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => void load()}>
              <RefreshCw size={13} /> Refresh
            </Button>
            <Button variant="primary" size="sm" onClick={() => setShowCreate((v) => !v)}>
              <Plus size={14} /> Schedule Job
            </Button>
          </>
        }
      />

      <Banner tone="info">
        <span className="text-xs">
          <strong>Scheduling Authority:</strong> APScheduler runs locally on this device. Local
          background jobs require AEVRIT and your laptop to be awake; missed jobs follow each job&apos;s
          missed-job policy on restart.
        </span>
      </Banner>

      {err && (
        <Banner tone="error" onDismiss={() => setErr('')}>
          {err}
        </Banner>
      )}
      {notice && (
        <Banner tone="success" onDismiss={() => setNotice('')}>
          {notice}
        </Banner>
      )}

      {showCreate && (
        <Panel elevated>
          <PanelHeader
            title="Create Custom / One-Time Job"
            actions={
              <Button variant="ghost" size="sm" onClick={() => setShowCreate(false)}>
                Cancel
              </Button>
            }
          />
          <form onSubmit={createJob} className="space-y-3 p-4">
            <div className="grid gap-2.5 sm:grid-cols-3">
              <Input
                required
                value={jobName}
                onChange={(e) => setJobName(e.target.value)}
                placeholder="Job name (e.g. evening_check)"
                aria-label="Job name"
              />
              <Select
                value={workflow}
                onChange={(e) => setWorkflow(e.target.value)}
                aria-label="Workflow"
              >
                {(workflows.length
                  ? workflows
                  : [
                      'daily_productivity_summary',
                      'morning_briefing',
                      'check_deadlines',
                      'check_important_emails',
                      'discover_opportunities',
                      'prepare_follow_up_drafts',
                      'weekly_career_report',
                    ]
                ).map((w) => (
                  <option key={w} value={w}>
                    {w}
                  </option>
                ))}
              </Select>
              <Select
                value={schedType}
                onChange={(e) => setSchedType(e.target.value as typeof schedType)}
                aria-label="Schedule type"
              >
                <option value="interval">Recurring Interval</option>
                <option value="cron">Daily Cron Time</option>
                <option value="once">One-Time Run</option>
              </Select>
            </div>
            <div className="grid gap-2.5 sm:grid-cols-4">
              {schedType === 'interval' && (
                <Input
                  value={minutes}
                  onChange={(e) => setMinutes(e.target.value)}
                  placeholder="Every N minutes"
                  aria-label="Interval minutes"
                />
              )}
              {schedType === 'cron' && (
                <>
                  <Input
                    value={hour}
                    onChange={(e) => setHour(e.target.value)}
                    placeholder="Hour (0-23)"
                    aria-label="Cron hour"
                  />
                  <Input
                    value={minute}
                    onChange={(e) => setMinute(e.target.value)}
                    placeholder="Minute (0-59)"
                    aria-label="Cron minute"
                  />
                </>
              )}
              {schedType === 'once' && (
                <Input
                  required
                  type="datetime-local"
                  value={runAt}
                  onChange={(e) => setRunAt(e.target.value)}
                  aria-label="One-time run timestamp"
                />
              )}
              <Select
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                aria-label="Job timezone"
              >
                <option value="Asia/Kolkata">Asia/Kolkata</option>
                <option value="UTC">UTC</option>
                <option value="America/New_York">America/New_York</option>
              </Select>
              <Select
                value={missedPolicy}
                onChange={(e) => setMissedPolicy(e.target.value)}
                aria-label="Missed job policy"
              >
                <option value="run_once">Missed: run_once</option>
                <option value="skip">Missed: skip</option>
                <option value="catch_up">Missed: catch_up</option>
              </Select>
            </div>
            <div className="flex justify-end">
              <Button type="submit" variant="primary" size="sm">
                Save Job
              </Button>
            </div>
          </form>
        </Panel>
      )}

      {/* Jobs Table */}
      <Panel className="overflow-hidden">
        <PanelHeader title={`Scheduled Jobs (${jobs.length})`} />
        <div className="overflow-x-auto p-4">
          <table className="w-full min-w-[740px] text-sm">
            <thead>
              <tr className="border-b border-[var(--obs-line-subtle)] text-left text-xs text-[var(--obs-text-muted)]">
                <th className="pb-2.5 font-medium">Job</th>
                <th className="pb-2.5 font-medium">Schedule & TZ</th>
                <th className="pb-2.5 font-medium">Missed Policy</th>
                <th className="pb-2.5 font-medium">Next Run</th>
                <th className="pb-2.5 font-medium">Last Run</th>
                <th className="pb-2.5 font-medium">Status</th>
                <th className="pb-2.5 text-right font-medium">Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--obs-line-subtle)]">
              {jobs.map((j) => (
                <tr key={j.id} className="align-top">
                  <td className="py-3 pr-3">
                    <div className="font-medium text-[var(--obs-text)]">{j.name}</div>
                    {j.last_error && (
                      <div
                        className="mt-0.5 max-w-xs truncate text-xs text-[var(--obs-critical)]"
                        title={j.last_error}
                      >
                        {j.last_error}
                      </div>
                    )}
                  </td>
                  <td className="py-3 pr-3 text-xs text-[var(--obs-text-secondary)]">
                    <div className="font-mono-tech">{j.schedule}</div>
                    <div className="text-[var(--obs-text-muted)]">{j.timezone || 'Asia/Kolkata'}</div>
                  </td>
                  <td className="py-3 pr-3 font-mono-tech text-xs text-[var(--obs-text-muted)]">
                    {j.missed_policy || 'run_once'}
                  </td>
                  <td className="py-3 pr-3 text-xs text-[var(--obs-text-muted)] tabular-nums">
                    {j.next_run_at ? new Date(j.next_run_at).toLocaleString() : '—'}
                  </td>
                  <td className="py-3 pr-3 text-xs text-[var(--obs-text-muted)] tabular-nums">
                    {j.last_run_at ? new Date(j.last_run_at).toLocaleString() : 'never'}
                  </td>
                  <td className="py-3 pr-3">
                    <StatusBadge tone={statusTone(j.last_status, j.enabled)} dot>
                      {j.enabled ? j.last_status || 'pending' : 'paused'}
                    </StatusBadge>
                  </td>
                  <td className="py-3 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-1.5">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => void runNow(j.name)}
                        disabled={!j.enabled}
                        title="Run now"
                        aria-label={`Run ${j.name} now`}
                      >
                        <Play size={12} />
                      </Button>
                      <Button
                        variant={j.enabled ? 'success' : 'secondary'}
                        size="sm"
                        onClick={() => void toggle(j.name, !j.enabled)}
                        title={j.enabled ? 'Pause' : 'Resume'}
                        aria-label={`${j.enabled ? 'Pause' : 'Resume'} ${j.name}`}
                      >
                        <Power size={12} />
                      </Button>
                      <Button
                        variant="danger"
                        size="sm"
                        onClick={() => void cancelJob(j.name)}
                        title="Cancel job"
                        aria-label={`Cancel ${j.name}`}
                      >
                        <Ban size={12} />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {/* Chronological Activity Timeline */}
      <Panel>
        <PanelHeader title={`Chronological Execution Timeline (${runs.length})`} />
        <div className="p-5">
          {runs.length === 0 ? (
            <p className="text-sm text-[var(--obs-text-muted)]">No runs recorded yet.</p>
          ) : (
            <ol className="relative ml-2 space-y-4 border-l border-[var(--obs-line-subtle)] pl-5">
              {runs.map((r) => {
                const dotColor =
                  r.status === 'success'
                    ? 'bg-[var(--obs-ok)]'
                    : r.status === 'failed' || r.status === 'interrupted'
                      ? 'bg-[var(--obs-critical)]'
                      : 'bg-[var(--obs-cyan)]'
                return (
                  <li key={r.id} className="relative space-y-1 text-xs">
                    <span
                      className={`absolute -left-[25px] top-1.5 h-2 w-2 rounded-full ${dotColor}`}
                      aria-hidden="true"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge tone={statusTone(r.status, true)}>{r.status}</StatusBadge>
                      <span className="font-medium text-[var(--obs-text)]">
                        {r.job_name || `job#${r.job_id}`}
                      </span>
                      <span className="text-[var(--obs-text-muted)]">
                        {r.trigger_type || 'manual'} · attempt {r.attempt ?? 1}
                      </span>
                      <span className="font-mono-tech text-[var(--obs-text-muted)] tabular-nums ml-auto">
                        {r.started_at ? new Date(r.started_at).toLocaleString() : ''}
                      </span>
                    </div>
                    {r.error && <div className="text-[var(--obs-critical)]">{r.error}</div>}
                    {r.output && (
                      <details>
                        <summary className="cursor-pointer text-[11px] text-[var(--obs-text-muted)] hover:text-[var(--obs-text)]">
                          Execution output
                        </summary>
                        <pre className="mt-1 overflow-x-auto rounded bg-[var(--obs-canvas)] border border-[var(--obs-line-subtle)] p-2.5 font-mono-tech text-[11px] text-[var(--obs-text-secondary)]">
                          {JSON.stringify(r.output, null, 2)}
                        </pre>
                      </details>
                    )}
                  </li>
                )
              })}
            </ol>
          )}
        </div>
      </Panel>

      {/* Phase 27: AEVRIT FORGE — Natural-Language Workflow Builder */}
      <Panel>
        <PanelHeader
          title="AEVRIT FORGE — Natural-Language Workflow Builder"
          subtitle="Compile natural-language instructions into validated, permission-checked workflows with dry-run, versioning & APScheduler registration"
          actions={
            <button
              type="button"
              onClick={() =>
                setForgePrompt(
                  'Every weekday morning, check recruiter emails, find relevant internships, update my shortlist, and prepare a summary.'
                )
              }
              className="text-xs font-mono text-[var(--obs-cyan)] hover:underline cursor-pointer"
            >
              Load weekday sample
            </button>
          }
        />
        <div className="p-5 space-y-4">
          <div className="flex flex-wrap gap-2">
            <Input
              className="flex-1 min-w-[260px]"
              value={forgePrompt}
              onChange={(e) => setForgePrompt(e.target.value)}
              placeholder="Describe a recurring workflow (e.g., Every weekday morning, check recruiter emails and prepare a summary)..."
            />
            <Button
              variant="secondary"
              size="sm"
              disabled={forgeLoading || !forgePrompt.trim()}
              onClick={async () => {
                setForgeLoading(true)
                setErr('')
                try {
                  const res = await fetch('/api/forge/preview', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ prompt: forgePrompt.trim() }),
                  })
                  const data = await res.json()
                  if (!res.ok) throw new Error(data.detail || 'Preview failed')
                  setForgePreview(data)
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                } finally {
                  setForgeLoading(false)
                }
              }}
            >
              <Sparkles size={12} /> Preview & Dry-Run
            </Button>
            <Button
              size="sm"
              disabled={forgeLoading || !forgePrompt.trim()}
              onClick={async () => {
                setForgeLoading(true)
                setErr('')
                setNotice('')
                try {
                  const res = await fetch('/api/forge/workflows', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ prompt: forgePrompt.trim() }),
                  })
                  const data = await res.json()
                  if (!res.ok) throw new Error(data.detail || 'Save failed')
                  setNotice(`Saved Forge workflow '${data.name}' (v${data.version}).`)
                  await loadForge()
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                } finally {
                  setForgeLoading(false)
                }
              }}
            >
              Save Workflow
            </Button>
          </div>

          {forgePreview && (
            <div className="p-3.5 rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] space-y-2 text-xs">
              <div className="flex items-center justify-between font-mono text-[var(--obs-cyan)]">
                <span>
                  PREVIEW: {forgePreview.spec.name} ({forgePreview.spec.trigger_type})
                </span>
                <span>
                  Dry-Run: {forgePreview.dry_run.step_count} steps · external_writes=false
                </span>
              </div>
              <div className="space-y-1.5">
                {forgePreview.spec.steps.map((s) => (
                  <div
                    key={s.step_key}
                    className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-[var(--obs-nav)] border border-[var(--obs-line-subtle)]"
                  >
                    <span className="text-[var(--obs-text)]">
                      <span className="font-mono text-[var(--obs-cyan)] mr-2">{s.step_key}</span>
                      {s.title}
                    </span>
                    <span className="font-mono text-[11px] text-[var(--obs-text-muted)]">
                      {s.tool_name} {s.depends_on.length > 0 ? `← ${s.depends_on.join(', ')}` : ''}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {forgeList.length > 0 && (
            <div className="divide-y divide-[var(--obs-line-subtle)] border border-[var(--obs-line)] rounded">
              {forgeList.map((wf) => (
                <div key={wf.id} className="p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-[var(--obs-text)]">{wf.name}</span>
                      <StatusBadge tone={wf.status === 'scheduled' ? 'ok' : 'neutral'}>
                        v{wf.version} · {wf.status}
                      </StatusBadge>
                    </div>
                    <div className="text-[11px] text-[var(--obs-text-muted)] truncate">{wf.natural_language_prompt}</div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {wf.version > 1 && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={async () => {
                          await fetch(`/api/forge/workflows/${wf.id}/rollback`, {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ version: wf.version - 1 }),
                          })
                          await loadForge()
                        }}
                      >
                        <RotateCcw size={11} /> Rollback
                      </Button>
                    )}
                    {wf.spec.steps.length === 1 && wf.spec.steps[0].tool_name === 'nexus_knowledge_search' ? <Button
                      variant="secondary"
                      size="sm"
                      disabled={forgeLoading}
                      onClick={async () => {
                        setForgeLoading(true)
                        setErr('')
                        setForgeResult('')
                        try {
                          const response = await api.post(`/forge/workflows/${wf.id}/run-nexus`)
                          setForgeResult(JSON.stringify(response, null, 2))
                        } catch (error) {
                          setErr(error instanceof Error ? error.message : 'Knowledge workflow failed')
                        } finally { setForgeLoading(false) }
                      }}
                    >Run Knowledge Search</Button> : <Button
                      variant="secondary"
                      size="sm"
                      onClick={async () => {
                        await fetch(`/api/forge/workflows/${wf.id}/schedule`, { method: 'POST' })
                        setNotice(`Scheduled '${wf.name}' in Aevrit Flow.`)
                        await Promise.all([load(), loadForge()])
                      }}
                    >
                      Schedule in Flow
                    </Button>}
                  </div>
                </div>
              ))}
            </div>
          )}
          {forgeResult && <pre aria-label="Knowledge workflow result" className="mt-4 overflow-auto whitespace-pre-wrap text-xs text-[var(--obs-text)]">{forgeResult}</pre>}
        </div>
      </Panel>
    </div>
  )
}
