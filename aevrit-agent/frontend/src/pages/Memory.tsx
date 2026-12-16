import { useCallback, useEffect, useState } from 'react'
import { api, type ProfileFact } from '../lib/api'
import { Upload, Check, Trash2, Plus } from 'lucide-react'

const CATEGORIES = ['basic', 'education', 'skill', 'experience', 'project', 'certification', 'preference', 'objective', 'link'] as const

export default function Memory() {
  const [facts, setFacts] = useState<ProfileFact[]>([])
  const [resumeText, setResumeText] = useState('')
  const [imported, setImported] = useState<Record<string, number> | null>(null)
  const [err, setErr] = useState('')
  const [newFact, setNewFact] = useState({ category: 'skill', key: '', value: '' })

  const load = useCallback(async () => {
    try { setFacts((await api.get<{ facts: ProfileFact[] }>('/profile/facts')).facts) } catch (e) { setErr(String(e)) }
  }, [])

  useEffect(() => { load() }, [load])

  const importResume = async () => {
    setErr(''); setImported(null)
    try {
      const r = await api.post<{ imported: Record<string, number> }>('/profile/import-resume', { text: resumeText })
      setImported(r.imported)
      setResumeText('')
      load()
    } catch (e) { setErr(String(e)) }
  }

  const confirm = async (f: ProfileFact) => {
    try {
      await api.post('/profile/facts', { category: f.category, key: f.key, value: f.value, verified: true })
      load()
    } catch (e) { setErr(String(e)) }
  }

  const remove = async (id: number) => {
    try { await api.del(`/profile/facts/${id}`); load() } catch (e) { setErr(String(e)) }
  }

  const add = async () => {
    if (!newFact.key || !newFact.value) return
    try {
      await api.post('/profile/facts', { ...newFact, verified: true })
      setNewFact({ category: newFact.category, key: '', value: '' })
      load()
    } catch (e) { setErr(String(e)) }
  }

  return (
    <div>
      <h2 className="text-2xl font-semibold mb-1">Memory Explorer</h2>
      <p className="text-sm text-slate-500 mb-6">
        Your verified personal knowledge. Only <strong>verified</strong> facts are used in documents (A14) — imported facts stay unverified until you confirm them.
      </p>
      {err && <div className="mb-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3 flex items-center gap-2"><Upload size={15} className="text-indigo-400" /> Import resume text</h3>
          <p className="text-xs text-slate-500 mb-3">Deterministic heuristics — nothing is invented. All imported facts require your confirmation.</p>
          <textarea value={resumeText} onChange={(e) => setResumeText(e.target.value)} rows={8}
            placeholder="Paste your resume text here…"
            className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400 mb-3" />
          <button onClick={importResume} disabled={!resumeText}
            className="rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-sm px-4 py-2">
            Import
          </button>
          {imported && (
            <p className="mt-3 text-xs text-emerald-300">
              Imported — {Object.entries(imported).map(([k, v]) => `${k}: ${v}`).join(', ')} (all unverified)
            </p>
          )}
        </section>

        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3 flex items-center gap-2"><Plus size={15} className="text-indigo-400" /> Add verified fact</h3>
          <div className="space-y-2">
            <select value={newFact.category} onChange={(e) => setNewFact({ ...newFact, category: e.target.value })}
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none">
              {CATEGORIES.map((c) => <option key={c} value={c} className="bg-slate-900">{c}</option>)}
            </select>
            <input value={newFact.key} onChange={(e) => setNewFact({ ...newFact, key: e.target.value })} placeholder="Key (e.g. python)"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input value={newFact.value} onChange={(e) => setNewFact({ ...newFact, value: e.target.value })} placeholder="Value (e.g. Python — 3 years)"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <button onClick={add} className="rounded-lg bg-white/10 hover:bg-white/20 text-sm px-4 py-2">Add</button>
          </div>
        </section>
      </div>

      <section className="mt-6 rounded-xl border border-white/10 bg-[#111827] p-5">
        <h3 className="font-medium mb-3">All facts ({facts.length})</h3>
        <div className="space-y-2">
          {facts.map((f) => (
            <div key={f.id} className="flex items-center justify-between gap-3 rounded-lg border border-white/5 px-3 py-2">
              <div className="min-w-0">
                <div className="text-sm truncate">
                  <span className="text-xs uppercase tracking-wide text-slate-500 mr-2">{f.category}</span>
                  <span className="text-slate-200">{f.key}</span>
                  <span className="text-slate-500"> = {f.value}</span>
                </div>
                <div className="text-[11px] text-slate-500">
                  {f.provenance} {f.is_verified
                    ? <span className="text-emerald-400">✓ verified</span>
                    : <span className="text-amber-400">unverified</span>}
                </div>
              </div>
              <div className="flex gap-1.5 shrink-0">
                {!f.is_verified && (
                  <button onClick={() => confirm(f)} title="Confirm as verified"
                    className="rounded-md bg-emerald-500/15 text-emerald-300 p-1.5 hover:bg-emerald-500/25">
                    <Check size={13} />
                  </button>
                )}
                <button onClick={() => remove(f.id)} title="Delete"
                  className="rounded-md bg-red-500/10 text-red-300 p-1.5 hover:bg-red-500/20">
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))}
          {facts.length === 0 && <p className="text-sm text-slate-500">No facts yet — import your resume or add facts manually.</p>}
        </div>
      </section>
    </div>
  )
}
