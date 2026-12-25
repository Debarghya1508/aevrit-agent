/** Memory Explorer — verified profile facts (A14) + user-controlled persistent memory. */
import { useCallback, useEffect, useState } from 'react'
import { api, type ProfileFact } from '../lib/api'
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
import {
  Check,
  Clock,
  Download,
  Edit3,
  List,
  Network,
  Plus,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  Upload,
} from 'lucide-react'

const FACT_CATEGORIES = [
  'basic',
  'education',
  'skill',
  'experience',
  'project',
  'certification',
  'preference',
  'objective',
  'link',
] as const

const MEMORY_CATEGORIES = [
  { id: 'all', label: 'All Memory' },
  { id: 'approved_preference', label: 'Approved Preferences' },
  { id: 'inferred_preference', label: 'Inferred (Unapproved)' },
  { id: 'working', label: 'Working' },
  { id: 'episodic', label: 'Episodic' },
  { id: 'semantic', label: 'Semantic' },
  { id: 'procedural', label: 'Procedural' },
  { id: 'task_outcome', label: 'Task Outcomes' },
  { id: 'reusable_procedure', label: 'Reusable Procedures' },
] as const

interface MemoryEntry {
  id: number
  category:
    | 'approved_preference'
    | 'inferred_preference'
    | 'working'
    | 'episodic'
    | 'semantic'
    | 'procedural'
    | 'task_outcome'
    | 'reusable_procedure'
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

  const [viewMode, setViewMode] = useState<'list' | 'graph'>('list')
  const [selectedGraphCat, setSelectedGraphCat] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')

