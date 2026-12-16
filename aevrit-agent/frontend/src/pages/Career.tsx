import { useCallback, useEffect, useState } from 'react'
import { api, type ScoredOpportunity } from '../lib/api'
import { Search, FileText, Sparkles } from 'lucide-react'

export default function Career() {
  const [opps, setOpps] = useState<ScoredOpportunity[]>([])
  const [jd, setJd] = useState('')
  const [selected, setSelected] = useState<ScoredOpportunity | null>(null)
  const [doc, setDoc] = useState<{ content: string; provenance: Record<string, unknown>; file_path?: string } | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')

  const load = useCallback(async () => {
    try {
      setOpps((await api.get<{ opportunities: ScoredOpportunity[] }>('/career/opportunities?limit=50')).opportunities)
    } catch (e) { setErr(String(e)) }
  }, [])

  useEffect(() => { load() }, [load])

  const discover = async () => {
    setBusy('discover'); setErr('')
    try {
      const r = await api.post<{ discovered: number; stored: number; duplicates_skipped: number }>('/career/discover')
      console.log(`discovered ${r.discovered}, stored ${r.stored}`)
      setBusy('')
      load()
    } catch (e) { setErr(String(e)); setBusy('') }
  }

  const generateResume = async () => {
    if (!selected) return
    setBusy('resume'); setErr(''); setDoc(null)
    try {
      const r = await api.post<{ content: string; provenance: Record<string, unknown>; file_path: string }>(
        '/documents/resume',
        { opportunity_id: selected.id, job_description: jd || selected.description || '' },
      )
      setDoc(r); setBusy('')
    } catch (e) { setErr(String(e)); setBusy('') }
  }

  const generateCover = async () => {
    if (!selected) return
    setBusy('cover'); setErr(''); setDoc(null)
    try {
      const r = await api.post<{ content: string; provenance: Record<string, unknown> }>(
        '/documents/cover-letter',
        { opportunity_id: selected.id, job_description: jd || selected.description || '' },
      )
      setDoc(r); setBusy('')
    } catch (e) { setErr(String(e)); setBusy('') }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <h2 className="text-2xl font-semibold">Aevrit Career</h2>
        <button onClick={discover} disabled={busy === 'discover'}
          className="rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-sm px-4 py-2 flex items-center gap-2">
          <Search size={14} /> {busy === 'discover' ? 'Scanning Gmail…' : 'Discover from Gmail'}
        </button>
      </div>
      <p className="text-sm text-slate-500 mb-6">
        Opportunities discovered from your Gmail (permitted source) with deterministic dedup and explainable ranking.
      </p>
      {err && <div className="mb-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        <section>
          {opps.length === 0 ? (
            <div className="rounded-xl border border-white/10 bg-[#111827] p-6 text-sm text-slate-500">
              No opportunities yet. Click <strong>Discover from Gmail</strong> to scan the last 30 days, or add one manually via the API.
            </div>
          ) : (
            <ul className="space-y-3">
              {opps.map((o) => (
                <li key={o.id}
                  onClick={() => { setSelected(o); setDoc(null); setJd(o.description || '') }}
                  className={`rounded-xl border p-4 cursor-pointer transition-colors ${
                    selected?.id === o.id
                      ? 'border-indigo-400/60 bg-indigo-500/10'
                      : 'border-white/10 bg-[#111827] hover:border-white/20'
                  }`}>
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="font-medium text-sm">{o.title}</div>
                      <div className="text-xs text-slate-500">{o.company || 'Unknown company'} · source: {o.source}</div>
                    </div>
                    <span className="shrink-0 rounded-md bg-indigo-500/15 text-indigo-300 text-xs px-2 py-1">
                      {o.score.total.toFixed(2)}
                    </span>
                  </div>
                  {selected?.id === o.id && (
                    <div className="mt-3 text-xs space-y-1.5 border-t border-white/10 pt-3">
                      {o.score.reasons.map((r, i) => (
                        <div key={i} className="text-emerald-300/80">+ {r}</div>
                      ))}
                      {o.score.concerns.map((c, i) => (
                        <div key={i} className="text-amber-300/80">! {c}</div>
                      ))}
                      <div className="text-slate-400 pt-1">Suggested: {o.score.suggested_action}</div>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="space-y-4">
          <div className="rounded-xl border border-white/10 bg-[#111827] p-5">
            <h3 className="font-medium mb-3 flex items-center gap-2"><Sparkles size={15} className="text-indigo-400" /> Tailor documents</h3>
            {!selected ? (
              <p className="text-sm text-slate-500">Select an opportunity to tailor your resume and cover letter.</p>
            ) : (
              <>
                <textarea value={jd} onChange={(e) => setJd(e.target.value)} rows={5} placeholder="Paste the job description (optional — falls back to the discovered snippet)"
                  className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400 mb-3" />
                <div className="flex gap-2">
                  <button onClick={generateResume} disabled={busy !== ''}
                    className="rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-sm px-4 py-2 flex items-center gap-2">
                    <FileText size={14} /> {busy === 'resume' ? 'Generating…' : 'Generate resume (.docx)'}
                  </button>
                  <button onClick={generateCover} disabled={busy !== ''}
                    className="rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40 text-sm px-4 py-2">
                    {busy === 'cover' ? 'Generating…' : 'Generate cover letter'}
                  </button>
                </div>
              </>
            )}
          </div>

          {doc && (
            <div className="rounded-xl border border-white/10 bg-[#111827] p-5">
              <h3 className="font-medium mb-2">Generated document</h3>
              {doc.file_path && <p className="text-xs text-slate-500 mb-2">Saved: {doc.file_path}</p>}
              <pre className="text-xs whitespace-pre-wrap text-slate-300 max-h-72 overflow-y-auto rounded-lg bg-black/30 p-3">{doc.content}</pre>
              <details className="mt-2">
                <summary className="text-xs text-slate-500 cursor-pointer">Provenance (A14 — verified facts only)</summary>
                <pre className="text-[10px] text-slate-500 mt-1 overflow-x-auto">{JSON.stringify(doc.provenance, null, 1)}</pre>
              </details>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
