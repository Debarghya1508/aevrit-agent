/** Aevrit Career Hub — discovery, eligibility, ranking, tailoring, tracking & local follow-up drafts. */
import { useCallback, useEffect, useState } from 'react'
import { api, type GeneratedDocument, type ScoredOpportunity } from '../lib/api'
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
  AlertTriangle,
  Briefcase,
  Calendar,
  CheckCircle2,
  Download,
  ExternalLink,
  FileText,
  Globe,
  HelpCircle,
  MailPlus,
  Plus,
  Save,
  Search,
  SlidersHorizontal,
  Sparkles,
  Star,
  ThumbsDown,
  ThumbsUp,
  XCircle,
} from 'lucide-react'

const SOURCE_TONE: Record<string, 'accent' | 'ok' | 'indigo' | 'warn'> = {
  gmail: 'accent',
  public_feed: 'ok',
  manual: 'indigo',
  synthetic_fixture: 'warn',
}

const APP_STATUSES = [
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

function EligibilityBadge({ eligible }: { eligible?: boolean | null }) {
  if (eligible === true) {
    return (
      <StatusBadge tone="ok">
        <CheckCircle2 size={11} /> Eligible
      </StatusBadge>
    )
  }
  if (eligible === false) {
    return (
      <StatusBadge tone="danger">
        <XCircle size={11} /> Ineligible
      </StatusBadge>
    )
  }
  return (
    <StatusBadge tone="warn">
      <HelpCircle size={11} /> Eligibility uncertain
    </StatusBadge>
  )
}

export default function Career() {
  const [opps, setOpps] = useState<ScoredOpportunity[]>([])
  const [selected, setSelected] = useState<ScoredOpportunity | null>(null)
  const [sourceFilter, setSourceFilter] = useState<string>('all')
  const [statusFilter, setStatusFilter] = useState<string>('all')

  // Manual / pasted JD form
  const [showAdd, setShowAdd] = useState(false)
  const [formTitle, setFormTitle] = useState('')
  const [formCompany, setFormCompany] = useState('')
  const [formLocation, setFormLocation] = useState('')
  const [formUrl, setFormUrl] = useState('')
  const [formDeadline, setFormDeadline] = useState('')
  const [formEligibility, setFormEligibility] = useState('')
  const [formEligConfirmed, setFormEligConfirmed] = useState(false)
  const [formSource, setFormSource] = useState<'manual' | 'synthetic_fixture'>('manual')
  const [formDesc, setFormDesc] = useState('')

  // Weights viewer
  const [showWeights, setShowWeights] = useState(false)
  const [weights, setWeights] = useState<Record<string, number> | null>(null)

  // Document tailoring & version editor
  const [jd, setJd] = useState('')
  const [versions, setVersions] = useState<GeneratedDocument[]>([])
  const [activeDoc, setActiveDoc] = useState<GeneratedDocument | null>(null)
  const [editedContent, setEditedContent] = useState('')

  // Application tracker & follow-up local draft
  const [trackStatus, setTrackStatus] = useState('discovered')
  const [trackNotes, setTrackNotes] = useState('')
  const [trackFollowUp, setTrackFollowUp] = useState('')
  const [followupRecipient, setFollowupRecipient] = useState('')
  const [followupNote, setFollowupNote] = useState('')

  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')

  const loadOpps = useCallback(
    async (keepId?: number) => {
      try {
        const params = new URLSearchParams({ limit: '100' })
        if (sourceFilter !== 'all') params.set('source', sourceFilter)
        if (statusFilter !== 'all') params.set('status', statusFilter)
        const res = await api.get<{ opportunities: ScoredOpportunity[] }>(
          `/career/opportunities?${params}`
        )
        setOpps(res.opportunities)
        const targetId = keepId ?? selected?.id
        if (targetId) {
          const refreshed = res.opportunities.find((o) => o.id === targetId) || null
          setSelected(refreshed)
          if (refreshed) {
            setTrackStatus(refreshed.application_status || 'discovered')
            setTrackNotes(refreshed.application_notes || '')
            setTrackFollowUp(refreshed.follow_up_at ? refreshed.follow_up_at.split('T')[0] : '')
          }
        }
      } catch (e) {
        setErr(e instanceof Error ? e.message : String(e))
      }
    },
    [sourceFilter, statusFilter, selected?.id]
  )

  const loadWeights = useCallback(async () => {
    try {
      const r = await api.get<{ weights: Record<string, number> }>('/career/ranking/weights')
      setWeights(r.weights)
    } catch {
      /* ignore */
    }
  }, [])

  const loadVersions = useCallback(async (oppId: number) => {
    try {
      const r = await api.get<{ documents: GeneratedDocument[] }>(
        `/documents?opportunity_id=${oppId}`
      )
      setVersions(r.documents || [])
    } catch {
      /* ignore */
    }
  }, [])

  useEffect(() => {
    void loadOpps()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceFilter, statusFilter])

  useEffect(() => {
    void loadWeights()
  }, [loadWeights])

  const selectOpportunity = (o: ScoredOpportunity) => {
    setSelected(o)
    setJd(o.description || '')
    setActiveDoc(null)
    setEditedContent('')
    setTrackStatus(o.application_status || 'discovered')
    setTrackNotes(o.application_notes || '')
    setTrackFollowUp(o.follow_up_at ? o.follow_up_at.split('T')[0] : '')
    void loadVersions(o.id)
  }

  const discoverGmail = async () => {
    setBusy('discover_gmail')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<{
        ok?: boolean
        error?: string
        detail?: string
        discovered?: number
        stored?: number
        duplicates_skipped?: number
      }>('/career/discover')
      if (r.ok === false) {
        setErr(r.detail || r.error || 'Gmail discovery failed')
      } else {
        setNotice(
          `Gmail scan complete: discovered ${r.discovered ?? 0}, stored ${r.stored ?? 0}, duplicates skipped ${r.duplicates_skipped ?? 0}.`
        )
        await loadOpps()
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const discoverPublic = async () => {
    setBusy('discover_public')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<{
        sources_checked: string[]
        discovered: number
        stored: number
        duplicates_skipped: number
        errors: Array<{ url: string; error: string }>
      }>('/career/discover/public', {})
      const errNote = r.errors?.length ? ` (${r.errors.length} feed error(s))` : ''
      setNotice(
        `Public feeds (${r.sources_checked.join(', ')}): stored ${r.stored}, skipped ${r.duplicates_skipped} duplicates${errNote}.`
      )
      await loadOpps()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const addManual = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formTitle.trim()) return
    setBusy('add_manual')
    setErr('')
    setNotice('')
    try {
      const res = await api.post<{ ok: boolean; duplicate: boolean; opportunity_id: number }>(
        '/career/opportunities',
        {
          title: formTitle.trim(),
          company: formCompany.trim() || null,
          location: formLocation.trim() || null,
          url: formUrl.trim() || null,
          deadline: formDeadline || null,
          eligibility: formEligibility.trim() || null,
          eligibility_confirmed: formEligConfirmed,
          source: formSource,
          description: formDesc.trim() || null,
        }
      )
      setNotice(
        res.duplicate
          ? `Duplicate detected across sources — linked to existing opportunity #${res.opportunity_id}.`
          : `Added ${formSource === 'synthetic_fixture' ? 'synthetic fixture' : 'manual'} opportunity #${res.opportunity_id}.`
      )
      setShowAdd(false)
      setFormTitle('')
      setFormCompany('')
      setFormLocation('')
      setFormUrl('')
      setFormDeadline('')
      setFormEligibility('')
      setFormEligConfirmed(false)
      setFormDesc('')
      await loadOpps(res.opportunity_id)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const handleFeedback = async (
    opp: ScoredOpportunity,
    fb: 'shortlisted' | 'rejected' | 'interested' | 'not_interested'
  ) => {
    setErr('')
    setNotice('')
    try {
      if (fb === 'shortlisted' || fb === 'rejected') {
        await api.post('/career/applications', {
          opportunity_id: opp.id,
          status: fb,
          notes: opp.application_notes || undefined,
          follow_up_at: opp.follow_up_at || undefined,
        })
      }
      const r = await api.post<{ weight_adjustments: Record<string, number> }>('/career/feedback', {
        target_type: 'opportunity',
        target_id: opp.id,
        feedback: fb,
      })
      const deltaKeys = Object.entries(r.weight_adjustments || {})
        .map(([k, v]) => `${k}: ${v > 0 ? '+' : ''}${v}`)
        .join(', ')
      setNotice(
        `Recorded '${fb}' for "${opp.title}".${deltaKeys ? ` Weight shift: ${deltaKeys}.` : ''}`
      )
      await loadWeights()
      await loadOpps(opp.id)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const saveTracker = async () => {
    if (!selected) return
    setBusy('tracker')
    setErr('')
    setNotice('')
    try {
      await api.post('/career/applications', {
        opportunity_id: selected.id,
        status: trackStatus,
        notes: trackNotes,
        follow_up_at: trackFollowUp ? `${trackFollowUp}T09:00:00+00:00` : null,
      })
      setNotice(`Saved application tracker for "${selected.title}" (${trackStatus}).`)
      await loadOpps(selected.id)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const generateDoc = async (kind: 'resume' | 'cover-letter') => {
    if (!selected) return
    setBusy(kind)
    setErr('')
    setNotice('')
    try {
      const endpoint = kind === 'resume' ? '/documents/resume' : '/documents/cover-letter'
      const r = await api.post<GeneratedDocument>(endpoint, {
        opportunity_id: selected.id,
        job_description: jd || selected.description || '',
      })
      const docObj: GeneratedDocument = {
        ...r,
        id: r.document_id ?? r.id,
        doc_type: kind === 'resume' ? 'resume' : 'cover_letter',
        opportunity_id: selected.id,
        title: `${kind === 'resume' ? 'Tailored resume' : 'Cover letter'} v${r.version}`,
      }
      setActiveDoc(docObj)
      setEditedContent(docObj.content)
      await loadVersions(selected.id)
      setNotice(`Generated ${docObj.doc_type} v${docObj.version} from verified profile facts only.`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const saveEditedVersion = async () => {
    if (!activeDoc || !selected) return
    setBusy('save_edit')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<GeneratedDocument>(`/documents/${activeDoc.id}/edit`, {
        content: editedContent,
      })
      const newDoc: GeneratedDocument = { ...r, id: r.document_id ?? r.id }
      setActiveDoc(newDoc)
      setEditedContent(newDoc.content)
      await loadVersions(selected.id)
      setNotice(`Saved edited document as new version v${newDoc.version}.`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const prepareFollowUpDraft = async () => {
    if (!selected) return
    setBusy('followup')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<{ draft: { id: number; subject: string }; note: string }>(
        `/career/opportunities/${selected.id}/followup-draft`,
        {
          recipient: followupRecipient.trim() || null,
          custom_note: followupNote.trim() || null,
        }
      )
      setNotice(
        `Follow-up Local Draft #${r.draft.id} ("${r.draft.subject}") saved to AEVRIT SQLite (never auto-sent).`
      )
      setFollowupNote('')
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Career Hub"
        subtitle="Discover → Evaluate → Shortlist → Prepare → Track. Eligibility-gated ranking with verified-facts document tailoring."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => setShowAdd((v) => !v)}>
              <Plus size={14} /> Add / Paste JD
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void discoverPublic()}
              disabled={busy !== ''}
              loading={busy === 'discover_public'}
            >
              <Globe size={14} /> Scan Public Feeds
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => void discoverGmail()}
              disabled={busy !== ''}
              loading={busy === 'discover_gmail'}
            >
              <Search size={14} /> Discover from Gmail
            </Button>
            <Button
              variant={showWeights ? 'primary' : 'ghost'}
              size="sm"
              onClick={() => setShowWeights((v) => !v)}
            >
              <SlidersHorizontal size={14} /> Weights
            </Button>
          </>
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

      {/* Transparent Weights Panel */}
      {showWeights && weights && (
        <Panel>
          <PanelHeader
            title="Ranking Weights"
            subtitle="Auto-adjusted from your shortlist, reject, and boost feedback"
            actions={
              <Button
                variant="ghost"
                size="sm"
                onClick={async () => {
                  await api.post('/career/ranking/weights/reset')
                  await loadWeights()
                  await loadOpps()
                }}
              >
                Reset to defaults
              </Button>
            }
          />
          <div className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-3 lg:grid-cols-6">
            {Object.entries(weights).map(([k, v]) => (
              <div key={k} className="rounded-lg border border-slate-400/10 bg-[#0b1019] p-3">
                <div className="text-[11px] capitalize text-slate-400">{k.replace(/_/g, ' ')}</div>
                <div className="mt-1 font-mono-tech text-sm font-medium text-sky-300 tabular-nums">
                  {(v * 100).toFixed(1)}%
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {/* Add / Paste JD Form */}
      {showAdd && (
        <Panel elevated>
          <PanelHeader
            title="Add User-Provided JD or Synthetic Fixture"
            actions={
              <Button variant="ghost" size="sm" onClick={() => setShowAdd(false)}>
                Cancel
              </Button>
            }
          />
          <form onSubmit={addManual} className="space-y-3 p-5">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <input
                required
                value={formTitle}
                onChange={(e) => setFormTitle(e.target.value)}
                placeholder="Role Title *"
                aria-label="Role Title"
                className={inputClass}
              />
              <input
                value={formCompany}
                onChange={(e) => setFormCompany(e.target.value)}
                placeholder="Organization / Company"
                aria-label="Company"
                className={inputClass}
              />
              <input
                value={formLocation}
                onChange={(e) => setFormLocation(e.target.value)}
                placeholder="Location (or Remote)"
                aria-label="Location"
                className={inputClass}
              />
              <input
                value={formUrl}
                onChange={(e) => setFormUrl(e.target.value)}
                placeholder="Application URL"
                aria-label="Application URL"
                className={inputClass}
              />
              <input
                type="date"
                value={formDeadline}
                onChange={(e) => setFormDeadline(e.target.value)}
                aria-label="Deadline"
                className={inputClass}
              />
              <select
                value={formSource}
                onChange={(e) => setFormSource(e.target.value as 'manual' | 'synthetic_fixture')}
                aria-label="Opportunity source"
                className={inputClass}
              >
                <option value="manual">Source: Manual / User JD</option>
                <option value="synthetic_fixture">Source: Synthetic Fixture</option>
              </select>
            </div>
            <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center">
              <input
                value={formEligibility}
                onChange={(e) => setFormEligibility(e.target.value)}
                placeholder="Stated eligibility (e.g. B.Tech 2027 AI/ML students)"
                aria-label="Stated eligibility"
                className={`${inputClass} flex-1`}
              />
              <label className="flex items-center gap-2 text-xs text-slate-300 whitespace-nowrap cursor-pointer">
                <input
                  type="checkbox"
                  checked={formEligConfirmed}
                  onChange={(e) => setFormEligConfirmed(e.target.checked)}
                />
                Eligibility explicitly confirmed
              </label>
            </div>
            <textarea
              rows={3}
              value={formDesc}
              onChange={(e) => setFormDesc(e.target.value)}
              placeholder="Paste full job description (skills like Python, PyTorch, LLMs, RAG are extracted automatically)"
              aria-label="Job description"
              className={inputClass}
            />
            <div className="flex justify-end">
              <Button type="submit" variant="primary" size="sm" disabled={busy !== ''} loading={busy === 'add_manual'}>
                Save Opportunity
              </Button>
            </div>
          </form>
        </Panel>
      )}

      {/* Source & Status Filters */}
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-1 rounded-lg border border-slate-400/15 bg-[#0b1019] p-1">
          {(['all', 'gmail', 'public_feed', 'manual', 'synthetic_fixture'] as const).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setSourceFilter(s)}
              className={`rounded-md px-2.5 py-1 transition-colors cursor-pointer ${
                sourceFilter === s
                  ? 'bg-sky-500/15 text-sky-300 font-medium'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {s === 'all' ? 'All Sources' : s}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-1 rounded-lg border border-slate-400/15 bg-[#0b1019] p-1">
          {(['all', 'discovered', 'shortlisted', 'applied', 'rejected'] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-md px-2.5 py-1 capitalize transition-colors cursor-pointer ${
                statusFilter === st
                  ? 'bg-sky-500/15 text-sky-300 font-medium'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {st === 'all' ? 'All Statuses' : st}
            </button>
          ))}
        </div>
      </div>

      {/* Split Workspace */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left: Ranked Opportunities */}
        <section className="lg:col-span-5">
          {opps.length === 0 ? (
            <EmptyState
              icon={<Briefcase size={24} />}
              title="No matching opportunities"
              description="Use Add / Paste JD, Scan Public Feeds, or Discover from Gmail to populate your ranked list."
            />
          ) : (
            <ul className="max-h-[75vh] divide-y divide-slate-200/8 overflow-y-auto rounded-md border border-slate-200/10 bg-[#080b10]">
              {opps.map((o) => {
                const isSelected = selected?.id === o.id
                return (
                  <li key={o.id}>
                    <div
                      role="button"
                      tabIndex={0}
                      onClick={() => selectOpportunity(o)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          selectOpportunity(o)
                        }
                      }}
                      className={`relative p-4 transition-colors cursor-pointer ${
                        isSelected
                          ? 'bg-[#0e141d]'
                          : 'hover:bg-slate-200/4'
                      }`}
                    >
                      {isSelected && (
                        <span
                          className="absolute left-0 top-2 bottom-2 w-[2px] bg-sky-400"
                          aria-hidden="true"
                        />
                      )}
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-slate-100">
                            {o.title.replace(/[\u034F\u200B-\u200D\uFEFF]/g, '').trim()}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-400">
                            {o.company || 'Organization unknown'} ·{' '}
                            {o.location || (o.remote ? 'Remote' : 'Location unknown')}
                          </div>
                        </div>
                        <StatusBadge tone="accent" className="font-mono-tech tabular-nums shrink-0">
                          {o.score ? `${Math.round(o.score.total * 100)}%` : 'Unranked'}
                        </StatusBadge>
                      </div>

                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        <StatusBadge tone={SOURCE_TONE[o.source] || 'neutral'}>
                          {o.source === 'synthetic_fixture' ? 'synthetic fixture' : o.source}
                        </StatusBadge>
                        {o.score && <EligibilityBadge eligible={o.score.eligible} />}
                        <StatusBadge tone="neutral">{o.application_status || 'discovered'}</StatusBadge>
                        {o.deadline && (
                          <StatusBadge tone="warn">Due {o.deadline.slice(0, 10)}</StatusBadge>
                        )}
                      </div>

                      <div
                        className="mt-3 flex flex-wrap gap-1.5 border-t border-slate-400/10 pt-2.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => void handleFeedback(o, 'shortlisted')}
                        >
                          <Star size={11} /> Shortlist
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          onClick={() => void handleFeedback(o, 'rejected')}
                        >
                          <XCircle size={11} /> Reject
                        </Button>
                        <Button
                          variant="success"
                          size="sm"
                          onClick={() => void handleFeedback(o, 'interested')}
                        >
                          <ThumbsUp size={11} /> +Boost
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleFeedback(o, 'not_interested')}
                        >
                          <ThumbsDown size={11} /> -Downrank
                        </Button>
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </section>

        {/* Right: Evaluation, Document Prep, Versions, Tracker & Follow-Up */}
        <section className="space-y-4 lg:col-span-7">
          {!selected ? (
            <EmptyState
              icon={<Briefcase size={26} />}
              title="Select an opportunity"
              description="Inspect eligibility, skill gaps, and match explanation, tailor verified-facts documents, or prepare a local follow-up draft."
            />
          ) : (
            <>
              {/* Evaluation & Eligibility */}
              <Panel className="p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-base font-semibold text-slate-100">{selected.title}</h2>
                    <p className="mt-0.5 text-xs text-slate-400">
                      {selected.company || 'Organization unknown'} · Source:{' '}
                      <span className="font-medium text-slate-200">{selected.source}</span>
                      {selected.application_url && (
                        <>
                          {' '}
                          ·{' '}
                          <a
                            href={selected.application_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-sky-400 hover:underline"
                          >
                            Posting link <ExternalLink size={11} />
                          </a>
                        </>
                      )}
                    </p>
                  </div>
                  {selected.score && <EligibilityBadge eligible={selected.score.eligible} />}
                </div>

                {selected.description && (
                  <p className="whitespace-pre-wrap rounded-lg border border-slate-400/10 bg-[#0b1019] p-3 text-xs leading-relaxed text-slate-300">
                    {selected.description}
                  </p>
                )}

                {selected.score ? <div className="grid gap-3 text-xs sm:grid-cols-2">
                  <div className="space-y-1.5 rounded-lg border border-emerald-500/20 bg-emerald-500/5 p-3">
                    <div className="font-medium text-emerald-300">Matching Skills & Reasons</div>
                    {selected.score.matching_skills.length > 0 && (
                      <div className="text-slate-200">
                        Skills: {selected.score.matching_skills.join(', ')}
                      </div>
                    )}
                    {selected.score.reasons.map((r, i) => (
                      <div key={i} className="text-emerald-200/85">
                        + {r}
                      </div>
                    ))}
                    {selected.score.reasons.length === 0 && (
                      <div className="text-slate-500">No strong profile matches detected yet.</div>
                    )}
                  </div>

                  <div className="space-y-1.5 rounded-lg border border-amber-500/20 bg-amber-500/5 p-3">
                    <div className="flex items-center gap-1.5 font-medium text-amber-300">
                      <AlertTriangle size={12} /> Gaps, Blockers & Uncertainties
                    </div>
                    {selected.score.missing_skills.length > 0 && (
                      <div className="text-amber-200">
                        Skill gaps: {selected.score.missing_skills.join(', ')}
                      </div>
                    )}
                    {selected.score.eligibility_blockers?.map((b, i) => (
                      <div key={`b${i}`} className="text-rose-300">
                        Blocker: {b}
                      </div>
                    ))}
                    {selected.score.uncertainties?.map((u, i) => (
                      <div key={`u${i}`} className="text-amber-200/90">
                        ? {u}
                      </div>
                    ))}
                    {selected.score.missing_fields?.map((m, i) => (
                      <div key={`m${i}`} className="text-slate-400">
                        Missing: {m}
                      </div>
                    ))}
                  </div>
                </div> : <p className="text-xs text-slate-400">Synthetic fixture — excluded from ranking.</p>}
              </Panel>

              {/* Document Tailoring & Versions */}
              <Panel className="p-5 space-y-3">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <Sparkles size={15} className="text-sky-400" /> Verified-Facts Document Tailoring
                </h3>
                <textarea
                  value={jd}
                  onChange={(e) => setJd(e.target.value)}
                  rows={3}
                  placeholder="Optional JD override (defaults to listing description)"
                  aria-label="Job description override for tailoring"
                  className={inputClass}
                />
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => void generateDoc('resume')}
                    disabled={busy !== ''}
                    loading={busy === 'resume'}
                  >
                    <FileText size={13} /> Generate Tailored Resume (.docx)
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void generateDoc('cover-letter')}
                    disabled={busy !== ''}
                    loading={busy === 'cover-letter'}
                  >
                    <FileText size={13} /> Generate Cover Letter
                  </Button>
                </div>

                {activeDoc && (
                  <div className="space-y-2.5 border-t border-slate-400/10 pt-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-sky-300">
                        Preview & Edit — {activeDoc.title} (v{activeDoc.version})
                      </span>
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          variant="success"
                          size="sm"
                          onClick={() => void saveEditedVersion()}
                          disabled={busy !== ''}
                          loading={busy === 'save_edit'}
                        >
                          <Save size={12} /> Save as New Version
                        </Button>
                        <a
                          href={`/api/documents/${activeDoc.id}/download?format=docx`}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-400/15 bg-[#0b1019] px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                        >
                          <Download size={12} /> .docx
                        </a>
                        <a
                          href={`/api/documents/${activeDoc.id}/download?format=md`}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-400/15 bg-[#0b1019] px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                        >
                          <Download size={12} /> .md
                        </a>
                      </div>
                    </div>
                    <textarea
                      rows={9}
                      value={editedContent}
                      onChange={(e) => setEditedContent(e.target.value)}
                      aria-label="Editable generated document content"
                      className={`${inputClass} font-mono-tech text-xs`}
                    />
                    <details>
                      <summary className="cursor-pointer text-xs text-slate-400 hover:text-slate-200">
                        Provenance (verified profile facts used)
                      </summary>
                      <pre className="mt-1 overflow-x-auto rounded-lg bg-[#0b1019] p-2.5 font-mono-tech text-[11px] text-slate-400">
                        {JSON.stringify(activeDoc.provenance, null, 2)}
                      </pre>
                    </details>
                  </div>
                )}

                {versions.length > 0 && (
                  <div className="border-t border-slate-400/10 pt-3">
                    <div className="mb-2 text-xs font-medium text-slate-400">
                      Saved Versions ({versions.length})
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {versions.map((v) => (
                        <button
                          key={v.id}
                          type="button"
                          onClick={() => {
                            setActiveDoc(v)
                            setEditedContent(v.content)
                          }}
                          className={`rounded-md border px-2.5 py-1 text-xs transition-colors cursor-pointer ${
                            activeDoc?.id === v.id
                              ? 'border-sky-400/50 bg-sky-500/15 text-sky-300'
                              : 'border-slate-400/15 bg-[#0b1019] text-slate-300 hover:border-slate-400/30'
                          }`}
                        >
                          {v.doc_type} v{v.version}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </Panel>

              {/* Application Tracker & Local Follow-Up Draft */}
              <Panel className="p-5 space-y-3">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <Calendar size={15} className="text-indigo-400" /> Application Tracker & Follow-Up Draft
                </h3>
                <div className="grid gap-3 text-xs sm:grid-cols-2">
                  <label className="text-slate-400">
                    Status
                    <select
                      value={trackStatus}
                      onChange={(e) => setTrackStatus(e.target.value)}
                      className={`${inputClass} mt-1`}
                    >
                      {APP_STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {s}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="text-slate-400">
                    Follow-up reminder date
                    <input
                      type="date"
                      value={trackFollowUp}
                      onChange={(e) => setTrackFollowUp(e.target.value)}
                      className={`${inputClass} mt-1`}
                    />
                  </label>
                </div>
                <textarea
                  rows={2}
                  value={trackNotes}
                  onChange={(e) => setTrackNotes(e.target.value)}
                  placeholder="Application notes…"
                  aria-label="Application notes"
                  className={inputClass}
                />
                <div className="flex justify-end">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void saveTracker()}
                    disabled={busy !== ''}
                    loading={busy === 'tracker'}
                  >
                    Save Tracker
                  </Button>
                </div>

                <div className="space-y-2.5 border-t border-slate-400/10 pt-3">
                  <div className="text-xs text-slate-400">
                    Prepare follow-up message as a{' '}
                    <span className="font-medium text-slate-200">Local Draft (SQLite only, never auto-sent)</span>:
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <input
                      value={followupRecipient}
                      onChange={(e) => setFollowupRecipient(e.target.value)}
                      placeholder="Recipient email (optional)"
                      aria-label="Follow-up recipient email"
                      className={inputClass}
                    />
                    <input
                      value={followupNote}
                      onChange={(e) => setFollowupNote(e.target.value)}
                      placeholder="Optional custom note"
                      aria-label="Follow-up custom note"
                      className={inputClass}
                    />
                  </div>
                  <Button
                    variant="success"
                    size="sm"
                    onClick={() => void prepareFollowUpDraft()}
                    disabled={busy !== ''}
                    loading={busy === 'followup'}
                  >
                    <MailPlus size={13} /> Prepare Follow-up Local Draft
                  </Button>
                </div>
              </Panel>
            </>
          )}
        </section>
      </div>
    </div>
  )
}