  const loadFacts = useCallback(async () => {
    try {
      setFacts((await api.get<{ facts: ProfileFact[] }>('/profile/facts')).facts)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  const loadEntries = useCallback(async () => {
    try {
      const params = new URLSearchParams({ limit: '100' })
      if (memCategory !== 'all') params.set('category', memCategory)
      if (memSearch.trim()) params.set('search', memSearch.trim())
      const r = await api.get<{ entries: MemoryEntry[] }>(`/memory?${params}`)
      setEntries(r.entries || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [memCategory, memSearch])

  useEffect(() => {
    void loadFacts()
  }, [loadFacts])

  useEffect(() => {
    void loadEntries()
  }, [loadEntries])

  const importResume = async () => {
    setErr('')
    setImported(null)
    try {
      const r = await api.post<{ imported: Record<string, number> }>('/profile/import-resume', {
        text: resumeText,
      })
      setImported(r.imported)
      setResumeText('')
      await loadFacts()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const confirmFact = async (f: ProfileFact) => {
    try {
      await api.post('/profile/facts', {
        category: f.category,
        key: f.key,
        value: f.value,
        verified: true,
      })
      await loadFacts()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const removeFact = async (id: number) => {
    try {
      await api.del(`/profile/facts/${id}`)
      await loadFacts()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const addFact = async () => {
    if (!newFact.key || !newFact.value) return
    try {
      await api.post('/profile/facts', { ...newFact, verified: true })
      setNewFact({ category: newFact.category, key: '', value: '' })
      await loadFacts()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const addMemory = async () => {
    if (!newMem.key.trim() || !newMem.value.trim()) return
    setErr('')
    setNotice('')
    try {
      await api.post('/memory', {
        category: newMem.category,
        key: newMem.key.trim(),
        value: newMem.value.trim(),
        provenance: newMem.category === 'inferred_preference' ? 'inferred' : 'user_approved',
      })
      setNewMem({ ...newMem, key: '', value: '' })
      setNotice('Saved memory entry cleanly (secrets/tokens scrubbed automatically).')
      await loadEntries()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const saveEditMemory = async (id: number) => {
    setErr('')
    setNotice('')
    try {
      await api.patch(`/memory/${id}`, { value: editValue })
      setEditingId(null)
      setNotice('Updated memory entry.')
      await loadEntries()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const promoteInferred = async (entry: MemoryEntry) => {
    setErr('')
    setNotice('')
    try {
      await api.patch(`/memory/${entry.id}`, {
        category: 'approved_preference',
        approved: true,
      })
      setNotice(`Promoted '${entry.key}' to Approved Preferences.`)
      await loadEntries()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const removeMemory = async (id: number) => {
    setErr('')
    setNotice('')
    try {
      await api.del(`/memory/${id}`)
      setNotice('Deleted memory entry — excluded from future retrieval.')
      await loadEntries()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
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
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Memory Explorer"
        subtitle="Structured local SQLite memory: verified profile facts, approved preferences, task outcomes, and reusable procedures. Inferred items remain isolated until you approve them."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded border border-slate-200/12 bg-[#080B10] p-0.5">
              <button
                type="button"
                onClick={() => setViewMode('list')}
                className={`inline-flex items-center gap-1.5 rounded-xs px-2.5 py-1 text-xs cursor-pointer ${
                  viewMode === 'list' ? 'bg-[#151D27] text-[#71DFFF]' : 'text-[#A0AAB8]'
                }`}
              >
                <List size={12} /> Registry
              </button>
              <button
                type="button"
                onClick={() => setViewMode('graph')}
                className={`inline-flex items-center gap-1.5 rounded-xs px-2.5 py-1 text-xs cursor-pointer ${
                  viewMode === 'graph' ? 'bg-[#151D27] text-[#71DFFF]' : 'text-[#A0AAB8]'
                }`}
              >
                <Network size={12} /> Knowledge Graph
              </button>
            </div>
            <Button variant="secondary" size="sm" onClick={() => void exportJson()}>
              <Download size={14} /> Export JSON
            </Button>
          </div>
        }
      />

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

      {/* Optional Knowledge Graph derived strictly from real ProfileFact & MemoryEntry records */}
      {viewMode === 'graph' && (
        <Panel>
          <PanelHeader
            title="Personal Knowledge Graph"
            subtitle="Derived strictly from your stored profile facts and memory records."
            icon={<Network size={15} className="text-[#71DFFF]" />}
          />
          <div className="grid gap-6 p-5 lg:grid-cols-12">
            <div className="flex items-center justify-center rounded border border-slate-200/8 bg-[#050609] p-4 lg:col-span-7">
              {(() => {
                const groups = [
                  { id: 'skill', label: 'Skills', items: facts.filter((f) => f.category === 'skill') },
                  { id: 'project', label: 'Projects', items: facts.filter((f) => f.category === 'project') },
                  { id: 'education', label: 'Education', items: facts.filter((f) => f.category === 'education') },
                  { id: 'experience', label: 'Experience', items: facts.filter((f) => f.category === 'experience') },
                  { id: 'approved_preference', label: 'Approved Prefs', items: entries.filter((e) => e.category === 'approved_preference') },
                  { id: 'reusable_procedure', label: 'Procedures', items: entries.filter((e) => e.category === 'reusable_procedure') },
                ].filter((g) => g.items.length > 0)

                if (groups.length === 0) {
                  return (
                    <p className="py-12 text-xs text-[#647182]">
                      Add profile facts or memory entries to visualize real knowledge relationships.
                    </p>
                  )
                }

                const cx = 190
                const cy = 140
                const r = 95
                return (
                  <svg viewBox="0 0 380 280" className="w-full max-w-md" role="img" aria-label="Knowledge graph">
                    {groups.map((g, idx) => {
                      const angle = (idx / groups.length) * Math.PI * 2 - Math.PI / 2
                      const nx = cx + Math.cos(angle) * r
                      const ny = cy + Math.sin(angle) * r
                      const active = selectedGraphCat === g.id
                      return (
                        <g
                          key={g.id}
                          onClick={() => setSelectedGraphCat(active ? null : g.id)}
                          className="cursor-pointer"
                        >
                          <line
                            x1={cx}
                            y1={cy}
                            x2={nx}
                            y2={ny}
                            stroke={active ? '#71DFFF' : 'rgba(240,244,248,0.16)'}
                            strokeWidth={active ? 1.6 : 1}
                          />
                          <circle
                            cx={nx}
                            cy={ny}
                            r={22}
                            fill={active ? '#151D27' : '#090D13'}
                            stroke={active ? '#71DFFF' : 'rgba(240,244,248,0.22)'}
                            strokeWidth={1.2}
                          />
                          <text
                            x={nx}
                            y={ny - 2}
                            textAnchor="middle"
                            fill="#F0F4F8"
                            fontSize="9"
                            fontWeight="600"
                          >
                            {g.label}
                          </text>
                          <text
                            x={nx}
                            y={ny + 10}
                            textAnchor="middle"
                            fill="#71DFFF"
                            fontSize="9"
                          >
                            {g.items.length}
                          </text>
                        </g>
                      )
                    })}
                    <circle cx={cx} cy={cy} r={28} fill="#080B10" stroke="#71DFFF" strokeWidth="1.4" />
                    <text x={cx} y={cy + 3} textAnchor="middle" fill="#F0F4F8" fontSize="10" fontWeight="600">
                      AEVRIT
                    </text>
                  </svg>
                )
              })()}
            </div>
            <div className="space-y-2 lg:col-span-5">
              <div className="aevrit-label">
                {selectedGraphCat ? `Connected Records (${selectedGraphCat})` : 'Select a node to inspect'}
              </div>
              <div className="max-h-64 space-y-1.5 overflow-y-auto text-xs">
                {(selectedGraphCat
                  ? [
                      ...facts
                        .filter((f) => f.category === selectedGraphCat)
                        .map((f) => ({ id: `f-${f.id}`, k: f.key, v: f.value, verified: f.is_verified })),
                      ...entries
                        .filter((e) => e.category === selectedGraphCat)
                        .map((e) => ({ id: `e-${e.id}`, k: e.key, v: e.value, verified: e.approved })),
                    ]
                  : facts.slice(0, 8).map((f) => ({
                      id: `f-${f.id}`,
                      k: f.key,
                      v: f.value,
                      verified: f.is_verified,
                    }))
                ).map((item) => (
                  <div
                    key={item.id}
                    className="rounded border border-slate-200/8 bg-[#050609] px-3 py-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono-tech text-[#71DFFF] truncate">{item.k}</span>
                      <StatusBadge tone={item.verified ? 'ok' : 'warn'}>
                        {item.verified ? 'verified' : 'unverified'}
                      </StatusBadge>
                    </div>
                    <div className="mt-0.5 text-[#A0AAB8] truncate">{item.v}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </Panel>
      )}

      {/* Section 1: User-Controlled Memory Store */}
      <Panel>
        <PanelHeader
          title={`Preferences, Outcomes & Procedures (${entries.length})`}
          icon={<ShieldCheck size={15} className="text-sky-400" />}
          actions={
            <div className="relative w-full sm:w-64">
              <Search
                size={13}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-500"
              />
              <input
                value={memSearch}
                onChange={(e) => setMemSearch(e.target.value)}
                placeholder="Search memory…"
                aria-label="Search memory entries"
                className={`${inputClass} pl-8 py-1.5 text-xs`}
              />
            </div>
          }
        />

        <div className="space-y-4 p-5">
          <div className="flex flex-wrap gap-1 rounded-lg border border-slate-400/15 bg-[#0b1019] p-1">
            {MEMORY_CATEGORIES.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => setMemCategory(c.id)}
                className={`rounded-md px-2.5 py-1.5 text-xs transition-colors cursor-pointer ${
                  memCategory === c.id
                    ? 'bg-sky-500/15 text-sky-300 font-medium'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {c.label}
              </button>
            ))}
          </div>

          <div className="grid gap-2 sm:grid-cols-12">
            <select
              value={newMem.category}
              onChange={(e) => setNewMem({ ...newMem, category: e.target.value })}
              aria-label="Memory category"
              className={`${inputClass} sm:col-span-3 text-xs`}
            >
              <option value="approved_preference">Approved Preference</option>
              <option value="inferred_preference">Inferred (Unapproved)</option>
              <option value="task_outcome">Task Outcome</option>
              <option value="reusable_procedure">Reusable Procedure</option>
            </select>
            <input
              value={newMem.key}
              onChange={(e) => setNewMem({ ...newMem, key: e.target.value })}
              placeholder="Key (e.g. career_pref_interest_areas)"
              aria-label="Memory key"
              className={`${inputClass} sm:col-span-3 text-xs`}
            />
            <input
              value={newMem.value}
              onChange={(e) => setNewMem({ ...newMem, value: e.target.value })}
              placeholder="Value (e.g. AI/ML, LLMs, Agentic AI)"
              aria-label="Memory value"
              className={`${inputClass} sm:col-span-4 text-xs`}
            />
            <Button
              variant="primary"
              size="sm"
              onClick={() => void addMemory()}
              className="sm:col-span-2"
            >
              <Plus size={13} /> Save
            </Button>
          </div>

          <div className="space-y-2">
            {entries.map((e) => (
              <div
                key={e.id}
                className="flex flex-col justify-between gap-3 rounded-lg border border-slate-400/10 bg-[#0b1019] p-3.5 sm:flex-row sm:items-start"
              >
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge tone="cool">{e.category}</StatusBadge>
                    <span className="font-mono-tech text-xs font-medium text-slate-100">
                      {e.key}
                    </span>
                    <StatusBadge tone={e.approved ? 'ok' : 'warn'}>
                      {e.approved ? 'Approved' : 'Unapproved / Inferred'}
                    </StatusBadge>
                  </div>

                  {editingId === e.id ? (
                    <div className="mt-1 flex gap-2">
                      <input
                        value={editValue}
                        onChange={(ev) => setEditValue(ev.target.value)}
                        aria-label="Edit memory value"
                        className={`${inputClass} flex-1 py-1 text-xs`}
                      />
                      <Button variant="success" size="sm" onClick={() => void saveEditMemory(e.id)}>
                        <Save size={12} /> Save
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setEditingId(null)}>
                        Cancel
                      </Button>
                    </div>
                  ) : (
                    <p className="break-words text-xs leading-relaxed text-slate-300">{e.value}</p>
                  )}

                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                    <span>Provenance: {e.provenance}</span>
                    {e.created_at && (
                      <span className="inline-flex items-center gap-1 tabular-nums">
                        <Clock size={10} /> {new Date(e.created_at).toLocaleString()}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1.5">
                  {!e.approved && (
                    <Button variant="success" size="sm" onClick={() => void promoteInferred(e)}>
                      Approve
                    </Button>
                  )}
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setEditingId(e.id)
                      setEditValue(e.value)
                    }}
                    title="Edit"
                    aria-label={`Edit ${e.key}`}
                  >
                    <Edit3 size={12} />
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={() => void removeMemory(e.id)}
                    title="Delete memory"
                    aria-label={`Delete ${e.key}`}
                  >
                    <Trash2 size={12} />
                  </Button>
                </div>
              </div>
            ))}
            {entries.length === 0 && (
              <EmptyState
                title="No memory entries in this category"
                description="Add a preference, outcome, or procedure above, or switch category filters."
              />
            )}
          </div>
        </div>
      </Panel>

      {/* Section 2: Verified Profile Facts (A14) */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel>
          <PanelHeader
            title="Import Resume Text"
            subtitle="Deterministic heuristics — imported facts stay unverified until you confirm them."
            icon={<Upload size={15} className="text-sky-400" />}
          />
          <div className="space-y-3 p-5">
            <textarea
              value={resumeText}
              onChange={(e) => setResumeText(e.target.value)}
              rows={6}
              placeholder="Paste your resume text here…"
              aria-label="Resume text to import"
              className={inputClass}
            />
            <Button
              variant="primary"
              size="sm"
              onClick={() => void importResume()}
              disabled={!resumeText.trim()}
            >
              Import Facts
            </Button>
            {imported && (
              <p className="text-xs text-emerald-300">
                Imported —{' '}
                {Object.entries(imported)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(', ')}{' '}
                (pending verification)
              </p>
            )}
          </div>
        </Panel>

        <Panel>
          <PanelHeader
            title="Add Verified Profile Fact"
            subtitle="Used as ground truth for Career document tailoring."
            icon={<Plus size={15} className="text-[var(--obs-cool)]" />}
          />
          <div className="space-y-3 p-5">
            <select
              value={newFact.category}
              onChange={(e) => setNewFact({ ...newFact, category: e.target.value })}
              aria-label="Profile fact category"
              className={inputClass}
            >
              {FACT_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <input
              value={newFact.key}
              onChange={(e) => setNewFact({ ...newFact, key: e.target.value })}
              placeholder="Key (e.g. python)"
              aria-label="Fact key"
              className={inputClass}
            />
            <input
              value={newFact.value}
              onChange={(e) => setNewFact({ ...newFact, value: e.target.value })}
              placeholder="Value (e.g. Python — 3 years)"
              aria-label="Fact value"
              className={inputClass}
            />
            <Button variant="secondary" size="sm" onClick={() => void addFact()}>
              Add Verified Fact
            </Button>
          </div>
        </Panel>
      </div>

      <Panel>
        <PanelHeader title={`All Profile Facts (${facts.length})`} />
        <div className="space-y-2 p-5">
          {facts.map((f) => (
            <div
              key={f.id}
              className="flex items-center justify-between gap-3 rounded-lg border border-slate-400/10 bg-[#0b1019] px-3.5 py-2.5"
            >
              <div className="min-w-0">
                <div className="truncate text-sm">
                  <span className="mr-2 font-mono-tech text-[11px] uppercase text-slate-500">
                    {f.category}
                  </span>
                  <span className="font-medium text-slate-200">{f.key}</span>
                  <span className="text-slate-400"> = {f.value}</span>
                </div>
                <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500">
                  <span>Source: {f.provenance}</span>
                  <StatusBadge tone={f.is_verified ? 'ok' : 'warn'}>
                    {f.is_verified ? 'Verified' : 'Unverified'}
                  </StatusBadge>
                </div>
              </div>
              <div className="flex shrink-0 gap-1.5">
                {!f.is_verified && (
                  <Button
                    variant="success"
                    size="sm"
                    onClick={() => void confirmFact(f)}
                    title="Confirm as verified"
                    aria-label={`Verify ${f.key}`}
                  >
                    <Check size={12} />
                  </Button>
                )}
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => void removeFact(f.id)}
                  title="Delete fact"
                  aria-label={`Delete ${f.key}`}
                >
                  <Trash2 size={12} />
                </Button>
              </div>
            </div>
          ))}
          {facts.length === 0 && (
            <p className="text-sm text-slate-400">
              No profile facts yet — import your resume or add facts manually.
            </p>
          )}
        </div>
      </Panel>
    </div>
  )
}
