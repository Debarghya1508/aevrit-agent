/** Skills Library — real Hermes SKILL.md registry, execution, versioning, rollback & governed learning. */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Brain, Loader2, Plus, X, CheckCircle, AlertCircle, BookOpen, Sparkles,
  Edit, Trash2, Play, History, RotateCcw, Shield
} from 'lucide-react'

interface Skill {
  id: number
  name: string
  description: string | null
  origin: 'authored' | 'learned' | 'bundled'
  status: 'active' | 'quarantined' | 'disabled'
  file_path: string | null
  file_exists?: boolean
  current_version?: number
  version_count?: number
  content?: string
  required_tools?: string[]
  required_permissions?: string[]
  last_executed_at: string | null
  success_count: number
  failure_count: number
}

interface SkillVersion {
  id: number
  version: number
  content: string
  changelog: string | null
  created_at: string | null
}

interface SkillCandidate {
  id: number
  name: string
  description: string
  content: string
  required_tools: string[]
  required_permissions: string[]
  source_task: string
  status: string
  created_at: string | null
}

const DEFAULT_SKILL_TEMPLATE = `---
name: my-new-skill
description: "Short description of what this skill does."
version: 1.0.0
author: AEVRIT
---

# my-new-skill

## Purpose
Describe the procedure goal.

## Required Tools & Permissions
- Read-only local AEVRIT state (SENDS_ENABLED=False)

## Procedure
1. Retrieve relevant approved memory.
2. Execute verified local steps.

## Verification
Confirm output matches expectations without leaking secrets.

## Failure Handling
Report missing inputs clearly without bypassing privacy or approval gates.
`

