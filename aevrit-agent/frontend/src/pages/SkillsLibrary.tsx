/** Skills Library — real Hermes SKILL.md registry, execution, versioning, rollback & governed learning. */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  LoadingState,
  PageHeader,
  Panel,
  StatusBadge,
  inputClass,
} from '../components/ui'
import {
  AlertCircle,
  BookOpen,
  Brain,
  CheckCircle,
  Edit,
  History,
  Play,
  Plus,
  RotateCcw,
  Shield,
  Sparkles,
  Trash2,
  X,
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

  // Phase 16: Evaluation metrics & optimization modal
  const [metricsSkill, setMetricsSkill] = useState<Skill | null>(null)
  const [metricsData, setMetricsData] = useState<{
    overall: {
      runs: number
      success_rate: number
      avg_duration_ms: number
      avg_tokens: number
      avg_tool_calls: number
      total_repeated_errors: number
      total_user_corrections: number
    }
    by_version: Record<
      string,
      {
        runs: number
        success_rate: number
        avg_duration_ms: number
        avg_tokens: number
        avg_tool_calls: number
      }
    >
  } | null>(null)
  const [optNote, setOptNote] = useState('')

  const openMetrics = async (skill: Skill) => {
    setMetricsSkill(skill)
    setErr(null)
    try {
      const res = await api.get<typeof metricsData>(`/skills/${skill.id}/metrics`)
      setMetricsData(res)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const proposeOptimization = async () => {
    if (!metricsSkill || !optNote.trim()) return
    setErr(null)
    setNotice(null)
    try {
      await api.post(`/skills/${metricsSkill.id}/optimize`, { improvement_note: optNote.trim() })
      setOptNote('')
      setNotice('Proposed optimization staged as a governance-validated candidate for review.')
      await loadCandidates()
      setMetricsSkill(null)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const loadSkills = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ skills: Skill[] }>('/skills')
      setSkills(res.skills || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadCandidates = useCallback(async () => {
    try {
      const res = await api.get<{ candidates: SkillCandidate[] }>('/skills/candidates?status=pending')
      setCandidates(res.candidates || [])
    } catch {
      /* ignore */
    }
  }, [])

  useEffect(() => {
    void loadSkills()
    void loadCandidates()
  }, [loadSkills, loadCandidates])

  useEffect(() => {
    if (!showModal && !historySkill && !showCandidates) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setShowModal(false)
        setHistorySkill(null)
        setShowCandidates(false)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [showModal, historySkill, showCandidates])

  const handleSaveSkill = async () => {
    if (!formName.trim() || !formCode.trim()) {
      setErr('Name and SKILL.md content are required')
      return
    }
    setErr(null)
    setNotice(null)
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
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleToggleStatus = async (skill: Skill) => {
    const newStatus = skill.status === 'active' ? 'disabled' : 'active'
    setErr(null)
    try {
      await api.patch(`/skills/${skill.id}`, { status: newStatus })
      setNotice(`Skill '${skill.name}' is now ${newStatus}.`)
      await loadSkills()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleExecuteSkill = async (skill: Skill, useHermes = false) => {
    setErr(null)
    setNotice(null)
    setExecOutput(null)
    setExecMode(null)
    try {
      const res = await api.post<{
        ok: boolean
        skill: string
        execution_mode?: string
        result: unknown
      }>(`/skills/${skill.id}/execute`, { use_hermes: useHermes })
      const mode = res.execution_mode || 'predefined_handler'
      setExecMode(mode)
      setNotice(`Skill '${skill.name}' completed (${mode}).`)
      setExecOutput(JSON.stringify(res.result, null, 2))
      await loadSkills()
      await loadCandidates()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleDeleteSkill = async (skill: Skill) => {
    setErr(null)
    setNotice(null)
    try {
      await api.del(`/skills/${skill.id}`)
      setNotice(`Deleted '${skill.name}' from SQLite and .hermes/skills/.`)
      await loadSkills()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const openVersions = async (skill: Skill) => {
    setHistorySkill(skill)
    try {
      const res = await api.get<{ versions: SkillVersion[] }>(`/skills/${skill.id}/versions`)
      setVersions(res.versions || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleRollback = async (skillId: number, version: number) => {
    setErr(null)
    try {
      await api.post(`/skills/${skillId}/rollback`, { version })
      setNotice(`Rolled back skill to v${version}.`)
      setHistorySkill(null)
      await loadSkills()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleExtractFromOutcomes = async () => {
    setExtractLoading(true)
    setErr(null)
    try {
      const data = await api.post<{ candidates: SkillCandidate[] }>('/skills/candidates')
      setCandidates(data.candidates || [])
      setShowCandidates(true)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setExtractLoading(false)
    }
  }

  const handleReviewCandidate = async (id: number, decision: 'approve' | 'reject') => {
    setErr(null)
    setNotice(null)
    try {
      await api.post(`/skills/candidates/${id}/review`, { decision })
      setNotice(
        decision === 'approve'
          ? 'Approved & activated learned skill.'
          : 'Rejected skill candidate.'
      )
      await loadCandidates()
      await loadSkills()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const originTone: Record<string, 'accent' | 'ok' | 'cool'> = {
    authored: 'accent',
    learned: 'ok',
    bundled: 'cool',
  }

  const statusTone: Record<string, 'ok' | 'warn' | 'neutral'> = {
    active: 'ok',
    quarantined: 'warn',
    disabled: 'neutral',
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Skills Library"
        subtitle="Hermes-native SKILL.md registry in .hermes/skills/ — versioned, permission-checked, and governed by human review."
        actions={
          <>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                setFormName('')
                setFormDescription('')
                setFormCode(DEFAULT_SKILL_TEMPLATE)
                setFormOrigin('authored')
                setEditingSkill(null)
                setShowModal(true)
              }}
            >
              <Plus size={14} /> New Skill
            </Button>
            <Button
              variant="success"
              size="sm"
              onClick={() => void handleExtractFromOutcomes()}
              loading={extractLoading}
            >
              <Sparkles size={14} /> Propose from Outcomes
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setShowCandidates(true)}>
              <BookOpen size={14} /> Candidates ({candidates.length})
            </Button>
          </>
        }
      />

      {err && (
        <Banner tone="error" onDismiss={() => setErr(null)}>
          {err}
        </Banner>
      )}
      {notice && (
        <Banner tone="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      )}

      {execOutput && (
        <Panel elevated className="p-4 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-sky-300">
              Latest Skill Output — Mode:{' '}
              <StatusBadge tone="accent" className="ml-1 font-mono-tech">
                {execMode || 'unknown'}
              </StatusBadge>
            </span>
            <Button variant="ghost" size="sm" onClick={() => setExecOutput(null)}>
              Dismiss
            </Button>
          </div>
          <pre className="max-h-56 overflow-y-auto rounded-lg bg-[#0b1019] p-3 font-mono-tech text-xs text-slate-200">
            {execOutput}
          </pre>
        </Panel>
      )}

      {/* Skills Grid */}
      {loading && skills.length === 0 ? (
        <LoadingState label="Loading Hermes skills…" />
      ) : skills.length === 0 ? (
        <EmptyState
          icon={<Brain size={28} />}
          title="No skills installed yet"
          description="Create a SKILL.md skill or propose candidates from completed task outcomes."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {skills.map((skill) => (
            <Panel key={skill.id} className="flex flex-col justify-between gap-3 p-4">
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <Brain size={15} className="shrink-0 text-sky-400" />
                    <h2 className="truncate text-sm font-semibold text-slate-100">{skill.name}</h2>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <StatusBadge tone={originTone[skill.origin] || 'neutral'}>
                      {skill.origin}
                    </StatusBadge>
                    <StatusBadge tone={statusTone[skill.status] || 'neutral'} dot>
                      {skill.status}
                    </StatusBadge>
                    <StatusBadge tone="neutral" className="font-mono-tech">
                      v{skill.current_version ?? 1}
                    </StatusBadge>
                  </div>
                </div>

                {skill.description && (
                  <p className="text-xs leading-relaxed text-slate-400">{skill.description}</p>
                )}

                {skill.file_path && (
                  <div
                    className="truncate font-mono-tech text-[11px] text-slate-500"
                    title={skill.file_path}
                  >
                    {skill.file_path} {skill.file_exists ? '· loaded' : '· missing'}
                  </div>
                )}

                {skill.required_permissions && skill.required_permissions.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400">
                    <Shield size={11} className="shrink-0 text-amber-400" />
                    <span>{skill.required_permissions.join(' · ')}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500 tabular-nums">
                  <span className="inline-flex items-center gap-1 text-emerald-400">
                    <CheckCircle size={11} /> {skill.success_count} ok
                  </span>
                  <span className="inline-flex items-center gap-1 text-rose-400">
                    <AlertCircle size={11} /> {skill.failure_count} err
                  </span>
                  {skill.last_executed_at && (
                    <span>Last: {new Date(skill.last_executed_at).toLocaleString()}</span>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-400/10 pt-3">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleExecuteSkill(skill, false)}
                  disabled={skill.status !== 'active'}
                >
                  <Play size={11} /> Run Handler
                </Button>
                <Button
                  variant="success"
                  size="sm"
                  onClick={() => void handleExecuteSkill(skill, true)}
                  disabled={skill.status !== 'active'}
                  title="Execute SKILL.md directly through a Hermes CLI session"
                >
                  <Sparkles size={11} /> Run via Hermes
                </Button>
                <Button variant="ghost" size="sm" onClick={() => void handleToggleStatus(skill)}>
                  {skill.status === 'active' ? 'Disable' : 'Enable'}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setFormName(skill.name)
                    setFormDescription(skill.description || '')
                    setFormCode(skill.content || '')
                    setFormOrigin(skill.origin)
                    setEditingSkill(skill)
                    setShowModal(true)
                  }}
                >
                  <Edit size={11} /> Edit
                </Button>
                <Button variant="ghost" size="sm" onClick={() => void openVersions(skill)}>
                  <History size={11} /> v{skill.version_count ?? 1}
                </Button>
                <Button variant="ghost" size="sm" onClick={() => void openMetrics(skill)}>
                  Metrics
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => void handleDeleteSkill(skill)}
                  className="ml-auto"
                  aria-label={`Delete skill ${skill.name}`}
                >
                  <Trash2 size={12} />
                </Button>
              </div>
            </Panel>
          ))}
        </div>
      )}

      {/* Phase 16: Skill Evaluation Metrics & Optimization Modal */}
      {metricsSkill && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
          onClick={() => setMetricsSkill(null)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="max-h-[90vh] w-full max-w-xl space-y-4 overflow-y-auto rounded-xl border border-slate-400/20 bg-[#101622] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">
                Evaluation Metrics: {metricsSkill.name}
              </h3>
              <button
                type="button"
                onClick={() => setMetricsSkill(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-400/10 hover:text-slate-100"
                aria-label="Close metrics modal"
              >
                <X size={18} />
              </button>
            </div>
            {metricsData ? (
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-3 gap-2 font-mono">
                  <div className="p-2.5 rounded border border-slate-200/10 bg-[#090D13]">
                    <div className="text-slate-400">Runs</div>
                    <div className="text-sm text-slate-100">{metricsData.overall.runs}</div>
                  </div>
                  <div className="p-2.5 rounded border border-slate-200/10 bg-[#090D13]">
                    <div className="text-slate-400">Success Rate</div>
                    <div className="text-sm text-[#71DFFF]">
                      {(metricsData.overall.success_rate * 100).toFixed(0)}%
                    </div>
                  </div>
                  <div className="p-2.5 rounded border border-slate-200/10 bg-[#090D13]">
                    <div className="text-slate-400">Avg Duration</div>
                    <div className="text-sm text-slate-100">{metricsData.overall.avg_duration_ms} ms</div>
                  </div>
                </div>
                <div className="text-[11px] font-mono text-slate-400">
                  Avg tokens: {metricsData.overall.avg_tokens} • Avg tool calls: {metricsData.overall.avg_tool_calls} • Repeated errors: {metricsData.overall.total_repeated_errors}
                </div>
              </div>
            ) : (
              <div className="text-xs font-mono text-slate-400">Loading evaluation metrics...</div>
            )}
            <div className="space-y-2 border-t border-slate-200/10 pt-3">
              <div className="text-xs font-medium text-slate-200">Propose Governed Optimization</div>
              <input
                value={optNote}
                onChange={(e) => setOptNote(e.target.value)}
                placeholder="Describe procedural optimization (never modifies model weights)..."
                className={inputClass}
              />
              <Button size="sm" onClick={() => void proposeOptimization()} disabled={!optNote.trim()}>
                Stage Candidate for Review
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Create / Edit SKILL.md Modal */}
      {showModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
          onClick={() => setShowModal(false)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="max-h-[90vh] w-full max-w-2xl space-y-3 overflow-y-auto rounded-xl border border-slate-400/20 bg-[#101622] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">
                {editingSkill ? `Edit Skill: ${editingSkill.name}` : 'Create Hermes SKILL.md'}
              </h3>
              <button
                type="button"
                onClick={() => setShowModal(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-400/10 hover:text-slate-100"
                aria-label="Close modal"
              >
                <X size={18} />
              </button>
            </div>
            <input
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              disabled={!!editingSkill}
              placeholder="skill-slug-name"
              aria-label="Skill name"
              className={inputClass}
            />
            <input
              value={formDescription}
              onChange={(e) => setFormDescription(e.target.value)}
              placeholder="Description"
              aria-label="Skill description"
              className={inputClass}
            />
            <textarea
              rows={12}
              value={formCode}
              onChange={(e) => setFormCode(e.target.value)}
              aria-label="SKILL.md content"
              className={`${inputClass} font-mono-tech text-xs`}
            />
            <div className="flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => setShowModal(false)}>
                Cancel
              </Button>
              <Button variant="primary" size="sm" onClick={() => void handleSaveSkill()}>
                {editingSkill ? 'Save New Version' : 'Create Skill'}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Version History & Rollback Modal */}
      {historySkill && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
          onClick={() => setHistorySkill(null)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="max-h-[85vh] w-full max-w-2xl space-y-3 overflow-y-auto rounded-xl border border-slate-400/20 bg-[#101622] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">
                Version History — {historySkill.name}
              </h3>
              <button
                type="button"
                onClick={() => setHistorySkill(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-400/10 hover:text-slate-100"
                aria-label="Close version history"
              >
                <X size={18} />
              </button>
            </div>
            <div className="space-y-3">
              {versions.map((v) => (
                <div
                  key={v.id}
                  className="space-y-2 rounded-lg border border-slate-400/10 bg-[#0b1019] p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-tech text-xs font-semibold text-sky-300">
                      v{v.version} — {v.changelog || 'snapshot'}
                    </span>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void handleRollback(historySkill.id, v.version)}
                    >
                      <RotateCcw size={11} /> Rollback to v{v.version}
                    </Button>
                  </div>
                  <pre className="max-h-36 overflow-y-auto rounded bg-[#070a10] p-2 font-mono-tech text-[11px] text-slate-300">
                    {v.content}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Governed Skill Candidates Modal */}
      {showCandidates && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
          onClick={() => setShowCandidates(false)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="max-h-[85vh] w-full max-w-2xl space-y-3 overflow-y-auto rounded-xl border border-slate-400/20 bg-[#101622] p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">
                Governed Skill Candidates (Pending Human Review)
              </h3>
              <button
                type="button"
                onClick={() => setShowCandidates(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-400/10 hover:text-slate-100"
                aria-label="Close candidates modal"
              >
                <X size={18} />
              </button>
            </div>
            {candidates.length === 0 ? (
              <p className="text-xs text-slate-400">
                No pending candidates. Run a skill or click &ldquo;Propose from Outcomes&rdquo; first.
              </p>
            ) : (
              <div className="space-y-3">
                {candidates.map((c) => (
                  <div
                    key={c.id}
                    className="space-y-2 rounded-lg border border-slate-400/10 bg-[#0b1019] p-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-sm font-semibold text-slate-100">{c.name}</div>
                        <div className="text-xs text-slate-400">
                          {c.description} · from: {c.source_task}
                        </div>
                      </div>
                      <div className="flex shrink-0 gap-1.5">
                        <Button
                          variant="success"
                          size="sm"
                          onClick={() => void handleReviewCandidate(c.id, 'approve')}
                        >
                          Approve & Activate
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          onClick={() => void handleReviewCandidate(c.id, 'reject')}
                        >
                          Reject
                        </Button>
                      </div>
                    </div>
                    <pre className="max-h-40 overflow-y-auto rounded bg-[#070a10] p-2 font-mono-tech text-[11px] text-slate-300">
                      {c.content}
                    </pre>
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
