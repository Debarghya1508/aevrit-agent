/** Prep Dossiers — Reply-triggered Interview & Lab-Meeting Preparation HUD (Phase 6D). */
import { useCallback, useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  dossierDownloadUrl,
  listPrepDossiers,
  stagePrepDossierCalendar,
  updatePrepDossierStatus,
  type PrepDossier,
} from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  LoadingState,
  PageHeader,
  Panel,
  PanelHeader,
  ProgressBar,
  StatusBadge,
  Tabs,
} from '../components/ui'
import { useToast } from '../components/motion'
import {
  Archive,
  BookOpen,
  CalendarPlus,
  CheckSquare,
  ChevronDown,
  Download,
  ExternalLink,
  FileText,
  HelpCircle,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
  Square,
} from 'lucide-react'

type FilterType = 'all' | 'lab_meeting' | 'job_interview'
type DossierTab = 'brief' | 'questions' | 'ask' | 'checklist'

export default function PrepDossiers({ onOpenApprovals }: { onOpenApprovals?: () => void }) {
  const { pushToast } = useToast()
  const [dossiers, setDossiers] = useState<PrepDossier[]>([])
  const [selected, setSelected] = useState<PrepDossier | null>(null)
  const [filterType, setFilterType] = useState<FilterType>('all')
  const [tab, setTab] = useState<DossierTab>('brief')
  const [loading, setLoading] = useState(false)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [checkedTasks, setCheckedTasks] = useState<Record<string, boolean>>({})
  const [openQuestionIdx, setOpenQuestionIdx] = useState<number | null>(0)

  const load = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await listPrepDossiers(
        filterType === 'all' ? undefined : { dossier_type: filterType }
      )
      const list = res.dossiers || []
      setDossiers(list)
      setSelected((prev) => {
        if (prev) {
          const found = list.find((d) => d.id === prev.id)
          if (found) return found
        }
        return list[0] || null
      })
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [filterType])

  useEffect(() => {
    void load()
  }, [load])

  const handleStageCalendar = async (d: PrepDossier) => {
    setBusyId(d.id)
    setErr(null)
    setNotice(null)
    try {
      const res = await stagePrepDossierCalendar(d.id)
      setNotice(
        res.deduplicated
          ? `Calendar prep approval already staged (${res.approval_ids.length} active).`
          : `Staged ${res.staged_count} pending Calendar prep block approval(s). Review in Approvals.`
      )
      pushToast({
        title: res.deduplicated ? 'Calendar prep already staged' : 'Calendar prep staged',
        description: `${res.staged_count} pending approval(s) queued.`,
        tone: 'success',
      })
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyId(null)
    }
  }

  const handleToggleArchive = async (d: PrepDossier) => {
    setBusyId(d.id)
    setErr(null)
    setNotice(null)
    const nextStatus = d.status === 'archived' ? 'ready' : 'archived'
    try {
      await updatePrepDossierStatus(d.id, nextStatus)
      setNotice(`Dossier #${d.id} marked as ${nextStatus}.`)
      pushToast({ title: `Dossier #${d.id} ${nextStatus}`, tone: 'info' })
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyId(null)
    }
  }

  const sc = selected?.structured_content || {}

  return (
    <div className="space-y-6 animate-slide-up">
      <PageHeader
        title="Prep Dossiers"
        subtitle="Reply-triggered interview and lab-meeting briefs grounded in verified papers, JDs, and stage-only Calendar prep blocks."
        actions={
          <Button variant="secondary" size="sm" onClick={() => void load()} loading={loading}>
            <RefreshCw size={13} /> Refresh
          </Button>
        }
      />

      {err && (
        <Banner tone="error" onDismiss={() => setErr(null)}>
          {err}
        </Banner>
      )}
      {notice && (
        <Banner tone="success" onDismiss={() => setNotice(null)}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{notice}</span>
            {onOpenApprovals && (
              <Button variant="secondary" size="sm" onClick={onOpenApprovals}>
                Open Approvals
              </Button>
            )}
          </div>
        </Banner>
      )}

      {/* Filter pills */}
      <div className="flex flex-wrap items-center gap-2">
        {(
          [
            ['all', 'All Dossiers'],
            ['lab_meeting', 'Lab Meetings'],
            ['job_interview', 'Job Interviews'],
          ] as const
        ).map(([val, label]) => (
          <Button
            key={val}
            size="sm"
            variant={filterType === val ? 'primary' : 'secondary'}
            onClick={() => setFilterType(val)}
          >
            {label}
          </Button>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left list */}
        <Panel className="lg:col-span-5">
          <PanelHeader
            title={`Dossiers (${dossiers.length})`}
            subtitle="Auto-generated on replies/interviews or triggered manually."
            icon={<FileText size={15} className="text-[var(--obs-cyan)]" />}
          />
          {loading && dossiers.length === 0 ? (
            <LoadingState label="Loading dossiers…" />
          ) : dossiers.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={<FileText size={24} className="text-[var(--obs-text-muted)]" />}
                title="No prep dossiers yet"
                description="Trigger one from Professor CRM or Career Intelligence, or let Gmail tracking auto-generate one on reply."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--obs-line-subtle)] max-h-[640px] overflow-y-auto">
              {dossiers.map((d) => {
                const active = selected?.id === d.id
                return (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => setSelected(d)}
                    className={`w-full text-left p-4 transition-colors hover:bg-[var(--obs-elevated)] cursor-pointer ${
                      active ? 'bg-[var(--obs-elevated)] border-l-2 border-[var(--obs-cyan)]' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-medium text-sm text-[var(--obs-text)]">{d.title}</div>
                      <StatusBadge tone={d.status === 'ready' ? 'ok' : 'neutral'}>{d.status}</StatusBadge>
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      <StatusBadge tone={d.dossier_type === 'lab_meeting' ? 'accent' : 'ok'}>
                        {d.dossier_type === 'lab_meeting' ? 'Lab Meeting' : 'Job Interview'}
                      </StatusBadge>
                      <StatusBadge tone="neutral">{d.grounded_sources.length} source(s)</StatusBadge>
                      {d.calendar_approval_ids.length > 0 && (
                        <StatusBadge tone="accent">
                          {d.calendar_approval_ids.length} Calendar approval(s)
                        </StatusBadge>
                      )}
                      {d.event_datetime && (
                        <StatusBadge tone="warn">Event {d.event_datetime.slice(0, 10)}</StatusBadge>
                      )}
                    </div>
                    <p className="mt-1.5 line-clamp-2 text-xs text-[var(--obs-text-muted)]">{d.summary}</p>
                  </button>
                )
              })}
            </div>
          )}
        </Panel>

        {/* Right tabbed viewer */}
        <Panel className="lg:col-span-7">
          <PanelHeader
            title={selected ? selected.title : 'Select a Prep Dossier'}
            subtitle={selected?.model_used ? `Synthesized with ${selected.model_used}` : 'Grounded briefing details'}
            icon={<BookOpen size={15} className="text-[var(--obs-cyan)]" />}
            actions={
              selected ? (
                <div className="flex flex-wrap items-center gap-2">
                  {selected.markdown_filename && (
                    <a
                      href={dossierDownloadUrl(selected.markdown_filename)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--obs-line)] bg-[var(--obs-elevated)] px-2.5 py-1.5 text-xs text-[var(--obs-text)] hover:border-[var(--obs-cyan)]/40"
                    >
                      <Download size={12} /> Download .md
                    </a>
                  )}
                  <Button
                    variant="primary"
                    size="sm"
                    loading={busyId === selected.id}
                    onClick={() => void handleStageCalendar(selected)}
                  >
                    <CalendarPlus size={12} /> Stage Calendar Prep
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={busyId === selected.id}
                    onClick={() => void handleToggleArchive(selected)}
                  >
                    {selected.status === 'archived' ? (
                      <>
                        <RotateCcw size={12} /> Restore
                      </>
                    ) : (
                      <>
                        <Archive size={12} /> Archive
                      </>
                    )}
                  </Button>
                </div>
              ) : null
            }
          />

          {!selected ? (
            <div className="p-8">
              <EmptyState
                icon={<BookOpen size={24} className="text-[var(--obs-text-muted)]" />}
                title="No dossier selected"
                description="Pick a dossier on the left to review grounded citations, likely questions, and prep checklist."
              />
            </div>
          ) : (
            <div className="p-5 space-y-4">
              {/* Scoped layoutId Tabs */}
              <Tabs
                layoutIdPrefix="prep-dossier-tabs"
                activeTab={tab}
                onChange={(id) => setTab(id as DossierTab)}
                tabs={[
                  { id: 'brief', label: 'Brief & Sources', icon: <BookOpen size={12} /> },
                  { id: 'questions', label: 'Likely Questions', icon: <HelpCircle size={12} />, count: (sc.likely_technical_questions || []).length },
                  { id: 'ask', label: 'Questions to Ask', icon: <MessageSquareText size={12} /> },
                  { id: 'checklist', label: '48h Checklist', icon: <CheckSquare size={12} />, count: (sc.prep_checklist_48h || []).length },
                ]}
              />

              {tab === 'brief' && (
                <div className="space-y-4 text-sm">
                  <div className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-4">
                    <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-[var(--obs-cyan)]">
                      Executive Brief
                    </div>
                    <p className="text-[var(--obs-text-secondary)] whitespace-pre-wrap">
                      {sc.executive_brief || selected.summary}
                    </p>
                  </div>

                  {selected.dossier_type === 'lab_meeting' &&
                    (sc.key_papers_breakdown || []).length > 0 && (
                      <div className="space-y-2">
                        <div className="text-xs font-semibold uppercase tracking-wider text-[var(--obs-text-muted)]">
                          Key Verified Papers
                        </div>
                        {(sc.key_papers_breakdown || []).map((p, idx) => (
                          <div
                            key={`${p.external_id || idx}`}
                            className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3 space-y-1"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <span className="font-medium text-[var(--obs-text)]">{p.title}</span>
                              {p.url && (
                                <a
                                  href={p.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-[var(--obs-cyan)] shrink-0"
                                >
                                  <ExternalLink size={12} />
                                </a>
                              )}
                            </div>
                            {p.core_method && (
                              <p className="text-xs text-[var(--obs-text-secondary)]">
                                <strong>Method:</strong> {p.core_method}
                              </p>
                            )}
                            {p.key_limitation && (
                              <p className="text-xs text-[var(--obs-text-muted)]">
                                <strong>Limitation:</strong> {p.key_limitation}
                              </p>
                            )}
                            {p.talking_point && (
                              <p className="text-xs text-[var(--obs-cyan)]">
                                <strong>Talking point:</strong> {p.talking_point}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                  {selected.dossier_type === 'job_interview' &&
                    (sc.role_and_stack_breakdown || []).length > 0 && (
                      <div className="space-y-1.5">
                        <div className="text-xs font-semibold uppercase tracking-wider text-[var(--obs-text-muted)]">
                          Role & Stack Breakdown
                        </div>
                        <ul className="list-disc pl-5 text-xs text-[var(--obs-text-secondary)] space-y-1">
                          {(sc.role_and_stack_breakdown || []).map((item, i) => (
                            <li key={i}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                  <div className="space-y-2">
                    <div className="text-xs font-semibold uppercase tracking-wider text-[var(--obs-text-muted)]">
                      Grounded Sources ({selected.grounded_sources.length})
                    </div>
                    <div className="space-y-1.5">
                      {selected.grounded_sources.map((s, i) => (
                        <div
                          key={i}
                          className="flex items-center justify-between gap-2 rounded border border-[var(--obs-line-subtle)] px-3 py-2 text-xs"
                        >
                          <span className="truncate text-[var(--obs-text)]">
                            [{s.source_api || s.source_type || 'verified'}] {s.title || s.company || s.external_id}
                          </span>
                          {s.url && (
                            <a
                              href={s.url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-[var(--obs-cyan)] shrink-0"
                            >
                              <ExternalLink size={12} />
                            </a>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {tab === 'questions' && (
                <div className="space-y-2 text-sm">
                  {(sc.likely_technical_questions || []).length === 0 ? (
                    <p className="text-xs text-[var(--obs-text-muted)]">No questions recorded.</p>
                  ) : (
                    (sc.likely_technical_questions || []).map((q, idx) => {
                      const isOpen = openQuestionIdx === idx
                      const questionText = typeof q === 'string' ? q : q.question
                      const answerText = typeof q === 'string' ? '' : q.answer_framework || ''
                      return (
                        <div
                          key={idx}
                          className="overflow-hidden rounded-lg border border-[var(--obs-line)] bg-[var(--obs-elevated)]/70"
                        >
                          <button
                            type="button"
                            onClick={() => setOpenQuestionIdx(isOpen ? null : idx)}
                            className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left text-xs font-medium text-[var(--obs-text)] hover:bg-[var(--obs-interactive)]/60 cursor-pointer"
                          >
                            <span>
                              {idx + 1}. {questionText}
                            </span>
                            {answerText && (
                              <ChevronDown
                                size={14}
                                className={`shrink-0 text-[var(--obs-text-muted)] transition-transform duration-200 ${isOpen ? 'rotate-180 text-[var(--obs-cyan)]' : ''}`}
                              />
                            )}
                          </button>
                          <AnimatePresence initial={false}>
                            {isOpen && answerText && (
                              <motion.div
                                initial={{ opacity: 0, height: 0 }}
                                animate={{ opacity: 1, height: 'auto' }}
                                exit={{ opacity: 0, height: 0 }}
                                transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                                className="overflow-hidden border-t border-[var(--obs-line-subtle)]"
                              >
                                <p className="px-3.5 py-2.5 text-xs leading-relaxed text-[var(--obs-text-secondary)]">
                                  {answerText}
                                </p>
                              </motion.div>
                            )}
                          </AnimatePresence>
                        </div>
                      )
                    })
                  )}
                </div>
              )}

              {tab === 'ask' && (
                <ul className="space-y-2 text-xs text-[var(--obs-text-secondary)] list-disc pl-5">
                  {(sc.smart_questions_to_ask || []).length === 0 ? (
                    <li className="list-none text-[var(--obs-text-muted)]">No questions recorded.</li>
                  ) : (
                    (sc.smart_questions_to_ask || []).map((q, idx) => <li key={idx}>{q}</li>)
                  )}
                </ul>
              )}

              {tab === 'checklist' && (() => {
                const tasks = sc.prep_checklist_48h || []
                const doneCount = tasks.filter((_, idx) => checkedTasks[`${selected.id}:${idx}`]).length
                return (
                  <div className="space-y-3">
                    {tasks.length > 0 && (
                      <div className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)]/60 p-3 space-y-1.5">
                        <div className="flex items-center justify-between text-[11px] font-mono-tech">
                          <span className="text-[var(--obs-text-secondary)]">48h Readiness</span>
                          <span className="text-[var(--obs-cyan)] tabular-nums">
                            {doneCount}/{tasks.length} complete
                          </span>
                        </div>
                        <ProgressBar value={doneCount} max={Math.max(1, tasks.length)} />
                      </div>
                    )}
                    <ul className="space-y-2 text-xs text-[var(--obs-text-secondary)]">
                      {tasks.length === 0 ? (
                        <li className="text-[var(--obs-text-muted)]">No checklist tasks recorded.</li>
                      ) : (
                        tasks.map((t, idx) => {
                          const key = `${selected.id}:${idx}`
                          const checked = Boolean(checkedTasks[key])
                          return (
                            <li key={key}>
                              <button
                                type="button"
                                onClick={() =>
                                  setCheckedTasks((prev) => ({ ...prev, [key]: !prev[key] }))
                                }
                                className={`flex w-full items-start gap-2.5 rounded-lg border px-3 py-2 text-left transition-colors cursor-pointer ${
                                  checked
                                    ? 'border-[var(--obs-ok)]/35 bg-[var(--obs-ok-soft)] text-[var(--obs-text-muted)] line-through'
                                    : 'border-[var(--obs-line-subtle)] hover:border-[var(--obs-cyan)]/35 text-[var(--obs-text-secondary)]'
                                }`}
                              >
                                {checked ? (
                                  <CheckSquare size={14} className="mt-0.5 text-[var(--obs-ok)] shrink-0" />
                                ) : (
                                  <Square size={14} className="mt-0.5 text-[var(--obs-cyan)] shrink-0" />
                                )}
                                <span>{t}</span>
                              </button>
                            </li>
                          )
                        })
                      )}
                    </ul>
                  </div>
                )
              })()}
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}
