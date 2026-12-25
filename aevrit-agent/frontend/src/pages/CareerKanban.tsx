/** Career Pipeline — stage-based application board with feedback loop. */
import { useCallback, useEffect, useState } from 'react'
import { api, type JobApplicationRunData, type JobDiscoverResult, type JobScoreStageResult, type JobTrackGmailResult } from '../lib/api'
import {
  Banner,
  Button,
  LoadingState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  inputClass,
} from '../components/ui'
import {
  AlertCircle,
  Award,
  Brain,
  Briefcase,
  CheckCircle,
  Clock,
  Flag,
  RefreshCw,
  Send,
  Star,
  Target,
  X,
} from 'lucide-react'

type AppStatus =
  | 'discovered'
  | 'shortlisted'
  | 'interested'
  | 'preparing_application'
  | 'ready_for_review'
  | 'applied'
  | 'interview_scheduled'
  | 'assessment_pending'
  | 'offer_received'
  | 'rejected'
  | 'withdrawn'
  | 'archived'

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
  'discovered',
  'shortlisted',
  'interested',
  'preparing_application',
  'ready_for_review',
  'applied',
  'interview_scheduled',
  'assessment_pending',
  'offer_received',
  'rejected',
  'withdrawn',
  'archived',
]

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
  const [runsByOpp, setRunsByOpp] = useState<Record<number, JobApplicationRunData>>({})
  const [notice, setNotice] = useState<string | null>(null)
  const [actionBusy, setActionBusy] = useState<string>('')

  const loadRuns = useCallback(async () => {
    try {
      const res = await api.get<{ runs: JobApplicationRunData[] }>('/job-hunter/runs?limit=100')
      const map: Record<number, JobApplicationRunData> = {}
      for (const r of res.runs || []) {
        if (r.opportunity_id && !map[r.opportunity_id]) {
          map[r.opportunity_id] = r
        }
      }
      setRunsByOpp(map)
    } catch {
      /* ignore */
    }
  }, [])

  const loadBoard = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<KanbanBoard>('/career/kanban')
      setBoard(res)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadWeights = useCallback(async () => {
    try {
      const res = await api.get<{ weights: RankingWeights }>('/career/ranking/weights')
      setWeights(res.weights)
    } catch {
      /* ignore */
    }
  }, [])

  const updateApplicationStatus = useCallback(
    async (appId: number, newStatus: AppStatus, notes?: string, follow_up_at?: string) => {
      try {
        await api.post('/career/applications', {
          opportunity_id: appId,
          status: newStatus,
          notes,
          follow_up_at,
        })
        await loadBoard()
      } catch (e) {
        setErr(e instanceof Error ? e.message : String(e))
      }
    },
    [loadBoard]
  )

  const submitFeedback = useCallback(
    async (targetId: number, feedback: string, detail?: string) => {
      try {
        await api.post('/career/feedback', {
          target_type: 'opportunity',
          target_id: targetId,
          feedback,
          detail,
        })
        await loadBoard()
        await loadWeights()
      } catch (e) {
        setErr(e instanceof Error ? e.message : String(e))
      }
    },
    [loadBoard, loadWeights]
  )

  const moveToColumn = (app: ApplicationItem, newStatus: AppStatus) => {
    void updateApplicationStatus(app.opportunity.id, newStatus)
  }

  const handleQuickFeedback = (app: ApplicationItem, feedback: string) => {
    if (feedback === 'shortlisted') {
      moveToColumn(app, 'shortlisted')
    } else if (feedback === 'rejected') {
      moveToColumn(app, 'rejected')
    }
    void submitFeedback(app.opportunity.id, feedback)
  }

  useEffect(() => {
    void loadBoard()
    void loadWeights()
    void loadRuns()
  }, [loadBoard, loadWeights, loadRuns])

  useEffect(() => {
    if (!opportunityDetail) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpportunityDetail(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [opportunityDetail])

  return (
    <div className="flex h-[calc(100vh-5.5rem)] flex-col gap-4 lg:h-[calc(100vh-4rem)]">
      <PageHeader
        title="Career Pipeline"
        subtitle="Inspect applications by stage, update status, and record feedback to tune ranking weights."
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              loading={actionBusy === 'discover'}
              disabled={actionBusy !== ''}
              onClick={async () => {
                setActionBusy('discover')
                setErr(null)
                try {
                  const r = await api.post<JobDiscoverResult>('/job-hunter/discover', {})
                  setNotice(`ATS discover: ${r.stored} saved, ${r.duplicates_skipped} duplicates skipped.`)
                  await loadBoard()
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                } finally {
                  setActionBusy('')
                }
              }}
            >
              <Target size={14} /> Discover ATS
            </Button>
            <Button
              variant="primary"
              size="sm"
              loading={actionBusy === 'score'}
              disabled={actionBusy !== ''}
              onClick={async () => {
                setActionBusy('score')
                setErr(null)
                try {
                  const r = await api.post<JobScoreStageResult>('/job-hunter/score-and-stage', { limit: 10 })
                  setNotice(`Staged ${r.staged_count} approval(s) (threshold ${r.threshold}).`)
                  await loadBoard()
                  await loadRuns()
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                } finally {
                  setActionBusy('')
                }
              }}
            >
              <Star size={14} /> Score &amp; Stage
            </Button>
            <Button
              variant="secondary"
              size="sm"
              loading={actionBusy === 'gmail'}
              disabled={actionBusy !== ''}
              onClick={async () => {
                setActionBusy('gmail')
                setErr(null)
                try {
                  const r = await api.post<JobTrackGmailResult>('/job-hunter/track-gmail', { max_results: 20 })
                  setNotice(`Gmail tracker: ${r.updated} updated, ${r.skipped_duplicates} duplicates skipped.`)
                  await loadBoard()
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                } finally {
                  setActionBusy('')
                }
              }}
            >
              <Send size={14} /> Track Gmail
            </Button>
            <Button
              variant={showWeights ? 'primary' : 'secondary'}
              size="sm"
              onClick={() => setShowWeights((v) => !v)}
            >
              <Brain size={14} /> Ranking Weights
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                void loadBoard()
                void loadWeights()
                void loadRuns()
              }}
              loading={loading}
            >
              <RefreshCw size={14} /> Refresh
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

      {showWeights && weights && (
        <Panel>
          <PanelHeader
            title="Effective Ranking Weights"
            actions={
              <Button
                variant="ghost"
                size="sm"
                onClick={async () => {
                  await api.post('/career/ranking/weights/reset')
                  await loadWeights()
                }}
              >
                Reset to defaults
              </Button>
            }
          />
          <div className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-3 lg:grid-cols-6">
            {Object.entries(weights).map(([key, value]) => (
              <div key={key} className="rounded-lg border border-slate-400/10 bg-[#0b1019] p-3">
                <div className="mb-1.5 text-xs capitalize text-slate-400">
                  {key.replace(/_/g, ' ')}
                </div>
                <div className="flex items-center gap-2">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className="h-full bg-sky-400"
                      style={{ width: `${Math.min(100, value * 100)}%` }}
                    />
                  </div>
                  <span className="w-10 text-right font-mono-tech text-xs text-sky-300 tabular-nums">
                    {Math.round(value * 100)}%
                  </span>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {/* Kanban Board */}
      <div className="aevrit-panel flex-1 overflow-hidden">
        {loading && Object.keys(board).length === 0 ? (
          <LoadingState label="Loading application pipeline…" />
        ) : (
          <div className="flex h-full gap-3.5 overflow-x-auto p-4">
            {STATUS_ORDER.map((status) => {
              const items = board[status] || []
              return (
                <div
                  key={status}
                  className="flex w-76 shrink-0 flex-col rounded-xl border border-slate-400/10 bg-[#0b1019]"
                >
                  <div className="flex items-center justify-between border-b border-slate-400/10 px-3.5 py-2.5">
                    <span className="text-xs font-semibold text-slate-200">
                      {STATUS_LABELS[status]}
                    </span>
                    <StatusBadge tone="neutral" className="font-mono-tech tabular-nums">
                      {items.length}
                    </StatusBadge>
                  </div>

                  <div className="flex-1 space-y-2.5 overflow-y-auto p-2.5">
                    {items.length === 0 && (
                      <div className="py-8 text-center text-xs text-slate-500">
                        No applications in {STATUS_LABELS[status]}
                      </div>
                    )}
                    {items.map((app) => (
                      <div
                        key={app.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => setOpportunityDetail(app)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault()
                            setOpportunityDetail(app)
                          }
                        }}
                        className="rounded-lg border border-slate-400/10 bg-[#101622] p-3 transition-colors hover:border-slate-400/25 cursor-pointer"
                      >
                        <h4 className="truncate text-sm font-medium text-slate-100">
                          {app.opportunity.title}
                        </h4>
                        <p className="mt-0.5 truncate text-xs text-slate-400">
                          {app.opportunity.company || 'Unknown company'}
                        </p>
                        {app.opportunity.location && (
                          <p className="mt-1 flex items-center gap-1 text-xs text-slate-500">
                            <Briefcase size={11} /> {app.opportunity.location}
                          </p>
                        )}
                        {app.opportunity.deadline && (
                          <p className="mt-1 flex items-center gap-1 text-xs text-amber-300">
                            <Clock size={11} /> Due{' '}
                            {new Date(app.opportunity.deadline).toLocaleDateString()}
                          </p>
                        )}
                        <div className="mt-2 flex flex-wrap gap-1">
                          {app.opportunity.source && (
                            <StatusBadge tone="cool" className="font-mono-tech uppercase text-[10px]">
                              {app.opportunity.source}
                            </StatusBadge>
                          )}
                          {app.opportunity.score && (
                            <StatusBadge tone="accent" className="font-mono-tech tabular-nums">
                              Fit {Math.round(app.opportunity.score.total > 1 ? app.opportunity.score.total : app.opportunity.score.total * 100)}%
                            </StatusBadge>
                          )}
                          {runsByOpp[app.opportunity.id]?.dry_run && (
                            <StatusBadge tone="neutral" className="font-mono-tech text-[10px]">
                              DRY_RUN
                            </StatusBadge>
                          )}
                          {runsByOpp[app.opportunity.id]?.status === 'needs_human_handoff' && (
                            <StatusBadge tone="warn" className="font-mono-tech text-[10px]">
                              handoff
                            </StatusBadge>
                          )}
                        </div>

                        <div
                          className="mt-2.5 flex flex-wrap gap-1 border-t border-slate-400/10 pt-2"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <Button
                            variant="success"
                            size="sm"
                            onClick={() => handleQuickFeedback(app, 'interested')}
                          >
                            <CheckCircle size={11} /> Interested
                          </Button>
                          {app.status !== 'shortlisted' && (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => handleQuickFeedback(app, 'shortlisted')}
                            >
                              <Star size={11} /> Shortlist
                            </Button>
                          )}
                          {app.status !== 'rejected' && (
                            <Button
                              variant="danger"
                              size="sm"
                              onClick={() => handleQuickFeedback(app, 'rejected')}
                            >
                              <Flag size={11} /> Reject
                            </Button>
                          )}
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
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs"
          onClick={() => setOpportunityDetail(null)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-slate-400/20 bg-[#101622] shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-slate-400/10 px-5 py-3.5">
              <h3 className="text-sm font-semibold text-slate-100">Opportunity Details</h3>
              <button
                type="button"
                onClick={() => setOpportunityDetail(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-400/10 hover:text-slate-100"
                aria-label="Close detail modal"
              >
                <X size={18} />
              </button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto p-5">
              <div>
                <h4 className="text-lg font-semibold text-slate-100">
                  {opportunityDetail.opportunity.title}
                </h4>
                <p className="text-sm text-slate-400">
                  {opportunityDetail.opportunity.company || 'Unknown company'}
                </p>
              </div>

              <div className="grid gap-2 text-sm sm:grid-cols-2">
                {opportunityDetail.opportunity.location && (
                  <div className="flex items-center gap-2 text-slate-300">
                    <Briefcase size={14} className="text-slate-500" />
                    {opportunityDetail.opportunity.location}
                  </div>
                )}
                {opportunityDetail.opportunity.deadline && (
                  <div className="flex items-center gap-2 text-amber-300">
                    <Clock size={14} /> Deadline:{' '}
                    {new Date(opportunityDetail.opportunity.deadline).toLocaleDateString()}
                  </div>
                )}
                <div className="flex items-center gap-2 text-slate-300">
                  <Target size={14} className="text-slate-500" /> Source:{' '}
                  {opportunityDetail.opportunity.source}
                </div>
                <div className="flex items-center gap-2 text-slate-300">
                  <Flag size={14} className="text-slate-500" /> Stage:{' '}
                  {STATUS_LABELS[opportunityDetail.status as AppStatus] || opportunityDetail.status}
                </div>
              </div>

              {opportunityDetail.opportunity.application_url && (
                <a
                  href={opportunityDetail.opportunity.application_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-2 rounded-lg border border-sky-400/30 bg-sky-500/15 px-3 py-1.5 text-sm text-sky-300 hover:bg-sky-500/25"
                >
                  <Send size={14} /> Open Posting
                </a>
              )}

              {opportunityDetail.opportunity.description && (
                <div className="border-t border-slate-400/10 pt-4">
                  <h5 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Description
                  </h5>
                  <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-300">
                    {opportunityDetail.opportunity.description}
                  </p>
                </div>
              )}

              {opportunityDetail.opportunity.score && (
                <div className="space-y-3 border-t border-slate-400/10 pt-4">
                  <div className="flex items-center gap-2">
                    <Award size={15} className="text-amber-400" />
                    <h5 className="text-sm font-semibold text-slate-100">Ranking Breakdown</h5>
                    <StatusBadge tone="accent" className="font-mono-tech tabular-nums">
                      {Math.round(opportunityDetail.opportunity.score.total * 100)}%
                    </StatusBadge>
                  </div>
                  <div className="space-y-1.5">
                    {Object.entries(opportunityDetail.opportunity.score.components).map(
                      ([key, value]) => (
                        <div key={key} className="flex items-center gap-2 text-xs">
                          <span className="w-36 capitalize text-slate-400">
                            {key.replace(/_/g, ' ')}
                          </span>
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                            <div
                              className="h-full bg-sky-400"
                              style={{ width: `${Math.min(100, value * 100)}%` }}
                            />
                          </div>
                          <span className="w-10 text-right font-mono-tech text-slate-300 tabular-nums">
                            {Math.round(value * 100)}%
                          </span>
                        </div>
                      )
                    )}
                  </div>

                  {opportunityDetail.opportunity.score.concerns?.length > 0 && (
                    <div>
                      <p className="mb-1 flex items-center gap-1 text-xs text-rose-300">
                        <AlertCircle size={12} /> Concerns
                      </p>
                      <ul className="list-disc space-y-0.5 pl-4 text-xs text-slate-300">
                        {opportunityDetail.opportunity.score.concerns.map((c, i) => (
                          <li key={i}>{c}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              <div className="space-y-3 border-t border-slate-400/10 pt-4">
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Notes</label>
                  <textarea
                    value={opportunityDetail.notes || ''}
                    onChange={(e) =>
                      void updateApplicationStatus(
                        opportunityDetail.opportunity.id,
                        opportunityDetail.status as AppStatus,
                        e.target.value,
                        opportunityDetail.follow_up_at ?? undefined
                      )
                    }
                    className={inputClass}
                    rows={3}
                    placeholder="Add notes about this application…"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <label className="text-xs text-slate-400">Follow-up date:</label>
                  <input
                    type="date"
                    value={
                      opportunityDetail.follow_up_at
                        ? opportunityDetail.follow_up_at.split('T')[0]
                        : ''
                    }
                    onChange={(e) => {
                      const date = e.target.value ? new Date(e.target.value).toISOString() : undefined
                      void updateApplicationStatus(
                        opportunityDetail.opportunity.id,
                        opportunityDetail.status as AppStatus,
                        opportunityDetail.notes ?? undefined,
                        date
                      )
                    }}
                    className={`${inputClass} w-auto`}
                  />
                </div>
              </div>

              <div className="border-t border-slate-400/10 pt-4">
                <p className="mb-2 text-xs text-slate-400">Move to stage:</p>
                <div className="flex flex-wrap gap-1.5">
                  {STATUS_ORDER.filter((s) => s !== opportunityDetail.status).map((s) => (
                    <Button
                      key={s}
                      variant="secondary"
                      size="sm"
                      onClick={() => moveToColumn(opportunityDetail, s)}
                    >
                      {STATUS_LABELS[s]}
                    </Button>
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
