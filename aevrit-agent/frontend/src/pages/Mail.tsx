import { useCallback, useEffect, useState } from 'react'
import { api, type GmailStatus, type InboxSummary, type Approval } from '../lib/api'
import { Send, ShieldAlert, Check, X, UserCheck, Loader2, AlertCircle } from 'lucide-react'

export default function Mail() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [summary, setSummary] = useState<InboxSummary | null>(null)
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [to, setTo] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [humanSession, setHumanSession] = useState<{ valid: boolean; account_email?: string } | null>(null)
  const [checkingSession, setCheckingSession] = useState(false)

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
      await api.post<{ expires_in: number }>('/human/session/init', { 
        gmail_status: gmail_status 
      })
      // Cookie is set by server, now check status
      await checkHumanSession()
    } catch (e) { 
      setErr('Authentication requires browser interaction. Please refresh the page and click "Authenticate" in the Approval Centre.')
    } finally {
      setCheckingSession(false)
    }
  }, [checkHumanSession])

  const load = useCallback(async () => {
    try {
      const status = await api.get<GmailStatus>('/gmail/auth/status')
      setGmail(status)
      if (status.connected) {
        setSummary(await api.get<InboxSummary>('/gmail/summary?max_results=20'))
      }
    } catch (e) { setErr(String(e)) }
    try { 
      const ap_res = await api.get<{ approvals: Approval[] }>('/approvals')
      setApprovals(ap_res.approvals || [])
    } catch { /* */ }
  }, [])

  useEffect(() => { 
    load()
    checkHumanSession()
  }, [load, checkHumanSession])

  const requestApproval = async () => {
    setMsg(''); setErr('')
    try {
      await api.post<Approval>('/approvals', { to, subject, body })
      setMsg('Approval requested. Open Approval Centre to review and execute.')
      setTo(''); setSubject(''); setBody('')
      load()
    } catch (e) { setErr(String(e)) }
  }

  const approveAndSend = async (id: string) => {
    try {
      await api.post(`/approvals/${id}/decision`, { decision: 'approve' })
      await api.post(`/approvals/${id}/execute`)
      setMsg('Email approved and sent successfully.')
      load()
    } catch (e) { 
      setErr(String(e))
      // If it's an auth error, refresh session
      if (String(e).includes('401') || String(e).includes('Human authorization')) {
        await checkHumanSession()
      }
    }
  }

  const reject = async (id: string) => {
    try {
      await api.post(`/approvals/${id}/decision`, { decision: 'reject' })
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
          <h3 className="font-medium">Pending Approvals</h3>
          {checkingSession && <Loader2 size={16} className="animate-spin text-slate-400" />}
        </div>
        
        {/* Human Authentication Status */}
        {!humanSession?.valid && (
          <div className="mb-4 p-4 rounded-lg border border-amber-500/30 bg-amber-500/5">
            <div className="flex items-start gap-3">
              <AlertCircle size={16} className="text-amber-400 mt-0.5" />
              <div className="text-sm text-amber-300">
                <strong>Authentication Required</strong>
                <p className="mt-1">
                  Before you can approve or execute email actions, you must authenticate in your browser.
                  This proves a human is present at the computer.
                </p>
              </div>
            </div>
            <button 
              onClick={initHumanSession}
              disabled={checkingSession}
              className="mt-3 px-4 py-2 rounded-lg bg-amber-500/20 text-amber-300 hover:bg-amber-500/30 flex items-center gap-2"
            >
              <UserCheck size={14} /> Authenticate in Browser
            </button>
            <p className="text-xs text-slate-500 mt-2">
              This will open the Approval Centre in your browser. Click "Authenticate" when there to bind your session.
            </p>
          </div>
        )}
        
        {humanSession?.valid && (
          <div className="mb-4 p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm flex items-center gap-2">
            <UserCheck size={14} />
            Authenticated as: <span className="font-medium">{humanSession.account_email || 'verified human'}</span>
          </div>
        )}
        
        {approvals.filter((a) => a.status === 'pending').length === 0 && humanSession?.valid && (
          <p className="text-sm text-slate-500">No pending approvals.</p>
        )}
        
        <ul className="space-y-3">
          {approvals.filter((a) => a.status === 'pending').map((a) => (
            <li key={a.id} className="rounded-lg border border-white/10 p-3">
              <div className="flex items-center justify-between gap-3 mb-2">
                <div>
                  <div className="text-sm font-medium">{a.payload.subject}</div>
                  <div className="text-xs text-slate-500">to {a.payload.to}</div>
                </div>
                <span className="text-xs text-slate-400">{new Date(a.created_at).toLocaleString()}</span>
              </div>
              <p className="text-xs text-slate-400 line-clamp-2 mb-3 break-all">{a.payload.body}</p>
              <div className="flex gap-2">
                {humanSession?.valid ? (
                  <>
                    <button onClick={() => approveAndSend(a.id)}
                      className="rounded-md bg-emerald-500/20 text-emerald-300 text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-emerald-500/30">
                      <Check size={12} /> Approve &amp; Send
                    </button>
                    <button onClick={() => reject(a.id)}
                      className="rounded-md bg-red-500/20 text-red-300 text-xs px-3 py-1.5 flex items-center gap-1.5 hover:bg-red-500/30">
                      <X size={12} /> Reject
                    </button>
                  </>
                ) : (
                  <button 
                    disabled
                    className="rounded-md bg-slate-500/20 text-slate-500 text-xs px-3 py-1.5"
                  >
                    <Check size={12} /> Approve &amp; Send (auth required)
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
