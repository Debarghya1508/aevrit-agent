/** Skills Library — browse, enable/disable, and learn reusable skills. */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Brain, Loader2, Plus, X, CheckCircle, AlertCircle, BookOpen, Sparkles,
  Edit, Trash2, Copy
} from 'lucide-react'

interface Skill {
  id: number
  name: string
  description: string | null
  origin: 'authored' | 'learned' | 'bundled'
  status: 'active' | 'quarantined' | 'disabled'
  file_path: string | null
  last_executed_at: string | null
  success_count: number
  failure_count: number
}

interface SkillCandidate {
  name: string
  description: string
  code: string
  source_task: string
  extracted_from: string
}

export default function SkillsLibrary() {
  const [skills, setSkills] = useState<Skill[]>([])
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [showModal, setShowModal] = useState(false)
  const [editingSkill, setEditingSkill] = useState<Skill | null>(null)
  const [formName, setFormName] = useState('')
  const [formDescription, setFormDescription] = useState('')
  const [formCode, setFormCode] = useState('')
  const [formOrigin, setFormOrigin] = useState<'authored' | 'learned' | 'bundled'>('authored')
  const [candidates, setCandidates] = useState<SkillCandidate[]>([])
  const [showCandidates, setShowCandidates] = useState(false)
  const [extractLoading, setExtractLoading] = useState(false)

  const loadSkills = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ skills: Skill[] }>('/skills')
      setSkills(res.skills || [])
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadCandidates = useCallback(async () => {
    try {
      const res = await api.get<{ candidates: SkillCandidate[] }>('/skills/candidates')
      setCandidates(res.candidates || [])
    } catch { /* */ }
  }, [])

  const handleSaveSkill = useCallback(async () => {
    if (!formName.trim() || !formCode.trim()) {
      setErr('Name and code are required')
      return
    }
    setLoading(true)
    setErr(null)
    try {
      if (editingSkill) {
        await api.patch(`/skills/${editingSkill.id}`, {
          name: formName,
          description: formDescription,
          code: formCode,
          origin: formOrigin,
        })
      } else {
        await api.post('/skills', {
          name: formName,
          description: formDescription,
          code: formCode,
          origin: formOrigin,
        })
      }
      setShowModal(false)
      setEditingSkill(null)
      loadSkills()
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [editingSkill, formName, formDescription, formCode, formOrigin, loadSkills])

  const handleDeleteSkill = useCallback(async (id: number) => {
    if (!confirm('Delete this skill?')) return
    setLoading(true)
    setErr(null)
    try {
      await api.del(`/skills/${id}`)
      loadSkills()
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [loadSkills])

  const handleToggleStatus = useCallback(async (skill: Skill) => {
    const newStatus = skill.status === 'active' ? 'disabled' : 'active'
    setLoading(true)
    setErr(null)
    try {
      await api.patch(`/skills/${skill.id}`, { status: newStatus })
      loadSkills()
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [loadSkills])

  const handleExtractFromTask = useCallback(async () => {
    setExtractLoading(true)
    setErr(null)
    try {
      const data = await api.post<{ candidates: SkillCandidate[] }>('/skills/candidates')
      setCandidates(data.candidates)
      setShowCandidates(true)
    } catch (e) {
      setErr(String(e))
    } finally {
      setExtractLoading(false)
    }
  }, [])

  const handleAdoptCandidate = useCallback(async (candidate: SkillCandidate) => {
    setFormName(candidate.name)
    setFormDescription(candidate.description)
    setFormCode(candidate.code)
    setFormOrigin('learned')
    setEditingSkill(null)
    setShowModal(true)
    setShowCandidates(false)
  }, [])

  const openNewSkill = useCallback(() => {
    setFormName('')
    setFormDescription('')
    setFormCode('')
    setFormOrigin('authored')
    setEditingSkill(null)
    setShowModal(true)
  }, [])

  const openEditSkill = useCallback((skill: Skill) => {
    setFormName(skill.name)
    setFormDescription(skill.description || '')
    setFormCode(skill.file_path ? '' : '') // would fetch from file
    setFormOrigin(skill.origin)
    setEditingSkill(skill)
    setShowModal(true)
  }, [])

  useEffect(() => { loadSkills(); loadCandidates() }, [loadSkills, loadCandidates])

  const originColors: Record<string, string> = {
    authored: 'bg-blue-500/20 text-blue-300',
    learned: 'bg-emerald-500/20 text-emerald-300',
    bundled: 'bg-violet-500/20 text-violet-300',
  }

  const statusColors: Record<string, string> = {
    active: 'bg-emerald-500/20 text-emerald-300',
    quarantined: 'bg-amber-500/20 text-amber-300',
    disabled: 'bg-slate-500/20 text-slate-300',
  }

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] gap-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
        <div>
          <h2 className="text-2xl font-semibold">Skills Library</h2>
          <p className="text-sm text-slate-500">Reusable agent skills — authored, learned from tasks, or bundled. Enable, edit, or extract new skills from completed work.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={openNewSkill} className="px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 flex items-center gap-1">
            <Plus size={14} /> New Skill
          </button>
          <button onClick={handleExtractFromTask} disabled={extractLoading} className="px-3 py-2 rounded-lg bg-emerald-500/20 text-emerald-300 text-sm hover:bg-emerald-500/30 flex items-center gap-1 disabled:opacity-50">
            <Sparkles size={14} className={extractLoading ? 'animate-spin' : ''} /> Extract from Tasks
          </button>
          <button onClick={() => setShowCandidates(true)} disabled={candidates.length === 0} className="px-3 py-2 rounded-lg bg-violet-500/20 text-violet-300 text-sm hover:bg-violet-500/30 flex items-center gap-1">
            <BookOpen size={14} /> Candidates ({candidates.length})
          </button>
        </div>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      {/* Skills Grid */}
      <div className="flex-1 overflow-hidden rounded-xl border border-white/10 bg-[#0d1220]">
        {loading && skills.length === 0 ? (
          <div className="flex items-center justify-center h-full">
            <Loader2 size={32} className="animate-spin text-indigo-400" />
          </div>
        ) : (
          <div className="p-4">
            {skills.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-center text-slate-500">
                <Brain size={48} className="mb-3 text-slate-600" />
                <p>No skills yet. Create one or extract from completed tasks.</p>
              </div>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {skills.map(skill => (
                  <div key={skill.id} className="rounded-xl border border-white/10 p-4 hover:border-indigo-500/30 transition-colors">
                    <div className="flex items-start justify-between mb-3">
                      <div className="flex items-center gap-2">
                        <Brain size={18} className="text-indigo-400" />
                        <h3 className="font-medium text-slate-100">{skill.name}</h3>
                      </div>
                      <span className={`text-xs rounded-full px-2 py-0.5 ${originColors[skill.origin]}`}>
                        {skill.origin}
                      </span>
                    </div>
                    {skill.description && (
                      <p className="text-sm text-slate-400 mb-3 line-clamp-2">{skill.description}</p>
                    )}
                    <div className="flex items-center gap-2 mb-3">
                      <span className={`text-xs rounded-full px-2 py-0.5 ${statusColors[skill.status]}`}>
                        {skill.status}
                      </span>
                      {skill.success_count > 0 && (
                        <span className="text-xs text-emerald-400 flex items-center gap-1">
                          <CheckCircle size={10} /> {skill.success_count}
                        </span>
                      )}
                      {skill.failure_count > 0 && (
                        <span className="text-xs text-red-400 flex items-center gap-1">
                          <AlertCircle size={10} /> {skill.failure_count}
                        </span>
                      )}
                    </div>
                    {skill.last_executed_at && (
                      <p className="text-xs text-slate-500 mb-3">
                        Last run: {new Date(skill.last_executed_at).toLocaleString()}
                      </p>
                    )}
                    <div className="flex gap-2">
                      <button
                        onClick={() => handleToggleStatus(skill)}
                        className={`flex-1 px-2 py-1.5 rounded-lg text-xs flex items-center justify-center gap-1 ${
                          skill.status === 'active'
                            ? 'bg-red-500/20 text-red-300 hover:bg-red-500/30'
                            : 'bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30'
                        }`}
                      >
                        {skill.status === 'active' ? 'Disable' : 'Enable'}
                      </button>
                      <button onClick={() => openEditSkill(skill)} className="px-2 py-1.5 rounded-lg bg-white/5 border border-white/10 text-xs text-slate-300 hover:bg-white/10 flex items-center gap-1">
                        <Edit size={10} />
                      </button>
                      <button onClick={() => handleDeleteSkill(skill.id)} className="px-2 py-1.5 rounded-lg bg-red-500/20 text-red-300 hover:bg-red-500/30 text-xs flex items-center gap-1">
                        <Trash2 size={10} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* New/Edit Skill Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60" onClick={() => setShowModal(false)}>
          <div className="w-full max-w-3xl max-h-[90vh] rounded-xl border border-white/10 bg-[#0d1220] overflow-hidden flex flex-col" onClick={e => e.stopPropagation()}>
            <div className="flex items-center justify-between p-4 border-b border-white/10">
              <h3 className="font-medium">{editingSkill ? 'Edit Skill' : 'New Skill'}</h3>
              <button onClick={() => setShowModal(false)} className="text-slate-400 hover:text-slate-200">
                <X size={20} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              <div>
                <label className="text-xs text-slate-400 mb-1 block">Name *</label>
                <input
                  value={formName}
                  onChange={e => setFormName(e.target.value)}
                  placeholder="e.g., linkedin_outreach_draft"
                  className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400 mb-1 block">Origin</label>
                <select value={formOrigin} onChange={e => setFormOrigin(e.target.value as 'authored' | 'learned' | 'bundled')} className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400">
                  <option value="authored">Authored</option>
                  <option value="learned">Learned</option>
                  <option value="bundled">Bundled</option>
                </select>
              </div>
              <div>
                <label className="text-xs text-slate-400 mb-1 block">Description</label>
                <textarea
                  value={formDescription}
                  onChange={e => setFormDescription(e.target.value)}
                  placeholder="What does this skill do?"
                  className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[60px]"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400 mb-1 block">Code (TypeScript/JS) *</label>
                <textarea
                  value={formCode}
                  onChange={e => setFormCode(e.target.value)}
                  placeholder="// Skill implementation\nexport async function run(input: any) {\n  // ...\n  return result;\n}"
                  className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[200px] font-mono"
                  spellCheck={false}
                />
              </div>
              <div className="flex justify-end gap-2 pt-4 border-t border-white/10">
                <button onClick={() => setShowModal(false)} className="px-4 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5">
                  Cancel
                </button>
                <button onClick={handleSaveSkill} disabled={loading} className="px-4 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 disabled:opacity-50 flex items-center gap-1">
                  <Loader2 size={14} className={loading ? 'animate-spin' : 'hidden'} />
                  {editingSkill ? 'Update' : 'Create'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Candidates Modal */}
      {showCandidates && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60" onClick={() => setShowCandidates(false)}>
          <div className="w-full max-w-4xl max-h-[90vh] rounded-xl border border-white/10 bg-[#0d1220] overflow-hidden flex flex-col" onClick={e => e.stopPropagation()}>
            <div className="flex items-center justify-between p-4 border-b border-white/10">
              <h3 className="font-medium flex items-center gap-2"><Sparkles size={18} className="text-emerald-400" /> Extracted Skill Candidates</h3>
              <button onClick={() => setShowCandidates(false)} className="text-slate-400 hover:text-slate-200">
                <X size={20} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {candidates.length === 0 ? (
                <div className="text-center text-slate-500 py-8">No candidates extracted yet. Click "Extract from Tasks" to analyze completed work.</div>
              ) : (
                <div className="space-y-3">
                  {candidates.map((c, i) => (
                    <div key={i} className="rounded-xl border border-white/10 p-4">
                      <div className="flex items-start justify-between mb-2">
                        <div>
                          <h4 className="font-medium text-emerald-300">{c.name}</h4>
                          <p className="text-xs text-slate-400">From: {c.source_task}</p>
                        </div>
                      </div>
                      <p className="text-sm text-slate-300 mb-3">{c.description}</p>
                      <div className="rounded-lg bg-white/5 p-3 font-mono text-xs text-slate-300 max-h-40 overflow-y-auto">
                        {c.code}
                      </div>
                      <div className="flex gap-2 mt-3">
                        <button onClick={() => handleAdoptCandidate(c)} className="px-3 py-1.5 rounded-lg bg-emerald-500/20 text-emerald-300 text-sm hover:bg-emerald-500/30 flex items-center gap-1">
                          <CheckCircle size={12} /> Adopt as Skill
                        </button>
                        <button onClick={() => navigator.clipboard.writeText(c.code)} className="px-3 py-1.5 rounded-lg bg-white/5 border border-white/10 text-sm text-slate-300 hover:bg-white/10 flex items-center gap-1">
                          <Copy size={12} /> Copy Code
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}