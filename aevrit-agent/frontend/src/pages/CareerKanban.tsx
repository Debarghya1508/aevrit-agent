/** Career Kanban — drag-drop application pipeline with feedback loop. */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Loader2, Briefcase, Star, X, Flag, Clock, AlertCircle, CheckCircle, Send,
  Target, Award, Brain
} from 'lucide-react'

type AppStatus = 'discovered' | 'shortlisted' | 'interested' | 'preparing_application' | 'ready_for_review' |
  'applied' | 'interview_scheduled' | 'assessment_pending' | 'offer_received' | 'rejected' | 'withdrawn' | 'archived'

const STATUS_LABELS: Record<AppStatus, string> = {
  discovered: 'Discovered',
  shortlisted: 'Shortlisted',
  interested: 'Interested',
  preparing_application: 'Preparing',
  ready_for_review: 'Ready for Review',
  applied: 'Applied',
  interview_scheduled: 'Interview',
  assessment_pending: 'Assessment',
  offer_received: 'Offer',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
  archived: 'Archived',
}

const STATUS_ORDER: AppStatus[] = [
  'discovered', 'shortlisted', 'interested', 'preparing_application', 'ready_for_review',
  'applied', 'interview_scheduled', 'assessment_pending', 'offer_received',
  'rejected', 'withdrawn', 'archived'
]

const STATUS_COLORS: Record<AppStatus, string> = {
  discovered: 'border-slate-500/30 bg-slate-500/10',
  shortlisted: 'border-indigo-500/30 bg-indigo-500/10',
  interested: 'border-blue-500/30 bg-blue-500/10',
  preparing_application: 'border-amber-500/30 bg-amber-500/10',
  ready_for_review: 'border-teal-500/30 bg-teal-500/10',
  applied: 'border-violet-500/30 bg-violet-500/10',
  interview_scheduled: 'border-cyan-500/30 bg-cyan-500/10',
  assessment_pending: 'border-orange-500/30 bg-orange-500/10',
  offer_received: 'border-emerald-500/30 bg-emerald-500/10',
  rejected: 'border-red-500/30 bg-red-500/10',
  withdrawn: 'border-slate-600/30 bg-slate-600/10',
  archived: 'border-slate-700/30 bg-slate-700/10',
}

interface Opportunity {
  id: number
  title: string
  company: string | null
  location: string | null
  deadline: string | null
  application_url: string | null
  source: string
  description: string | null
  score?: {
    total: number
    components: Record<string, number>
    matching_skills: string[]
    missing_skills: string[]
    reasons: string[]
    concerns: string[]
  }
}

interface ApplicationItem {
  id: number
  status: string
  notes: string | null
  follow_up_at: string | null
  updated_at: string | null
  opportunity: Opportunity
}

interface KanbanBoard {
  [status: string]: ApplicationItem[]
}

interface RankingWeights {
  skill_alignment: number
  interest_alignment: number
  eligibility: number
  experience_relevance: number
  location: number
  deadline_urgency: number
}