export default function SkillsLibrary() {
  const [skills, setSkills] = useState<Skill[]>([])
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [execOutput, setExecOutput] = useState<string | null>(null)
  const [execMode, setExecMode] = useState<string | null>(null)

  // Create / Edit modal
  const [showModal, setShowModal] = useState(false)
  const [editingSkill, setEditingSkill] = useState<Skill | null>(null)
  const [formName, setFormName] = useState('')
  const [formDescription, setFormDescription] = useState('')
  const [formCode, setFormCode] = useState('')
  const [formOrigin, setFormOrigin] = useState<'authored' | 'learned' | 'bundled'>('authored')

  // Version history modal
  const [historySkill, setHistorySkill] = useState<Skill | null>(null)
  const [versions, setVersions] = useState<SkillVersion[]>([])

  // Governed candidates modal
  const [candidates, setCandidates] = useState<SkillCandidate[]>([])
  const [showCandidates, setShowCandidates] = useState(false)
  const [extractLoading, setExtractLoading] = useState(false)

  const loadSkills = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ skills: Skill[] }>('/skills')
      setSkills(res.skills || [])
    } catch (e) { setErr(String(e)) } finally { setLoading(false) }
  }, [])

  const loadCandidates = useCallback(async () => {
    try {
      const res = await api.get<{ candidates: SkillCandidate[] }>('/skills/candidates?status=pending')
      setCandidates(res.candidates || [])
    } catch { /* */ }
  }, [])

  useEffect(() => { loadSkills(); loadCandidates() }, [loadSkills, loadCandidates])

  const handleSaveSkill = async () => {
    if (!formName.trim() || !formCode.trim()) {
      setErr('Name and SKILL.md content are required')
      return
    }
    setErr(null); setNotice(null)
    try {
      if (editingSkill) {
        await api.patch(`/skills/${editingSkill.id}`, {
          description: formDescription,
          code: formCode,
        })
        setNotice(`Updated '${editingSkill.name}' (new version saved to SKILL.md).`)
      } else {
        await api.post('/skills', {
          name: formName.trim(),
          description: formDescription.trim(),
          code: formCode,
          origin: formOrigin,
        })
        setNotice(`Created Hermes skill '${formName.trim()}' in .hermes/skills/.`)
      }
      setShowModal(false)
      setEditingSkill(null)
      await loadSkills()
    } catch (e) { setErr(String(e)) }
  }

  const handleToggleStatus = async (skill: Skill) => {
    const newStatus = skill.status === 'active' ? 'disabled' : 'active'
    setErr(null)
    try {
      await api.patch(`/skills/${skill.id}`, { status: newStatus })
      setNotice(`Skill '${skill.name}' is now ${newStatus}.`)
      await loadSkills()
    } catch (e) { setErr(String(e)) }
  }

  const handleExecuteSkill = async (skill: Skill, useHermes = false) => {
    setErr(null); setNotice(null); setExecOutput(null); setExecMode(null)
    try {
      const res = await api.post<{ ok: boolean; skill: string; execution_mode?: string; result: unknown }>(
        `/skills/${skill.id}/execute`,
        { use_hermes: useHermes },
      )
      const mode = res.execution_mode || 'predefined_handler'
      setExecMode(mode)
      setNotice(`Skill '${skill.name}' completed (${mode}).`)
      setExecOutput(JSON.stringify(res.result, null, 2))
      await loadSkills()
      await loadCandidates()
    } catch (e) { setErr(String(e)) }
  }

  const handleDeleteSkill = async (skill: Skill) => {
    setErr(null); setNotice(null)
    try {
      await api.del(`/skills/${skill.id}`)
      setNotice(`Deleted '${skill.name}' from SQLite and .hermes/skills/.`)
      await loadSkills()
    } catch (e) { setErr(String(e)) }
  }

  const openVersions = async (skill: Skill) => {
    setHistorySkill(skill)
    try {
      const res = await api.get<{ versions: SkillVersion[] }>(`/skills/${skill.id}/versions`)
      setVersions(res.versions || [])
    } catch (e) { setErr(String(e)) }
  }

  const handleRollback = async (skillId: number, version: number) => {
    setErr(null)
    try {
      await api.post(`/skills/${skillId}/rollback`, { version })
      setNotice(`Rolled back skill to v${version}.`)
      setHistorySkill(null)
      await loadSkills()
    } catch (e) { setErr(String(e)) }
  }

  const handleExtractFromOutcomes = async () => {
    setExtractLoading(true); setErr(null)
    try {
      const data = await api.post<{ candidates: SkillCandidate[] }>('/skills/candidates')
      setCandidates(data.candidates || [])
      setShowCandidates(true)
    } catch (e) { setErr(String(e)) } finally { setExtractLoading(false) }
  }

  const handleReviewCandidate = async (id: number, decision: 'approve' | 'reject') => {
    setErr(null); setNotice(null)
    try {
      await api.post(`/skills/candidates/${id}/review`, { decision })
      setNotice(decision === 'approve' ? 'Approved & activated learned skill!' : 'Rejected skill candidate.')
      await loadCandidates()
      await loadSkills()
    } catch (e) { setErr(String(e)) }
  }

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
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
        <div>
          <h2 className="text-2xl font-semibold">Skills Library</h2>
          <p className="text-sm text-slate-400">
            Hermes-native <code>SKILL.md</code> skills in <code>.hermes/skills/</code> — versioned, permission-checked, and governed by human review.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => {
              setFormName(''); setFormDescription(''); setFormCode(DEFAULT_SKILL_TEMPLATE)
              setFormOrigin('authored'); setEditingSkill(null); setShowModal(true)
            }}
            className="px-3 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs flex items-center gap-1.5"
          >
            <Plus size={14} /> New Skill
          </button>
          <button onClick={handleExtractFromOutcomes} disabled={extractLoading}
            className="px-3 py-2 rounded-lg bg-emerald-500/20 text-emerald-300 text-xs hover:bg-emerald-500/30 flex items-center gap-1.5 disabled:opacity-50">
            <Sparkles size={14} className={extractLoading ? 'animate-spin' : ''} /> Propose from Outcomes
          </button>
          <button onClick={() => setShowCandidates(true)}
            className="px-3 py-2 rounded-lg bg-violet-500/20 text-violet-300 text-xs hover:bg-violet-500/30 flex items-center gap-1.5">
            <BookOpen size={14} /> Candidates ({candidates.length})
          </button>
        </div>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{notice}</div>}

      {execOutput && (
        <div className="rounded-xl border border-indigo-500/30 bg-[#0d1220] p-4 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-indigo-300">
              Latest Skill Output — Mode: <code className="px-1.5 py-0.5 rounded bg-indigo-500/20">{execMode || 'unknown'}</code>
            </span>
            <button onClick={() => setExecOutput(null)} className="text-xs text-slate-400">Dismiss</button>
          </div>
          <pre className="text-xs text-slate-200 max-h-56 overflow-y-auto bg-black/30 rounded p-3 font-mono">{execOutput}</pre>
        </div>
      )}

      {/* Skills Grid */}
      <div className="rounded-xl border border-white/10 bg-[#0d1220] p-4">
        {loading && skills.length === 0 ? (
          <div className="flex items-center justify-center h-48">
            <Loader2 size={28} className="animate-spin text-indigo-400" />
          </div>
        ) : skills.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-48 text-slate-500 text-sm">
            <Brain size={40} className="mb-2 text-slate-600" />
            <p>No skills installed yet.</p>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-2">
            {skills.map(skill => (
              <div key={skill.id} className="rounded-xl border border-white/10 bg-white/[0.02] p-4 flex flex-col justify-between gap-3">
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <Brain size={16} className="text-indigo-400 shrink-0" />
                      <h3 className="font-medium text-sm text-slate-100 truncate">{skill.name}</h3>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className={`text-[11px] rounded-full px-2 py-0.5 ${originColors[skill.origin]}`}>{skill.origin}</span>
                      <span className={`text-[11px] rounded-full px-2 py-0.5 ${statusColors[skill.status]}`}>{skill.status}</span>
                      <span className="text-[11px] rounded px-1.5 py-0.5 bg-white/5 text-slate-300">v{skill.current_version ?? 1}</span>
                    </div>
                  </div>

                  {skill.description && <p className="text-xs text-slate-400">{skill.description}</p>}

                  {skill.file_path && (
                    <div className="text-[11px] text-slate-500 truncate" title={skill.file_path}>
                      SKILL.md: {skill.file_path} {skill.file_exists ? '✓' : '(missing)'}
                    </div>
                  )}

                  {skill.required_permissions && skill.required_permissions.length > 0 && (
                    <div className="text-[11px] text-slate-400 flex items-center gap-1 flex-wrap">
                      <Shield size={11} className="text-amber-400 shrink-0" />
                      {skill.required_permissions.join(' · ')}
                    </div>
                  )}

                  <div className="flex items-center gap-3 text-[11px] text-slate-500">
                    <span className="text-emerald-400 flex items-center gap-1"><CheckCircle size={11} /> {skill.success_count} ok</span>
                    <span className="text-red-400 flex items-center gap-1"><AlertCircle size={11} /> {skill.failure_count} err</span>
                    {skill.last_executed_at && <span>Last: {new Date(skill.last_executed_at).toLocaleString()}</span>}
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5 pt-2 border-t border-white/10">
                  <button
                    onClick={() => handleExecuteSkill(skill, false)}
                    disabled={skill.status !== 'active'}
                    className="text-xs px-2.5 py-1 rounded bg-indigo-500/20 hover:bg-indigo-500/30 disabled:opacity-40 text-indigo-200 flex items-center gap-1"
                  >
                    <Play size={11} /> Run
                  </button>
                  <button
                    onClick={() => handleExecuteSkill(skill, true)}
                    disabled={skill.status !== 'active'}
                    className="text-xs px-2.5 py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 disabled:opacity-40 text-emerald-200 flex items-center gap-1"
                    title="Execute SKILL.md directly through a Hermes CLI session"
                  >
                    <Sparkles size={11} /> Run via Hermes
                  </button>
                  <button
                    onClick={() => handleToggleStatus(skill)}
                    className="text-xs px-2.5 py-1 rounded border border-white/10 hover:bg-white/5 text-slate-300"
                  >
                    {skill.status === 'active' ? 'Disable' : 'Enable'}
                  </button>
                  <button
                    onClick={() => {
                      setFormName(skill.name); setFormDescription(skill.description || '')
                      setFormCode(skill.content || ''); setFormOrigin(skill.origin)
                      setEditingSkill(skill); setShowModal(true)
                    }}
                    className="text-xs px-2.5 py-1 rounded border border-white/10 hover:bg-white/5 text-slate-300 flex items-center gap-1"
                  >
                    <Edit size={11} /> Edit
                  </button>
                  <button
                    onClick={() => openVersions(skill)}
                    className="text-xs px-2.5 py-1 rounded border border-white/10 hover:bg-white/5 text-slate-300 flex items-center gap-1"
                  >
                    <History size={11} /> Versions ({skill.version_count ?? 1})
                  </button>
                  <button
                    onClick={() => handleDeleteSkill(skill)}
                    className="text-xs px-2 py-1 rounded text-red-300 hover:bg-red-500/10 ml-auto"
                    title="Delete skill"
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Create / Edit SKILL.md Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70">
          <div className="w-full max-w-2xl rounded-xl border border-white/15 bg-[#0d1220] p-5 space-y-3 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-sm">{editingSkill ? `Edit Skill: ${editingSkill.name}` : 'Create Hermes SKILL.md'}</h3>
              <button onClick={() => setShowModal(false)} className="text-slate-400 hover:text-white"><X size={18} /></button>
            </div>
            <input value={formName} onChange={e => setFormName(e.target.value)} disabled={!!editingSkill}
              placeholder="skill-slug-name"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none disabled:opacity-50" />
            <input value={formDescription} onChange={e => setFormDescription(e.target.value)}
              placeholder="Description"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none" />
            <textarea rows={12} value={formCode} onChange={e => setFormCode(e.target.value)}
              className="w-full rounded-lg bg-black/40 border border-white/10 p-3 text-xs font-mono outline-none focus:border-indigo-400" />
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowModal(false)} className="text-xs px-3 py-1.5 rounded border border-white/10 text-slate-300">Cancel</button>
              <button onClick={handleSaveSkill} className="text-xs px-4 py-1.5 rounded bg-indigo-500 hover:bg-indigo-400 text-white">
                {editingSkill ? 'Save New Version' : 'Create Skill'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Version History & Rollback Modal */}
      {historySkill && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70">
          <div className="w-full max-w-2xl rounded-xl border border-white/15 bg-[#0d1220] p-5 space-y-3 max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-sm">Version History — {historySkill.name}</h3>
              <button onClick={() => setHistorySkill(null)} className="text-slate-400 hover:text-white"><X size={18} /></button>
            </div>
            <div className="space-y-3">
              {versions.map(v => (
                <div key={v.id} className="rounded-lg border border-white/10 p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-indigo-300">v{v.version} — {v.changelog || 'snapshot'}</span>
                    <button onClick={() => handleRollback(historySkill.id, v.version)}
                      className="text-xs px-2.5 py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 flex items-center gap-1">
                      <RotateCcw size={11} /> Rollback to v{v.version}
                    </button>
                  </div>
                  <pre className="text-[11px] text-slate-300 max-h-36 overflow-y-auto bg-black/30 rounded p-2 font-mono">{v.content}</pre>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Governed Skill Candidates Modal */}
      {showCandidates && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70">
          <div className="w-full max-w-2xl rounded-xl border border-white/15 bg-[#0d1220] p-5 space-y-3 max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-sm">Governed Skill Candidates (Pending Human Review)</h3>
              <button onClick={() => setShowCandidates(false)} className="text-slate-400 hover:text-white"><X size={18} /></button>
            </div>
            {candidates.length === 0 ? (
              <p className="text-xs text-slate-500">No pending candidates. Run a skill or click “Propose from Outcomes” first.</p>
            ) : (
              <div className="space-y-3">
                {candidates.map(c => (
                  <div key={c.id} className="rounded-lg border border-white/10 p-3 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-semibold text-sm text-slate-100">{c.name}</div>
                        <div className="text-xs text-slate-400">{c.description} · from: {c.source_task}</div>
                      </div>
                      <div className="flex gap-1.5 shrink-0">
                        <button onClick={() => handleReviewCandidate(c.id, 'approve')}
                          className="text-xs px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200">
                          Approve & Activate
                        </button>
                        <button onClick={() => handleReviewCandidate(c.id, 'reject')}
                          className="text-xs px-2.5 py-1 rounded bg-red-500/15 hover:bg-red-500/25 text-red-300">
                          Reject
                        </button>
                      </div>
                    </div>
                    <pre className="text-[11px] text-slate-300 max-h-40 overflow-y-auto bg-black/30 rounded p-2 font-mono">{c.content}</pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
