import { useEffect, useState } from 'react'
import { api, type GmailStatus, type InboxSummary, type Deadline, type FlowJob, type ScoredOpportunity } from '../lib/api'
import { Mail, Briefcase, CalendarClock, Activity } from 'lucide-react'

interface Health { ok: boolean; app: string; version: string }

export default function Overview() {
  const [health, setHealth] = useState<Health | null>(null)
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [summary, setSummary] = useState<InboxSummary | null>(null)
  const [deadlines, setDeadlines] = useState<Deadline[]>([])
  const [jobs, setJobs] = useState<FlowJob[]>([])
  const [opps, setOpps] = useState<ScoredOpportunity[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    const load = async () => {
      try {
        setHealth(await api.get<Health>('/health'))
        setGmail(await api.get<GmailStatus>('/gmail/auth/status'))
        try { setSummary(await api.get<InboxSummary>('/gmail/summary?max_results=10')) } catch { /* not connected */ }
        try { setDeadlines((await api.get<{ deadlines: Deadline[] }>('/gmail/deadlines')).deadlines) } catch { /* none */ }
        try { setJobs((await api.get<{ jobs: FlowJob[] }>('/flow/jobs')).jobs) } catch { /* */ }
        try { setOpps((await api.get<{ opportunities: ScoredOpportunity[] }>('/career/opportunities?limit=5')).opportunities) } catch { /* */ }
      } catch (e) {
        setError(String(e))
      }
    }
    load()
  }, [])

  const cards = [
    { label: 'Gmail', value: gmail?.connected ? gmail.email ?? 'Connected' : 'Not connected', icon: Mail, ok: gmail?.connected },
    { label: 'Opportunities', value: opps.length ? `${opps.length} ranked` : 'None yet', icon: Briefcase, ok: opps.length > 0 },
    { label: 'Deadlines (30d)', value: deadlines.length ? String(deadlines.length) : 'None', icon: CalendarClock, ok: true },
    { label: 'Flow jobs', value: `${jobs.filter((j) => j.enabled).length}/${jobs.length} enabled`, icon: Activity, ok: true },
  ]

  return (
    <div>
      <h2 className="text-2xl font-semibold mb-1">Overview</h2>
      <p className="text-sm text-slate-500 mb-6">
        {health ? `${health.app} v${health.version} — local runtime healthy` : 'Connecting to backend…'}
      </p>
      {error && <div className="mb-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{error}</div>}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        {cards.map(({ label, value, icon: Icon, ok }) => (
          <div key={label} className="rounded-xl border border-white/10 bg-[#111827] p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs text-slate-500 uppercase tracking-wide">{label}</span>
              <Icon size={16} className={ok ? 'text-indigo-400' : 'text-slate-600'} />
            </div>
            <div className="text-sm font-medium truncate">{value}</div>
          </div>
        ))}
      </div>

      <div className="grid lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3 flex items-center gap-2"><Mail size={15} className="text-indigo-400" /> Inbox snapshot</h3>
          {summary ? (
            <>
              <div className="flex gap-2 mb-3 flex-wrap">
                {Object.entries(summary.categories).map(([cat, n]) => (
                  <span key={cat} className="text-xs rounded-full bg-white/5 border border-white/10 px-2.5 py-1">
                    {cat}: {n}
                  </span>
                ))}
              </div>
              <ul className="space-y-2">
                {summary.top.slice(0, 5).map((m, i) => (
                  <li key={i} className="text-sm">
                    <div className="text-slate-300 truncate">{m.subject}</div>
                    <div className="text-xs text-slate-500 truncate">{m.from}</div>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-sm text-slate-500">Connect Gmail to see your inbox snapshot.</p>
          )}
        </section>

        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3 flex items-center gap-2"><Briefcase size={15} className="text-indigo-400" /> Top ranked opportunities</h3>
          {opps.length ? (
            <ul className="space-y-2">
              {opps.slice(0, 5).map((o) => (
                <li key={o.id} className="text-sm flex items-center justify-between gap-3">
                  <span className="truncate text-slate-300">{o.title}{o.company ? ` — ${o.company}` : ''}</span>
                  <span className="shrink-0 rounded-md bg-indigo-500/15 text-indigo-300 text-xs px-2 py-0.5">
                    {o.score.total.toFixed(2)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-500">
              No opportunities yet. Run discovery from the Career page.
            </p>
          )}
        </section>
      </div>
    </div>
  )
}