export default function CareerKanban() {
  const [board, setBoard] = useState<KanbanBoard>({})
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [weights, setWeights] = useState<RankingWeights | null>(null)
  const [showWeights, setShowWeights] = useState(false)
  const [opportunityDetail, setOpportunityDetail] = useState<ApplicationItem | null>(null)

  const loadBoard = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<KanbanBoard>('/career/kanban')
      setBoard(res)
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadWeights = useCallback(async () => {
    try {
      const res = await api.get<{ weights: RankingWeights }>('/career/ranking/weights')
      setWeights(res.weights)
    } catch { /* */ }
  }, [])

  const updateApplicationStatus = useCallback(async (appId: number, newStatus: AppStatus, notes?: string, follow_up_at?: string) => {
    try {
      await api.post('/career/applications', { opportunity_id: appId, status: newStatus, notes, follow_up_at })
      loadBoard()
    } catch (e) {
      setErr(String(e))
    }
  }, [loadBoard])

  const submitFeedback = useCallback(async (targetId: number, feedback: string, detail?: string) => {
    try {
      await api.post('/career/feedback', { target_type: 'opportunity', target_id: targetId, feedback, detail })
      loadBoard()
      loadWeights()
    } catch (e) {
      setErr(String(e))
    }
  }, [loadBoard, loadWeights])

  const moveToColumn = (app: ApplicationItem, newStatus: AppStatus) => {
    updateApplicationStatus(app.opportunity.id, newStatus)
  }

  const handleQuickFeedback = (app: ApplicationItem, feedback: string) => {
    if (feedback === 'shortlisted') {
      moveToColumn(app, 'shortlisted')
    } else if (feedback === 'rejected') {
      moveToColumn(app, 'rejected')
    }
    submitFeedback(app.opportunity.id, feedback)
  }

  const openDetail = (app: ApplicationItem) => {
    setOpportunityDetail(app)
  }

  useEffect(() => { loadBoard(); loadWeights() }, [loadBoard, loadWeights])

  const columns: { status: AppStatus; label: string }[] = STATUS_ORDER.map(s => ({
    status: s, label: STATUS_LABELS[s]
  }))

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] gap-4">
      {/* Toolbar */}
      <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
        <div>
          <h2 className="text-2xl font-semibold">Career Pipeline</h2>
          <p className="text-sm text-slate-500">Drag applications across stages · Click cards for details · Use feedback buttons to train ranking</p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => setShowWeights(!showWeights)}
            className={`rounded-lg px-3 py-2 text-sm flex items-center gap-2 ${showWeights ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200 border border-white/10'}`}>
            <Brain size={16} /> Ranking Weights
          </button>
          <button onClick={() => { loadBoard(); loadWeights() }} disabled={loading}
            className="rounded-lg px-3 py-2 text-sm text-slate-400 hover:text-slate-200 border border-white/10">
            <Loader2 size={16} className={loading ? 'animate-spin' : ''} /> Refresh
          </button>
        </div>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      {/* Weights Panel */}
      {showWeights && weights && (
        <div className="rounded-xl border border-white/10 bg-[#0d1220] p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-medium">Effective Ranking Weights</h3>
            <button onClick={async () => { await api.post('/career/ranking/weights/reset'); loadWeights() }}
              className="text-xs text-slate-400 hover:text-slate-200">Reset to defaults</button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            {Object.entries(weights).map(([key, value]) => (
              <div key={key} className="rounded-lg border border-white/10 p-3">
                <div className="text-xs text-slate-400 mb-1">{key.replace('_', ' ')}</div>
                <div className="flex items-center gap-2">
                  <div className="flex-1 h-2 bg-white/5 rounded-full overflow-hidden">
                    <div className="h-full bg-indigo-500" style={{ width: `${value * 100}%` }} />
                  </div>
                  <span className="text-sm font-mono text-indigo-300 w-12 text-right">
                    {Math.round(value * 100)}%
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Kanban Board */}
      <div className="flex-1 overflow-hidden rounded-xl border border-white/10 bg-[#0d1220]">
        {loading && Object.keys(board).length === 0 ? (
          <div className="flex items-center justify-center h-full">
            <Loader2 size={32} className="animate-spin text-indigo-400" />
          </div>
        ) : (
          <div className="flex h-full overflow-x-auto p-4 gap-4 pb-8">
            {columns.map(({ status, label }) => {
              const items = board[status] || []
              const colorClass = STATUS_COLORS[status]
              return (
                <div key={status} className={`flex-shrink-0 w-80 flex flex-col ${colorClass} rounded-xl`}>
                  {/* Column Header */}
                  <div className="flex items-center justify-between p-3 border-b border-white/10">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-sm">{label}</span>
                      <span className="text-xs px-2 py-0.5 rounded-full bg-white/10 text-slate-400">
                        {items.length}
                      </span>
                    </div>
                  </div>

                  {/* Cards */}
                  <div className="flex-1 overflow-y-auto p-2 space-y-2 min-h-[400px]">
                    {items.length === 0 && (
                      <div className="text-center text-slate-500 text-xs py-8">
                        Drop applications here
                      </div>
                    )}
                    {items.map((app) => (
                      <div
                        key={app.id}
                        onClick={() => openDetail(app)}
                        className="group cursor-pointer rounded-lg border border-white/10 p-3 hover:bg-white/5 transition-colors"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex-1 min-w-0">
                            <h4 className="font-medium text-sm text-slate-100 truncate">
                              {app.opportunity.title}
                            </h4>
                            <p className="text-xs text-slate-400 truncate mt-0.5">
                              {app.opportunity.company || 'Unknown company'}
                            </p>
                            {app.opportunity.location && (
                              <p className="text-xs text-slate-500 flex items-center gap-1 mt-0.5">
                                <Briefcase size={10} /> {app.opportunity.location}
                              </p>
                            )}
                            {app.opportunity.deadline && (
                              <p className="text-xs text-amber-400 flex items-center gap-1 mt-0.5">
                                <Clock size={10} /> Due {new Date(app.opportunity.deadline).toLocaleDateString()}
                              </p>
                            )}
                            {app.opportunity.score && (
                              <div className="mt-1.5 flex items-center gap-1">
                                <span className="text-xs px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300">
                                  Score: {Math.round(app.opportunity.score.total * 100)}%
                                </span>
                              </div>
                            )}
                          </div>
                        </div>

                        {/* Feedback Buttons */}
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <button
                            onClick={(e) => { e.stopPropagation(); handleQuickFeedback(app, 'interested') }}
                            className="text-xs px-2 py-1 rounded bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30"
                            title="Interested"
                          >
                            <CheckCircle size={12} className="inline mr-0.5" /> Interested
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); handleQuickFeedback(app, 'not_interested') }}
                            className="text-xs px-2 py-1 rounded bg-red-500/20 text-red-300 hover:bg-red-500/30"
                            title="Not Interested"
                          >
                            <X size={12} className="inline mr-0.5" /> Not interested
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); handleQuickFeedback(app, 'shortlisted') }}
                            className="text-xs px-2 py-1 rounded bg-indigo-500/20 text-indigo-300 hover:bg-indigo-500/30"
                            title="Shortlist"
                          >
                            <Star size={12} className="inline mr-0.5" /> Shortlist
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); handleQuickFeedback(app, 'rejected') }}
                            className="text-xs px-2 py-1 rounded bg-slate-600/50 text-slate-300 hover:bg-slate-600"
                            title="Reject"
                          >
                            <Flag size={12} className="inline mr-0.5" /> Reject
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Opportunity Detail Modal */}
      {opportunityDetail && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60" onClick={() => setOpportunityDetail(null)}>
          <div className="w-full max-w-3xl max-h-[90vh] rounded-xl border border-white/10 bg-[#0d1220] overflow-hidden flex flex-col" onClick={e => e.stopPropagation()}>
            <div className="flex items-center justify-between p-4 border-b border-white/10">
              <h3 className="font-medium">Opportunity Details</h3>
              <button onClick={() => setOpportunityDetail(null)} className="text-slate-400 hover:text-slate-200">
                <X size={20} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              <div className="space-y-2">
                <h4 className="text-lg font-semibold">{opportunityDetail.opportunity.title}</h4>
                <p className="text-slate-400">{opportunityDetail.opportunity.company || 'Unknown company'}</p>
              </div>

              <div className="grid gap-2 sm:grid-cols-2 text-sm">
                {opportunityDetail.opportunity.location && (
                  <div className="flex items-center gap-2 text-slate-300">
                    <Briefcase size={14} className="text-slate-500" /> {opportunityDetail.opportunity.location}
                  </div>
                )}
                {opportunityDetail.opportunity.deadline && (
                  <div className="flex items-center gap-2 text-amber-400">
                    <Clock size={14} /> Deadline: {new Date(opportunityDetail.opportunity.deadline).toLocaleDateString()}
                  </div>
                )}
                <div className="flex items-center gap-2 text-slate-300">
                  <Target size={14} className="text-slate-500" /> Source: {opportunityDetail.opportunity.source}
                </div>
                <div className="flex items-center gap-2 text-slate-300">
                  <Flag size={14} className="text-slate-500" /> Status: {STATUS_LABELS[opportunityDetail.status as AppStatus] || opportunityDetail.status}
                </div>
              </div>

              {opportunityDetail.opportunity.application_url && (
                <a href={opportunityDetail.opportunity.application_url} target="_blank" rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 hover:bg-indigo-500/30 text-sm">
                  <Send size={14} /> Apply Now
                </a>
              )}

              {opportunityDetail.opportunity.description && (
                <div className="border-t border-white/10 pt-4">
                  <h5 className="font-medium mb-2">Description</h5>
                  <p className="text-sm text-slate-300 whitespace-pre-wrap">{opportunityDetail.opportunity.description}</p>
                </div>
              )}

              {opportunityDetail.opportunity.score && (
                <div className="border-t border-white/10 pt-4">
                  <h5 className="font-medium mb-2 flex items-center gap-2">
                    <Award size={16} className="text-amber-400" /> Ranking Breakdown
                    <span className="text-xs px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300">
                      {Math.round(opportunityDetail.opportunity.score.total * 100)}%
                    </span>
                  </h5>
                  <div className="space-y-1">
                    {Object.entries(opportunityDetail.opportunity.score.components).map(([key, value]) => (
                      <div key={key} className="flex items-center gap-2 text-sm">
                        <span className="text-slate-400 w-36">{key.replace('_', ' ')}</span>
                        <div className="flex-1 h-2 bg-white/5 rounded-full overflow-hidden">
                          <div className="h-full bg-indigo-500" style={{ width: `${value * 100}%` }} />
                        </div>
                        <span className="text-xs text-slate-400 w-10 text-right">{Math.round(value * 100)}%</span>
                      </div>
                    ))}
                  </div>

                  {opportunityDetail.opportunity.score.matching_skills?.length && (
                    <div className="mt-3">
                      <p className="text-xs text-emerald-400 mb-1">Matching skills:</p>
                      <div className="flex flex-wrap gap-1">
                        {opportunityDetail.opportunity.score.matching_skills.slice(0, 8).map(s => (
                          <span key={s} className="text-xs px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300">{s}</span>
                        ))}
                      </div>
                    </div>
                  )}

                  {opportunityDetail.opportunity.score.missing_skills?.length && (
                    <div className="mt-3">
                      <p className="text-xs text-amber-400 mb-1">Missing skills:</p>
                      <div className="flex flex-wrap gap-1">
                        {opportunityDetail.opportunity.score.missing_skills.slice(0, 8).map(s => (
                          <span key={s} className="text-xs px-2 py-0.5 rounded bg-amber-500/20 text-amber-300">{s}</span>
                        ))}
                      </div>
                    </div>
                  )}

                  {opportunityDetail.opportunity.score.reasons?.length && (
                    <div className="mt-3">
                      <p className="text-xs text-slate-400 mb-1">Reasons:</p>
                      <ul className="text-sm text-slate-300 space-y-0.5 pl-4 list-disc">
                        {opportunityDetail.opportunity.score.reasons.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {opportunityDetail.opportunity.score.concerns?.length && (
                    <div className="mt-3">
                      <p className="text-xs text-red-400 mb-1 flex items-center gap-1">
                        <AlertCircle size={10} /> Concerns:
                      </p>
                      <ul className="text-sm text-slate-300 space-y-0.5 pl-4 list-disc">
                        {opportunityDetail.opportunity.score.concerns.map((c, i) => (
                          <li key={i}>{c}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              {/* Notes & Follow-up */}
              <div className="border-t border-white/10 pt-4 space-y-3">
                <div>
                  <label className="text-xs text-slate-400 mb-1 block">Notes</label>
                  <textarea
                    value={opportunityDetail.notes || ''}
                    onChange={e => updateApplicationStatus(opportunityDetail.id, opportunityDetail.status as AppStatus, e.target.value, opportunityDetail.follow_up_at ?? undefined)}
                    className="w-full rounded-lg bg-white/5 border border-white/10 p-2 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[80px]"
                    placeholder="Add notes about this application..."
                  />
                </div>
                <div className="flex items-center gap-2">
                  <label className="text-xs text-slate-400">Follow-up date:</label>
                  <input
                    type="date"
                    value={opportunityDetail.follow_up_at ? opportunityDetail.follow_up_at.split('T')[0] : ''}
                    onChange={e => {
                      const date = e.target.value ? new Date(e.target.value).toISOString() : undefined
                      const notes = opportunityDetail.notes ?? undefined
                      updateApplicationStatus(opportunityDetail.id, opportunityDetail.status as AppStatus, notes, date)
                    }}
                    className="rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-sm text-slate-100 outline-none focus:border-indigo-400"
                  />
                </div>
              </div>

              {/* Status Actions */}
              <div className="border-t border-white/10 pt-4">
                <p className="text-xs text-slate-400 mb-2">Quick status change:</p>
                <div className="flex flex-wrap gap-2">
                  {STATUS_ORDER.filter(s => s !== opportunityDetail.status).map(s => (
                    <button
                      key={s}
                      onClick={() => moveToColumn(opportunityDetail, s)}
                      className={`text-xs px-2 py-1 rounded border ${STATUS_COLORS[s as AppStatus]} hover:opacity-80`}
                    >
                      {STATUS_LABELS[s as AppStatus]}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}