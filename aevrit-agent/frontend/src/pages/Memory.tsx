/** Memory Explorer — verified profile facts (A14) + user-controlled persistent memory. */
import { useCallback, useEffect, useState } from 'react'
import { api, type ProfileFact } from '../lib/api'
import { Upload, Check, Trash2, Plus, Search, Download, Edit3, Save, ShieldCheck, Clock } from 'lucide-react'

const FACT_CATEGORIES = ['basic', 'education', 'skill', 'experience', 'project', 'certification', 'preference', 'objective', 'link'] as const
const MEMORY_CATEGORIES = [
  { id: 'all', label: 'All Memory' },
  { id: 'approved_preference', label: 'Approved Preferences' },
  { id: 'inferred_preference', label: 'Inferred (Unapproved)' },
  { id: 'task_outcome', label: 'Task Outcomes' },
  { id: 'reusable_procedure', label: 'Reusable Procedures' },
] as const

interface MemoryEntry {
  id: number
  category: 'approved_preference' | 'inferred_preference' | 'task_outcome' | 'reusable_procedure'
  key: string
  value: string
  provenance: string
  approved: boolean
  tags: string[]
  created_at: string | null
  updated_at: string | null
}

export default function Memory() {
  const [facts, setFacts] = useState<ProfileFact[]>([])
  const [resumeText, setResumeText] = useState('')
  const [imported, setImported] = useState<Record<string, number> | null>(null)
  const [newFact, setNewFact] = useState({ category: 'skill', key: '', value: '' })

  // User-controlled memory entries
  const [entries, setEntries] = useState<MemoryEntry[]>([])
  const [memCategory, setMemCategory] = useState<string>('all')
  const [memSearch, setMemSearch] = useState('')
  const [newMem, setNewMem] = useState({ category: 'approved_preference', key: '', value: '' })
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editValue, setEditValue] = useState('')

  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')

  const loadFacts = useCallback(async () => {
    try {
      setFacts((await api.get<{ facts: ProfileFact[] }>('/profile/facts')).facts)
    } catch (e) { setErr(String(e)) }
  }, [])

  const loadEntries = useCallback(async () => {
    try {
      const params = new URLSearchParams({ limit: '100' })
      if (memCategory !== 'all') params.set('category', memCategory)
      if (memSearch.trim()) params.set('search', memSearch.trim())
      const r = await api.get<{ entries: MemoryEntry[] }>(`/memory?${params}`)
      setEntries(r.entries || [])
    } catch (e) { setErr(String(e)) }
  }, [memCategory, memSearch])

  useEffect(() => { loadFacts() }, [loadFacts])
  useEffect(() => { loadEntries() }, [loadEntries])

  const importResume = async () => {
    setErr(''); setImported(null)
    try {
      const r = await api.post<{ imported: Record<string, number> }>('/profile/import-resume', { text: resumeText })
      setImported(r.imported)
      setResumeText('')
      loadFacts()
    } catch (e) { setErr(String(e)) }
  }

  const confirmFact = async (f: ProfileFact) => {
    try {
      await api.post('/profile/facts', { category: f.category, key: f.key, value: f.value, verified: true })
      loadFacts()
    } catch (e) { setErr(String(e)) }
  }

  const removeFact = async (id: number) => {
    try { await api.del(`/profile/facts/${id}`); loadFacts() } catch (e) { setErr(String(e)) }
  }

  const addFact = async () => {
    if (!newFact.key || !newFact.value) return
    try {
      await api.post('/profile/facts', { ...newFact, verified: true })
      setNewFact({ category: newFact.category, key: '', value: '' })
      loadFacts()
    } catch (e) { setErr(String(e)) }
  }

  const addMemory = async () => {
    if (!newMem.key.trim() || !newMem.value.trim()) return
    setErr(''); setNotice('')
    try {
      await api.post('/memory', {
        category: newMem.category,
        key: newMem.key.trim(),
        value: newMem.value.trim(),
        provenance: newMem.category === 'inferred_preference' ? 'inferred' : 'user_approved',
      })
      setNewMem({ ...newMem, key: '', value: '' })
      setNotice('Saved memory entry cleanly (secrets/tokens scrubbed automatically).')
      loadEntries()
    } catch (e) { setErr(String(e)) }
  }

  const saveEditMemory = async (id: number) => {
    setErr(''); setNotice('')
    try {
      await api.patch(`/memory/${id}`, { value: editValue })
      setEditingId(null)
      setNotice('Updated memory entry.')
      loadEntries()
    } catch (e) { setErr(String(e)) }
  }

  const promoteInferred = async (entry: MemoryEntry) => {
    setErr(''); setNotice('')
    try {
      await api.patch(`/memory/${entry.id}`, { category: 'approved_preference', approved: true })
      setNotice(`Promoted '${entry.key}' to Approved Preferences.`)
      loadEntries()
    } catch (e) { setErr(String(e)) }
  }

  const removeMemory = async (id: number) => {
    setErr(''); setNotice('')
    try {
      await api.del(`/memory/${id}`)
      setNotice('Deleted memory entry — excluded from future retrieval.')
      loadEntries()
    } catch (e) { setErr(String(e)) }
  }

  const exportJson = async () => {
    try {
      const data = await api.get<Record<string, unknown>>('/memory/export')
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `aevrit-memory-${new Date().toISOString().slice(0, 10)}.json`
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) { setErr(String(e)) }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">Memory Explorer</h2>
          <p className="text-sm text-slate-400">
            Separate verified profile facts (A14), user-approved preferences, task outcomes, and reusable procedures. Inferred items stay isolated until approved.
          </p>
        </div>
        <button onClick={exportJson}
          className="rounded-lg border border-white/15 hover:bg-white/5 text-slate-200 text-xs px-3 py-2 flex items-center gap-1.5 shrink-0">
          <Download size={14} /> Export Memory JSON
        </button>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{notice}</div>}

      {/* Section 1: User-Controlled Memory Store */}
      <section className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <h3 className="font-medium flex items-center gap-2">
            <ShieldCheck size={16} className="text-indigo-400" /> Preferences, Outcomes & Procedures ({entries.length})
          </h3>
          <div className="relative w-full md:w-64">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
            <input value={memSearch} onChange={e => setMemSearch(e.target.value)} placeholder="Search memory…"
              className="w-full rounded-lg bg-white/5 border border-white/10 pl-9 pr-3 py-1.5 text-xs outline-none focus:border-indigo-400" />
          </div>
        </div>

        <div className="flex flex-wrap gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
          {MEMORY_CATEGORIES.map(c => (
            <button key={c.id} onClick={() => setMemCategory(c.id)}
              className={`text-xs px-2.5 py-1.5 rounded-md ${memCategory === c.id ? 'bg-indigo-500/25 text-indigo-200' : 'text-slate-400 hover:text-slate-200'}`}>
              {c.label}
            </button>
          ))}
        </div>

        {/* Add Memory Form */}
        <div className="grid sm:grid-cols-12 gap-2">
          <select value={newMem.category} onChange={e => setNewMem({ ...newMem, category: e.target.value })}
            className="sm:col-span-3 rounded-lg bg-slate-900 border border-white/10 px-2.5 py-2 text-xs outline-none">
            <option value="approved_preference">Approved Preference</option>
            <option value="inferred_preference">Inferred (Unapproved)</option>
            <option value="task_outcome">Task Outcome</option>
            <option value="reusable_procedure">Reusable Procedure</option>
          </select>
          <input value={newMem.key} onChange={e => setNewMem({ ...newMem, key: e.target.value })}
            placeholder="Key (e.g. career_pref_interest_areas)"
            className="sm:col-span-3 rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none focus:border-indigo-400" />
          <input value={newMem.value} onChange={e => setNewMem({ ...newMem, value: e.target.value })}
            placeholder="Value (e.g. AI/ML, LLMs, Agentic AI)"
            className="sm:col-span-4 rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none focus:border-indigo-400" />
          <button onClick={addMemory}
            className="sm:col-span-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2 flex items-center justify-center gap-1">
            <Plus size={13} /> Save
          </button>
        </div>

        <div className="space-y-2">
          {entries.map(e => (
            <div key={e.id} className="rounded-lg border border-white/10 bg-white/[0.02] p-3 flex flex-col sm:flex-row sm:items-start justify-between gap-3">
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[11px] px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                    {e.category}
                  </span>
                  <span className="text-sm font-medium text-slate-100">{e.key}</span>
                  {e.approved ? (
                    <span className="text-[11px] text-emerald-400">✓ approved</span>
                  ) : (
                    <span className="text-[11px] text-amber-400">unapproved / inferred</span>
                  )}
                </div>

                {editingId === e.id ? (
                  <div className="flex gap-2 mt-1">
                    <input value={editValue} onChange={ev => setEditValue(ev.target.value)}
                      className="flex-1 rounded bg-white/5 border border-white/15 px-2.5 py-1 text-xs outline-none focus:border-indigo-400" />
                    <button onClick={() => saveEditMemory(e.id)}
                      className="text-xs px-2.5 py-1 rounded bg-emerald-500/20 text-emerald-300 flex items-center gap-1">
                      <Save size={12} /> Save
                    </button>
                    <button onClick={() => setEditingId(null)} className="text-xs text-slate-400">Cancel</button>
                  </div>
                ) : (
                  <p className="text-xs text-slate-300 break-words">{e.value}</p>
                )}

                <div className="text-[11px] text-slate-500 flex items-center gap-2">
                  <span>Source: {e.provenance}</span>
                  {e.created_at && <span className="flex items-center gap-1"><Clock size={10} /> {new Date(e.created_at).toLocaleString()}</span>}
                </div>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                {!e.approved && (
                  <button onClick={() => promoteInferred(e)} title="Approve & promote"
                    className="rounded-md bg-emerald-500/15 text-emerald-300 px-2 py-1 text-xs hover:bg-emerald-500/25">
                    Approve
                  </button>
                )}
                <button onClick={() => { setEditingId(e.id); setEditValue(e.value) }} title="Edit"
                  className="rounded-md bg-white/5 text-slate-300 p-1.5 hover:bg-white/10">
                  <Edit3 size={13} />
                </button>
                <button onClick={() => removeMemory(e.id)} title="Delete memory"
                  className="rounded-md bg-red-500/10 text-red-300 p-1.5 hover:bg-red-500/20">
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))}
          {entries.length === 0 && (
            <p className="text-xs text-slate-500">No memory entries in this category yet.</p>
          )}
        </div>
      </section>

      {/* Section 2: Verified Profile Facts (A14) */}
      <div className="grid lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
          <h3 className="font-medium mb-3 flex items-center gap-2"><Upload size={15} className="text-indigo-400" /> Import resume text</h3>
          <p className="text-xs text-slate-500 mb-3">Deterministic heuristics — nothing is invented. All imported facts require your confirmation.</p>
          <textarea value={resumeText} onChange={(e) => setResumeText(e.target.value)} rows={6}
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
          <h3 className="font-medium mb-3 flex items-center gap-2"><Plus size={15} className="text-indigo-400" /> Add verified profile fact (A14)</h3>
          <div className="space-y-2">
            <select value={newFact.category} onChange={(e) => setNewFact({ ...newFact, category: e.target.value })}
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none">
              {FACT_CATEGORIES.map((c) => <option key={c} value={c} className="bg-slate-900">{c}</option>)}
            </select>
            <input value={newFact.key} onChange={(e) => setNewFact({ ...newFact, key: e.target.value })} placeholder="Key (e.g. python)"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input value={newFact.value} onChange={(e) => setNewFact({ ...newFact, value: e.target.value })} placeholder="Value (e.g. Python — 3 years)"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <button onClick={addFact} className="rounded-lg bg-white/10 hover:bg-white/20 text-sm px-4 py-2">Add</button>
          </div>
        </section>
      </div>

      <section className="rounded-xl border border-white/10 bg-[#111827] p-5">
        <h3 className="font-medium mb-3">All profile facts ({facts.length})</h3>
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
                  <button onClick={() => confirmFact(f)} title="Confirm as verified"
                    className="rounded-md bg-emerald-500/15 text-emerald-300 p-1.5 hover:bg-emerald-500/25">
                    <Check size={13} />
                  </button>
                )}
                <button onClick={() => removeFact(f.id)} title="Delete"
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
