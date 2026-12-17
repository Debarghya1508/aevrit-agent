import { useCallback, useEffect, useState } from 'react'
import { api, type GmailStatus, type InboxSummary, type Approval } from '../lib/api'
import { Send, ShieldAlert, Check, X, UserCheck, Loader2 } from 'lucide-react'

export default function Mail() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [summary, setSummary] = useState<InboxSummary | null>(null)
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [to, setTo] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [humanSessionValid, setHumanSessionValid] = useState<boolean | null>(null)
  const [checkingSession, setCheckingSession] = useState(false)

  const checkHumanSession = useCallback(async () => {
    setCheckingSession(true)
    try {
      const res = await api.get<{ valid: boolean }>('/human/session/status')
      setHumanSessionValid(res.valid)
    } catch {
      setHumanSessionValid(false)
    } finally {
      setCheckingSession(false)
    }
  }, [])

  const createHumanSession = useCallback(async () => {
    try {
      await api.post('/human/session')
      setHumanSessionValid(true)
    } catch (e) {
      setErr('Failed to create human session: ' + String(e))
    }
  }, [])

  const load = useCallback(async () => {
    try {
      const status = await api.get<GmailStatus>('/gmail/auth/status')
      setGmail(status)
      if (status.connected) {
        setSummary(await api.get<InboxSummary>('/gmail/summary?max_results=20'))
      }
    } catch (e) { setErr(String(e)) }
    try { setApprovals((await api.get<{ approvals: Approval[] }>('/approvals')).approvals) } catch { /* */ }
  }, [])

  useEffect(() => { 
    load()
    checkHumanSession()
  }, [load, checkHumanSession])

  const requestApproval = async () => {
    setMsg(''); setErr('')
    try {
      await api.post<Approval>('/approvals', { to, subject, body })
      setMsg('Approval requested. Authenticate below to review and execute.')
      setTo(''); setSubject(''); setBody('')
      load()
    } catch (e) { setErr(String(e)) }
  }

  const decide = async (id: string, decision: 'approve' | 'reject') => {
    try {
      await api.post(`/approvals/${id}/decision`, { decision })
      if (decision === 'approve') {
        await api.post(`/approvals/${id}/execute`)
      }
      load()
    } catch (e) { setErr(String(e)) }
  }

  if (!gmail?.connected) {
    return (
      <div>
        <h2 className="text-2xl font-semibold mb-1">Aevrit Mail</h2>
        <p className="text-sm text-slate-500 mb-6">Gmail is not connected yet.</p>
        <button
          onClick={async () => {
            try {
              const r = await api.post<{ authorization_url: string }>('/gmail/auth/start')
              window.open(r.authorization_url, '_blank')
            } catch (e) { setErr(String(e)) }
          }}
          className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-sm px-4 py-2"
        >
          Connect Gmail (Google OAuth)
        </button>
        {err && <div className="mt-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      </div>
    )
  }

  return (
    <div>
      <h2 className="text-2xl font-semibold mb-1">Aevrit Mail</h2>
      <p className="text-sm text-slate-500 mb-6">
        Connected as {gmail.email} — {gmail.messages_total?.toLocaleString()} messages indexed
      </p>
      {err && <div className="mb-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {msg && <div className="mb-4 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{msg}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3">Inbox snapshot</h3>
          {summary && (
            <>
              <div className="flex gap-2 mb-3 flex-wrap">
                {Object.entries(summary.categories).map(([cat, n]) => (
                  <span key={cat} className="text-xs rounded-full bg-white/5 border border-white/10 px-2.5 py-1">{cat}: {n}</span>
                ))}
              </div>
              <ul className="space-y-2.5 max-h-80 overflow-y-auto">
                {summary.top.map((m, i) => (
                  <li key={i} className="text-sm border-b border-white/5 pb-2">
                    <div className="text-slate-200">{m.subject}</div>
                    <div className="text-xs text-slate-500">{m.from} · {new Date(m.date).toLocaleString()}</div>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>

        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3 flex items-center gap-2">
            <ShieldAlert size={15} className="text-amber-400" /> Compose (approval-gated)
          </h3>
          <p className="text-xs text-slate-500 mb-3">
            Nothing is sent directly. Every send requires your explicit approval — AEVRIT can only request it.
          </p>
          <div className="space-y-3">
            <input value={to} onChange={(e) => setTo(e.target.value)} placeholder="To"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Subject"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <textarea value={body} onChange={(e) => setBody(e.target.value)} placeholder="Body" rows={6}
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <button onClick={requestApproval} disabled={!to || !subject || !body}
              className="rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-sm px-4 py-2 flex items-center gap-2">
              <Send size={14} /> Request send approval
            </button>
          </div>
        </section>
      </div>

      <section className="mt-6 rounded-xl border border-white/10 bg-[#111827] p-5">
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-medium">Pending approvals ({approvals.filter((a) => a.status === 'pending').length})</h3>
          {checkingSession && <Loader2 size={16} className="animate-spin text-slate-400" />}
        </div>
        
        {humanSessionValid === null ? (
          <p className="text-sm text-slate-500">Checking human session...</p>
        ) : humanSessionValid === false ? (
          <div className="space-y-3 p-4 rounded-lg border border-amber-500/30 bg-amber-500/5">
            <p className="text-sm text-amber-300 flex items-center gap-2">
              <UserCheck size={14} /> Human authentication required to approve or execute actions.
            </p>
            <button onClick={createHumanSession} className="px-4 py-2 rounded-lg bg-amber-500/20 text-amber-300 hover:bg-amber-500/30 flex items-center gap-2">
              <UserCheck size={14} /> Authenticate (Human Session)
            </button>
          </div>
        ) : (
          <>
            {approvals.length === 0 && <p className="text-sm text-slate-500">No approvals yet.</p>}
            <ul className="space-y-3">
              {approvals.filter((a) => a.status === 'pending').map((a) => (
                <li key={a.id} className="rounded-lg border border-white/10 p-3">
                  <div className="flex items-center justify-between gap-3 mb-1">
                    <span className="text-sm font-medium">{a.payload.subject}</span>
                    <span className="text-xs text-slate-500">to {a.payload.to}</span>
                  </div>
                  <p className="text-xs text-slate-400 line-clamp-2 mb-2">{a.payload.body}</p>
                  <div className="flex gap-2">
                    <button onClick={() => decide(a.id, 'approve')}
                      className="rounded-md bg-emerald-500/20 text-emerald-300 text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-emerald-500/30">
                      <Check size={12} /> Approve &amp; send
                    </button>
                    <button onClick={() => decide(a.id, 'reject')}
                      className="rounded-md bg-red-500/20 text-red-300 text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-red-500/30">
                      <X size={12} /> Reject
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  )
}
