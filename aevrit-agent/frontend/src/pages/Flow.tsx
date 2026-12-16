import { useCallback, useEffect, useState } from 'react'
import { api, type FlowJob } from '../lib/api'
import { Play, Power } from 'lucide-react'

export default function Flow() {
  const [jobs, setJobs] = useState<FlowJob[]>([])
  const [runs, setRuns] = useState<{ id: number; job_id: number; status: string; started_at: string | null; error: string | null; output: Record<string, unknown> | null }[]>([])
  const [err, setErr] = useState('')

  const load = useCallback(async () => {
    try {
      setJobs((await api.get<{ jobs: FlowJob[] }>('/flow/jobs')).jobs)
      setRuns((await api.get<{ runs: typeof runs }>('/flow/runs?limit=15')).runs)
    } catch (e) { setErr(String(e)) }
  }, [])

  useEffect(() => { load() }, [load])

  const toggle = async (name: string, enabled: boolean) => {
    try { await api.post(`/flow/jobs/${name}/toggle`, { enabled }); load() } catch (e) { setErr(String(e)) }
  }

  const runNow = async (name: string) => {
    setErr('')
    try { await api.post(`/flow/run/${name}`); load() } catch (e) { setErr(String(e)) }
  }

  return (
    <div>
      <h2 className="text-2xl font-semibold mb-1">Aevrit Flow</h2>
      <p className="text-sm text-slate-500 mb-6">Scheduled automations with durable run history, restart recovery, and deterministic pre-checks.</p>
      {err && <div className="mb-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      <div className="rounded-xl border border-white/10 bg-[#111827] p-5 mb-6">
        <h3 className="font-medium mb-3">Jobs</h3>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-slate-500 border-b border-white/10">
              <th className="pb-2">Name</th>
              <th className="pb-2">Schedule</th>
              <th className="pb-2">Last run</th>
              <th className="pb-2">Status</th>
              <th className="pb-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((j) => (
              <tr key={j.id} className="border-b border-white/5">
                <td className="py-2.5 font-medium">{j.name}</td>
                <td className="py-2.5 text-slate-400 text-xs">{j.schedule}</td>
                <td className="py-2.5 text-xs text-slate-500">
                  {j.last_run_at ? new Date(j.last_run_at).toLocaleString() : 'never'}
                </td>
                <td className="py-2.5">
                  <span className={`text-xs rounded-full px-2 py-0.5 ${
                    j.last_status === 'success' ? 'bg-emerald-500/15 text-emerald-300'
                    : j.last_status === 'failed' ? 'bg-red-500/15 text-red-300'
                    : 'bg-white/5 text-slate-400'
                  }`}>
                    {j.enabled ? (j.last_status || 'pending') : 'disabled'}
                  </span>
                </td>
                <td className="py-2.5 text-right space-x-2">
                  <button onClick={() => runNow(j.name)} title="Run now"
                    className="rounded-md bg-white/5 hover:bg-white/10 p-1.5 text-slate-300 inline-block">
                    <Play size={13} />
                  </button>
                  <button onClick={() => toggle(j.name, !j.enabled)} title={j.enabled ? 'Disable' : 'Enable'}
                    className={`rounded-md p-1.5 inline-block ${j.enabled ? 'bg-emerald-500/15 text-emerald-300' : 'bg-white/5 text-slate-500'}`}>
                    <Power size={13} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rounded-xl border border-white/10 bg-[#111827] p-5">
        <h3 className="font-medium mb-3">Recent runs</h3>
        {runs.length === 0 && <p className="text-sm text-slate-500">No runs recorded yet.</p>}
        <ul className="space-y-2">
          {runs.map((r) => (
            <li key={r.id} className="text-sm flex items-center gap-3 border-b border-white/5 pb-2">
              <span className={`text-xs rounded-full px-2 py-0.5 ${
                r.status === 'success' ? 'bg-emerald-500/15 text-emerald-300'
                : r.status === 'failed' ? 'bg-red-500/15 text-red-300' : 'bg-white/5 text-slate-400'
              }`}>{r.status}</span>
              <span className="text-xs text-slate-500">{r.started_at ? new Date(r.started_at).toLocaleString() : ''}</span>
              {r.error && <span className="text-xs text-red-300 truncate">{r.error}</span>}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
