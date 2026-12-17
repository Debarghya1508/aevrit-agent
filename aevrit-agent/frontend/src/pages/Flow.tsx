/** Aevrit Flow — Automation Centre (durable schedules, recovery, non-overlapping runs & history). */
import { useCallback, useEffect, useState } from 'react'
import { api, type FlowJob } from '../lib/api'
import { Play, Power, Plus, Info, Ban } from 'lucide-react'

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

  const load = useCallback(async () => {
    try {
      const [jRes, rRes] = await Promise.all([
        api.get<{ jobs: FlowJob[]; workflows?: string[] }>('/flow/jobs'),
        api.get<{ runs: FlowRun[] }>('/flow/runs?limit=25'),
      ])
      setJobs(jRes.jobs || [])
      if (jRes.workflows) setWorkflows(jRes.workflows)
      setRuns(rRes.runs || [])
    } catch (e) { setErr(String(e)) }
  }, [])

  useEffect(() => { load() }, [load])

  const toggle = async (name: string, enabled: boolean) => {
    setErr(''); setNotice('')
    try {
      await api.post(`/flow/jobs/${name}/toggle`, { enabled })
      setNotice(`Job '${name}' ${enabled ? 'resumed' : 'paused'}.`)
      load()
    } catch (e) { setErr(String(e)) }
  }

  const cancelJob = async (name: string) => {
    setErr(''); setNotice('')
    try {
      await api.post(`/flow/jobs/${name}/cancel`)
      setNotice(`Cancelled job '${name}'.`)
      load()
    } catch (e) { setErr(String(e)) }
  }

  const runNow = async (name: string) => {
    setErr(''); setNotice('')
    try {
      const out = await api.post<{ ok?: boolean; skipped?: boolean; reason?: string; error?: string }>(`/flow/run/${name}`)
      if (out.skipped) {
        setNotice(`Job '${name}' skipped (${out.reason || 'overlap prevented'}).`)
      } else if (out.ok === false) {
        setErr(`Job '${name}' failed: ${out.error || 'unknown error'}`)
      } else {
        setNotice(`Job '${name}' completed cleanly.`)
      }
      load()
    } catch (e) { setErr(String(e)) }
  }

  const createJob = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!jobName.trim()) return
    setErr(''); setNotice('')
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
      setJobName(''); setShowCreate(false)
      load()
    } catch (e) { setErr(String(e)) }
  }

  const statusBadge = (status: string | null, enabled: boolean) => {
    if (!enabled) return 'bg-white/5 text-slate-400'
    if (status === 'success') return 'bg-emerald-500/15 text-emerald-300'
    if (status === 'failed' || status === 'interrupted') return 'bg-red-500/15 text-red-300'
    return 'bg-indigo-500/15 text-indigo-300'
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">Aevrit Flow (Automation Centre)</h2>
          <p className="text-sm text-slate-400">
            Durable APScheduler workflows with restart recovery, overlap prevention, bounded retries & missed-job policies.
          </p>
        </div>
        <button onClick={() => setShowCreate(v => !v)}
          className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2 flex items-center gap-1.5 shrink-0">
          <Plus size={14} /> Schedule Job
        </button>
      </div>

      <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-xs text-sky-200 flex items-start gap-2">
        <Info size={15} className="shrink-0 mt-0.5 text-sky-300" />
        <span>
          <strong>Scheduling Authority:</strong> APScheduler (single authority; no duplicate Hermes cron jobs).
          Local background jobs do <strong>not</strong> run while your laptop is powered off, asleep, or stopped; missed jobs follow each job&apos;s missed-job policy on restart.
        </span>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{notice}</div>}

      {showCreate && (
        <form onSubmit={createJob} className="rounded-xl border border-indigo-500/30 bg-[#111827] p-4 space-y-3">
          <h3 className="text-sm font-semibold">Create Custom / One-Time Job</h3>
          <div className="grid sm:grid-cols-3 gap-2">
            <input required value={jobName} onChange={e => setJobName(e.target.value)} placeholder="Job name (e.g. evening_check)"
              className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-xs" />
            <select value={workflow} onChange={e => setWorkflow(e.target.value)}
              className="rounded-lg bg-slate-900 border border-white/10 px-2.5 py-1.5 text-xs">
              {(workflows.length ? workflows : ['daily_productivity_summary', 'morning_briefing', 'check_deadlines', 'check_important_emails', 'discover_opportunities', 'prepare_follow_up_drafts', 'weekly_career_report']).map(w => (
                <option key={w} value={w}>{w}</option>
              ))}
            </select>
            <select value={schedType} onChange={e => setSchedType(e.target.value as typeof schedType)}
              className="rounded-lg bg-slate-900 border border-white/10 px-2.5 py-1.5 text-xs">
              <option value="interval">Recurring Interval</option>
              <option value="cron">Daily Cron Time</option>
              <option value="once">One-Time Run</option>
            </select>
          </div>
          <div className="grid sm:grid-cols-4 gap-2 text-xs">
            {schedType === 'interval' && (
              <input value={minutes} onChange={e => setMinutes(e.target.value)} placeholder="Every N minutes"
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5" />
            )}
            {schedType === 'cron' && (
              <>
                <input value={hour} onChange={e => setHour(e.target.value)} placeholder="Hour (0-23)"
                  className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5" />
                <input value={minute} onChange={e => setMinute(e.target.value)} placeholder="Minute (0-59)"
                  className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5" />
              </>
            )}
            {schedType === 'once' && (
              <input required type="datetime-local" value={runAt} onChange={e => setRunAt(e.target.value)}
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5" />
            )}
            <select value={timezone} onChange={e => setTimezone(e.target.value)}
              className="rounded-lg bg-slate-900 border border-white/10 px-2.5 py-1.5">
              <option value="Asia/Kolkata">Asia/Kolkata</option>
              <option value="UTC">UTC</option>
              <option value="America/New_York">America/New_York</option>
            </select>
            <select value={missedPolicy} onChange={e => setMissedPolicy(e.target.value)}
              className="rounded-lg bg-slate-900 border border-white/10 px-2.5 py-1.5">
              <option value="run_once">Missed: run_once</option>
              <option value="skip">Missed: skip</option>
              <option value="catch_up">Missed: catch_up</option>
            </select>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setShowCreate(false)} className="text-xs text-slate-400">Cancel</button>
            <button type="submit" className="rounded-lg bg-indigo-500 text-white text-xs px-3 py-1.5">Save Job</button>
          </div>
        </form>
      )}

      {/* Jobs Table */}
      <div className="rounded-xl border border-white/10 bg-[#111827] p-5 overflow-x-auto">
        <h3 className="font-medium mb-3 text-sm">Scheduled Jobs ({jobs.length})</h3>
        <table className="w-full text-sm min-w-[720px]">
          <thead>
            <tr className="text-left text-xs text-slate-500 border-b border-white/10">
              <th className="pb-2">Job</th>
              <th className="pb-2">Schedule & TZ</th>
              <th className="pb-2">Missed Policy</th>
              <th className="pb-2">Next Run</th>
              <th className="pb-2">Last Run</th>
              <th className="pb-2">Status</th>
              <th className="pb-2 text-right">Controls</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((j) => (
              <tr key={j.id} className="border-b border-white/5 align-top">
                <td className="py-2.5">
                  <div className="font-medium text-slate-100">{j.name}</div>
                  {j.last_error && <div className="text-[11px] text-red-300 mt-0.5 max-w-xs truncate" title={j.last_error}>{j.last_error}</div>}
                </td>
                <td className="py-2.5 text-slate-300 text-xs">
                  <div>{j.schedule}</div>
                  <div className="text-slate-500">{j.timezone || 'Asia/Kolkata'}</div>
                </td>
                <td className="py-2.5 text-xs text-slate-400">{j.missed_policy || 'run_once'}</td>
                <td className="py-2.5 text-xs text-slate-400">
                  {j.next_run_at ? new Date(j.next_run_at).toLocaleString() : '—'}
                </td>
                <td className="py-2.5 text-xs text-slate-400">
                  {j.last_run_at ? new Date(j.last_run_at).toLocaleString() : 'never'}
                </td>
                <td className="py-2.5">
                  <span className={`text-xs rounded-full px-2 py-0.5 ${statusBadge(j.last_status, j.enabled)}`}>
                    {j.enabled ? (j.last_status || 'pending') : 'paused'}
                  </span>
                </td>
                <td className="py-2.5 text-right space-x-1.5 whitespace-nowrap">
                  <button onClick={() => runNow(j.name)} disabled={!j.enabled} title="Run now"
                    className="rounded-md bg-indigo-500/20 hover:bg-indigo-500/30 disabled:opacity-40 p-1.5 text-indigo-200 inline-block">
                    <Play size={13} />
                  </button>
                  <button onClick={() => toggle(j.name, !j.enabled)} title={j.enabled ? 'Pause' : 'Resume'}
                    className={`rounded-md p-1.5 inline-block ${j.enabled ? 'bg-emerald-500/15 text-emerald-300' : 'bg-white/5 text-slate-400'}`}>
                    <Power size={13} />
                  </button>
                  <button onClick={() => cancelJob(j.name)} title="Cancel job"
                    className="rounded-md bg-red-500/10 hover:bg-red-500/20 p-1.5 text-red-300 inline-block">
                    <Ban size={13} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Recent Runs */}
      <div className="rounded-xl border border-white/10 bg-[#111827] p-5">
        <h3 className="font-medium mb-3 text-sm">Recent Executions ({runs.length})</h3>
        {runs.length === 0 && <p className="text-sm text-slate-500">No runs recorded yet.</p>}
        <ul className="space-y-2">
          {runs.map((r) => (
            <li key={r.id} className="text-xs border-b border-white/5 pb-2 space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <span className={`rounded-full px-2 py-0.5 ${statusBadge(r.status, true)}`}>{r.status}</span>
                <span className="font-medium text-slate-200">{r.job_name || `job#${r.job_id}`}</span>
                <span className="text-slate-500">({r.trigger_type || 'manual'} · attempt {r.attempt ?? 1})</span>
                <span className="text-slate-500">{r.started_at ? new Date(r.started_at).toLocaleString() : ''}</span>
                {r.error && <span className="text-red-300">{r.error}</span>}
              </div>
              {r.output && (
                <details>
                  <summary className="text-[11px] text-slate-400 cursor-pointer">Output</summary>
                  <pre className="text-[11px] text-slate-300 bg-black/30 rounded p-2 mt-1 overflow-x-auto">{JSON.stringify(r.output, null, 2)}</pre>
                </details>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
