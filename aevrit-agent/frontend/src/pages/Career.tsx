/** Aevrit Career Hub — discovery, eligibility, ranking, tailoring, tracking & local follow-up drafts. */
import { useCallback, useEffect, useState } from 'react'
import {
  api,
  generatePrepDossier,
  type GeneratedDocument,
  type JobDiscoverResult,
  type JobScoreStageResult,
  type JobTrackGmailResult,
  type ScoredOpportunity,
} from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  Input,
  PageHeader,
  Panel,
  PanelHeader,
  Select,
  StatusBadge,
  Tabs,
  Textarea,
} from '../components/ui'
import {
  AlertTriangle,
  Briefcase,
  Calendar,
  Check,
  CheckCircle2,
  Copy,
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

const SOURCE_TONE: Record<string, 'accent' | 'ok' | 'cool' | 'warn'> = {
  gmail: 'accent',
  public_feed: 'ok',
  google_xray: 'ok',
  greenhouse: 'ok',
  lever: 'cool',
  ashby: 'accent',
  rss: 'ok',
  generic: 'warn',
  manual: 'cool',
  synthetic_fixture: 'warn',
}

const DEFAULT_XRAY_SITES = [
  'linkedin.com/jobs',
  'greenhouse.io',
  'lever.co',
  'ashbyhq.com',
  'indeed.com',
  'glassdoor.com',
  'workday.com',
]

interface XRayQueryItem {
  site: string
  query: string
  google_url: string
}

interface XRayResult {
  ok: boolean
  mode: 'query_builder' | 'google_cse_api'
  cse_configured: boolean
  note?: string
  error?: string
  queries: XRayQueryItem[]
  discovered: number
  stored: number
  duplicates_skipped: number
  errors: Array<{ site: string; error: string }>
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

function cleanTitle(s: string): string {
  return s.replace(/[\u034F\u200B-\u200D\uFEFF]/g, '').trim()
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

  // Google X-Ray Search
  const [showXRay, setShowXRay] = useState(false)
  const [xrayRole, setXrayRole] = useState('AI Research Intern')
  const [xrayLocation, setXrayLocation] = useState('')
  const [xrayRemote, setXrayRemote] = useState(false)
  const [xraySites, setXraySites] = useState<string[]>([...DEFAULT_XRAY_SITES])
  const [xrayResult, setXrayResult] = useState<XRayResult | null>(null)
  const [copiedSite, setCopiedSite] = useState<string | null>(null)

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

  const runGoogleXRay = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!xrayRole.trim()) {
      setErr('Enter a role title for Google X-Ray search.')
      return
    }
    if (xraySites.length === 0) {
      setErr('Select at least one site to search.')
      return
    }
    setBusy('discover_xray')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<XRayResult>('/career/discover/google-xray', {
        role: xrayRole.trim(),
        location: xrayLocation.trim() || null,
        remote_only: xrayRemote,
        sites: xraySites,
      })
      if (!r.ok) {
        setErr(r.error || 'Google X-Ray query failed.')
      } else {
        setXrayResult(r)
        if (r.mode === 'google_cse_api') {
          setNotice(`Google CSE API: discovered ${r.discovered}, stored ${r.stored}, skipped ${r.duplicates_skipped} duplicates.`)
          await loadOpps()
        } else {
          setNotice(`Generated ${r.queries.length} Google X-Ray queries. Click Open in Google or Copy to run them.`)
        }
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const toggleXRaySite = (site: string) => {
    setXraySites((prev) => (prev.includes(site) ? prev.filter((s) => s !== site) : [...prev, site]))
  }

  const copyXRayQuery = (site: string, query: string) => {
    void navigator.clipboard.writeText(query).then(() => {
      setCopiedSite(site)
      setTimeout(() => setCopiedSite((cur) => (cur === site ? null : cur)), 1800)
    })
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

  const discoverAts = async () => {
    setBusy('discover_ats')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<JobDiscoverResult>('/job-hunter/discover', {})
      setNotice(
        `ATS discovery fetched ${r.total_fetched} roles (${r.stored} saved, ${r.duplicates_skipped} duplicates skipped, ${r.filtered_out} filtered).`
      )
      await loadOpps()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const scoreAndStageJobs = async () => {
    setBusy('score_stage')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<JobScoreStageResult>('/job-hunter/score-and-stage', {
        limit: 10,
      })
      setNotice(
        `Scored & staged ${r.staged_count} approval(s) (threshold ${r.threshold}; ${r.skipped_low_score.length} below threshold, ${r.skipped_duplicates.length} duplicates).`
      )
      await loadOpps()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  const trackGmailJobs = async () => {
    setBusy('track_gmail')
    setErr('')
    setNotice('')
    try {
      const r = await api.post<JobTrackGmailResult>('/job-hunter/track-gmail', {
        max_results: 20,
      })
      setNotice(
        `Gmail tracker checked ${r.checked} message(s): ${r.updated} application(s) updated, ${r.skipped_duplicates} already processed.`
      )
      await loadOpps()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="space-y-5 animate-slide-up">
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
              onClick={() => void discoverAts()}
              disabled={busy !== ''}
              loading={busy === 'discover_ats'}
            >
              <Globe size={14} /> Discover ATS
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => void scoreAndStageJobs()}
              disabled={busy !== ''}
              loading={busy === 'score_stage'}
            >
              <Sparkles size={14} /> Score &amp; Stage
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void trackGmailJobs()}
              disabled={busy !== ''}
              loading={busy === 'track_gmail'}
            >
              <MailPlus size={14} /> Track Gmail
            </Button>
            <Button
              variant={showXRay ? 'primary' : 'secondary'}
              size="sm"
              onClick={() => setShowXRay((v) => !v)}
            >
              <Search size={14} /> X-Ray Search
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

      {/* Google X-Ray Search Panel */}
      {showXRay && (
        <Panel>
          <PanelHeader
            title="Google X-Ray Job Search"
            icon={<Search size={13} className="text-[var(--obs-cyan)]" />}
            actions={
              <StatusBadge tone={xrayResult?.cse_configured ? 'ok' : 'accent'}>
                {xrayResult?.cse_configured ? 'Google CSE API' : 'Query Builder (ToS-safe)'}
              </StatusBadge>
            }
          />
          <form onSubmit={(e) => void runGoogleXRay(e)} className="space-y-3 p-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-[var(--obs-text-secondary)]">Role / Title</span>
                <Input
                  placeholder="e.g. AI Research Intern"
                  value={xrayRole}
                  onChange={(e) => setXrayRole(e.target.value)}
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-[var(--obs-text-secondary)]">Location (optional)</span>
                <Input
                  placeholder="e.g. India, Bangalore"
                  value={xrayLocation}
                  onChange={(e) => setXrayLocation(e.target.value)}
                />
              </label>
              <div className="flex items-end gap-3 pb-1">
                <label className="flex items-center gap-2 text-xs text-[var(--obs-text-secondary)] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={xrayRemote}
                    onChange={(e) => setXrayRemote(e.target.checked)}
                    className="accent-[var(--obs-cyan)]"
                  />
                  Remote only
                </label>
                <Button type="submit" variant="primary" size="sm" loading={busy === 'discover_xray'} disabled={busy !== ''}>
                  <Search size={13} /> Generate Queries
                </Button>
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {DEFAULT_XRAY_SITES.map((site) => {
                const active = xraySites.includes(site)
                return (
                  <button
                    key={site}
                    type="button"
                    onClick={() => toggleXRaySite(site)}
                    className={`rounded border px-2 py-1 font-mono-tech text-[11px] transition-colors cursor-pointer ${
                      active
                        ? 'border-[var(--obs-cyan)]/50 bg-[var(--obs-cyan)]/10 text-[var(--obs-cyan)]'
                        : 'border-[var(--obs-line)] text-[var(--obs-text-muted)] hover:text-[var(--obs-text-secondary)]'
                    }`}
                  >
                    {site}
                  </button>
                )
              })}
            </div>
            {xrayResult?.note && (
              <p className="text-[11px] text-[var(--obs-text-muted)]">{xrayResult.note}</p>
            )}
            {xrayResult && xrayResult.queries.length > 0 && (
              <div className="divide-y divide-[var(--obs-line-subtle)] rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)]">
                {xrayResult.queries.map((item) => (
                  <div key={item.site} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <div className="min-w-0 flex-1">
                      <div className="font-mono-tech text-[11px] font-medium text-[var(--obs-cyan)]">{item.site}</div>
                      <div className="truncate font-mono-tech text-[11px] text-[var(--obs-text-secondary)]" title={item.query}>
                        {item.query}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => copyXRayQuery(item.site, item.query)}
                      >
                        {copiedSite === item.site ? <Check size={12} /> : <Copy size={12} />}
                        {copiedSite === item.site ? 'Copied' : 'Copy'}
                      </Button>
                      <a
                        href={item.google_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-[var(--obs-line)] bg-[var(--obs-interactive)] px-2.5 py-1 text-xs text-[var(--obs-text)] hover:border-[var(--obs-cyan)]/40 hover:text-[var(--obs-cyan)] transition-colors"
                      >
                        Open <ExternalLink size={11} />
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </form>
        </Panel>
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
              <div key={k} className="rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] p-3">
                <div className="text-[11px] capitalize text-[var(--obs-text-muted)]">{k.replace(/_/g, ' ')}</div>
                <div className="mt-1 font-mono-tech text-sm font-medium text-[var(--obs-cyan)] tabular-nums">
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
              <Input
                required
                value={formTitle}
                onChange={(e) => setFormTitle(e.target.value)}
                placeholder="Role Title *"
                aria-label="Role Title"
              />
              <Input
                value={formCompany}
                onChange={(e) => setFormCompany(e.target.value)}
                placeholder="Organization / Company"
                aria-label="Company"
              />
              <Input
                value={formLocation}
                onChange={(e) => setFormLocation(e.target.value)}
                placeholder="Location (or Remote)"
                aria-label="Location"
              />
              <Input
                value={formUrl}
                onChange={(e) => setFormUrl(e.target.value)}
                placeholder="Application URL"
                aria-label="Application URL"
              />
              <Input
                type="date"
                value={formDeadline}
                onChange={(e) => setFormDeadline(e.target.value)}
                aria-label="Deadline"
              />
              <Select
                value={formSource}
                onChange={(e) => setFormSource(e.target.value as 'manual' | 'synthetic_fixture')}
                aria-label="Opportunity source"
              >
                <option value="manual">Source: Manual / User JD</option>
                <option value="synthetic_fixture">Source: Synthetic Fixture</option>
              </Select>
            </div>
            <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center">
              <Input
                value={formEligibility}
                onChange={(e) => setFormEligibility(e.target.value)}
                placeholder="Stated eligibility (e.g. B.Tech 2027 AI/ML students)"
                aria-label="Stated eligibility"
                className="flex-1"
              />
              <label className="flex items-center gap-2 text-xs text-[var(--obs-text-secondary)] whitespace-nowrap cursor-pointer">
                <input
                  type="checkbox"
                  checked={formEligConfirmed}
                  onChange={(e) => setFormEligConfirmed(e.target.checked)}
                  className="rounded border-[var(--obs-line)] bg-[var(--obs-canvas)] text-[var(--obs-cyan)] focus:ring-[var(--obs-cyan)]"
                />
                Eligibility explicitly confirmed
              </label>
            </div>
            <Textarea
              rows={3}
              value={formDesc}
              onChange={(e) => setFormDesc(e.target.value)}
              placeholder="Paste full job description (skills like Python, PyTorch, LLMs, RAG are extracted automatically)"
              aria-label="Job description"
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
        <Tabs
          tabs={[
            { id: 'all', label: 'All Sources' },
            { id: 'gmail', label: 'Gmail' },
            { id: 'public_feed', label: 'Public Feed' },
            { id: 'google_xray', label: 'X-Ray' },
            { id: 'manual', label: 'Manual' },
            { id: 'synthetic_fixture', label: 'Synthetic Fixture' },
          ]}
          activeTab={sourceFilter}
          onChange={setSourceFilter}
        />
        <Tabs
          tabs={[
            { id: 'all', label: 'All Statuses' },
            { id: 'discovered', label: 'Discovered' },
            { id: 'shortlisted', label: 'Shortlisted' },
            { id: 'applied', label: 'Applied' },
            { id: 'rejected', label: 'Rejected' },
          ]}
          activeTab={statusFilter}
          onChange={setStatusFilter}
        />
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
            <ul className="max-h-[75vh] divide-y divide-[var(--obs-line-subtle)] overflow-y-auto rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas-2)]">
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
                          ? 'bg-[var(--obs-interactive)]'
                          : 'hover:bg-[var(--obs-line-subtle)]'
                      }`}
                    >
                      {isSelected && (
                        <span
                          className="absolute left-0 top-2 bottom-2 w-[2px] bg-[var(--obs-cyan)]"
                          aria-hidden="true"
                        />
                      )}
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-[var(--obs-text)]">
                            {cleanTitle(o.title)}
                          </div>
                          <div className="mt-0.5 text-xs text-[var(--obs-text-muted)]">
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
                        className="mt-3 flex flex-wrap gap-1.5 border-t border-[var(--obs-line-subtle)] pt-2.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Button variant="secondary" size="sm" onClick={() => void handleFeedback(o, 'shortlisted')}>
                          <Star size={11} /> Shortlist
                        </Button>
                        <Button variant="danger" size="sm" onClick={() => void handleFeedback(o, 'rejected')}>
                          <XCircle size={11} /> Reject
                        </Button>
                        <Button variant="success" size="sm" onClick={() => void handleFeedback(o, 'interested')}>
                          <ThumbsUp size={11} /> +Boost
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => void handleFeedback(o, 'not_interested')}>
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
                    <h2 className="text-base font-semibold text-[var(--obs-text)]">{selected.title}</h2>
                    <p className="mt-0.5 text-xs text-[var(--obs-text-muted)]">
                      {selected.company || 'Organization unknown'} · Source:{' '}
                      <span className="font-medium text-[var(--obs-text-secondary)]">{selected.source}</span>
                      {selected.application_url && (
                        <>
                          {' '}
                          ·{' '}
                          <a
                            href={selected.application_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[var(--obs-cyan)] hover:underline"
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
                  <p className="whitespace-pre-wrap rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] p-3 text-xs leading-relaxed text-[var(--obs-text-secondary)]">
                    {selected.description}
                  </p>
                )}

                {selected.score ? (
                  <div className="grid gap-3 text-xs sm:grid-cols-2">
                    <div className="space-y-1.5 rounded-lg border border-[var(--obs-ok)]/20 bg-[var(--obs-ok-soft)] p-3">
                      <div className="font-medium text-[var(--obs-ok)]">Matching Skills & Reasons</div>
                      {selected.score.matching_skills.length > 0 && (
                        <div className="text-[var(--obs-text)]">
                          Skills: {selected.score.matching_skills.join(', ')}
                        </div>
                      )}
                      {selected.score.reasons.map((r, i) => (
                        <div key={i} className="text-[var(--obs-ok)]/85">
                          + {r}
                        </div>
                      ))}
                      {selected.score.reasons.length === 0 && (
                        <div className="text-[var(--obs-text-muted)]">No strong profile matches detected yet.</div>
                      )}
                    </div>

                    <div className="space-y-1.5 rounded-lg border border-[var(--obs-warn)]/20 bg-[var(--obs-warn-soft)] p-3">
                      <div className="flex items-center gap-1.5 font-medium text-[var(--obs-warn)]">
                        <AlertTriangle size={12} /> Gaps, Blockers & Uncertainties
                      </div>
                      {selected.score.missing_skills.length > 0 && (
                        <div className="text-[var(--obs-warn)]">
                          Skill gaps: {selected.score.missing_skills.join(', ')}
                        </div>
                      )}
                      {selected.score.eligibility_blockers?.map((b, i) => (
                        <div key={`b${i}`} className="text-[var(--obs-critical)]">
                          Blocker: {b}
                        </div>
                      ))}
                      {selected.score.uncertainties?.map((u, i) => (
                        <div key={`u${i}`} className="text-[var(--obs-warn)]/90">
                          ? {u}
                        </div>
                      ))}
                      {selected.score.missing_fields?.map((m, i) => (
                        <div key={`m${i}`} className="text-[var(--obs-text-muted)]">
                          Missing: {m}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-[var(--obs-text-muted)]">Synthetic fixture — excluded from ranking.</p>
                )}
              </Panel>

              {/* Document Tailoring & Versions */}
              <Panel className="p-5 space-y-3">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--obs-text)]">
                  <Sparkles size={15} className="text-[var(--obs-cyan)]" /> Verified-Facts Document Tailoring
                </h3>
                <Textarea
                  value={jd}
                  onChange={(e) => setJd(e.target.value)}
                  rows={3}
                  placeholder="Optional JD override (defaults to listing description)"
                  aria-label="Job description override for tailoring"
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
                  <div className="space-y-2.5 border-t border-[var(--obs-line-subtle)] pt-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[var(--obs-cyan)]">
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
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-2.5 py-1.5 text-xs text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)]"
                        >
                          <Download size={12} /> .docx
                        </a>
                        <a
                          href={`/api/documents/${activeDoc.id}/download?format=md`}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-2.5 py-1.5 text-xs text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)]"
                        >
                          <Download size={12} /> .md
                        </a>
                      </div>
                    </div>
                    <Textarea
                      rows={9}
                      value={editedContent}
                      onChange={(e) => setEditedContent(e.target.value)}
                      aria-label="Editable generated document content"
                      className="font-mono-tech text-xs"
                    />
                    <details>
                      <summary className="cursor-pointer text-xs text-[var(--obs-text-muted)] hover:text-[var(--obs-text-secondary)]">
                        Provenance (verified profile facts used)
                      </summary>
                      <pre className="mt-1 overflow-x-auto rounded-lg bg-[var(--obs-canvas)] p-2.5 font-mono-tech text-[11px] text-[var(--obs-text-muted)]">
                        {JSON.stringify(activeDoc.provenance, null, 2)}
                      </pre>
                    </details>
                  </div>
                )}

                {versions.length > 0 && (
                  <div className="border-t border-[var(--obs-line-subtle)] pt-3">
                    <div className="mb-2 text-xs font-medium text-[var(--obs-text-muted)]">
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
                              ? 'border-[var(--obs-cyan)]/50 bg-[var(--obs-cyan-soft)] text-[var(--obs-cyan)]'
                              : 'border-[var(--obs-line)] bg-[var(--obs-canvas)] text-[var(--obs-text-secondary)] hover:border-[var(--obs-line-strong)]'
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
                <h3 className="flex items-center gap-2 text-sm font-semibold text-[var(--obs-text)]">
                  <Calendar size={15} className="text-[var(--obs-cool)]" /> Application Tracker & Follow-Up Draft
                </h3>
                <div className="grid gap-3 text-xs sm:grid-cols-2">
                  <label className="text-[var(--obs-text-muted)]">
                    Status
                    <Select
                      value={trackStatus}
                      onChange={(e) => setTrackStatus(e.target.value)}
                      className="mt-1"
                    >
                      {APP_STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {s}
                        </option>
                      ))}
                    </Select>
                  </label>
                  <label className="text-[var(--obs-text-muted)]">
                    Follow-up reminder date
                    <Input
                      type="date"
                      value={trackFollowUp}
                      onChange={(e) => setTrackFollowUp(e.target.value)}
                      className="mt-1"
                    />
                  </label>
                </div>
                <Textarea
                  rows={2}
                  value={trackNotes}
                  onChange={(e) => setTrackNotes(e.target.value)}
                  placeholder="Application notes…"
                  aria-label="Application notes"
                />
                <div className="flex flex-wrap justify-end gap-2">
                  {selected && (
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={busy !== ''}
                      loading={busy === 'prep_dossier'}
                      onClick={async () => {
                        setBusy('prep_dossier')
                        setErr('')
                        setNotice('')
                        try {
                          const appsRes = await api.get<{ applications?: Array<{ id: number; opportunity_id: number }> }>(
                            '/career/applications'
                          )
                          const matchApp = (appsRes.applications || []).find(
                            (a) => a.opportunity_id === selected.id
                          )
                          if (!matchApp) {
                            setErr('Save the tracker status first to create an application record for interview prep.')
                            return
                          }
                          const r = await generatePrepDossier({
                            dossier_type: 'job_interview',
                            application_id: matchApp.id,
                            stage_calendar: true,
                          })
                          setNotice(
                            `Interview Prep Dossier #${r.dossier.id} ready (${r.dossier.calendar_approval_ids.length} Calendar approval(s) staged). Open Prep Dossiers to review.`
                          )
                        } catch (e) {
                          setErr(e instanceof Error ? e.message : String(e))
                        } finally {
                          setBusy('')
                        }
                      }}
                    >
                      Generate Interview Prep
                    </Button>
                  )}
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

                <div className="space-y-2.5 border-t border-[var(--obs-line-subtle)] pt-3">
                  <div className="text-xs text-[var(--obs-text-muted)]">
                    Prepare follow-up message as a{' '}
                    <span className="font-medium text-[var(--obs-text-secondary)]">Local Draft (SQLite only, never auto-sent)</span>:
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Input
                      value={followupRecipient}
                      onChange={(e) => setFollowupRecipient(e.target.value)}
                      placeholder="Recipient email (optional)"
                      aria-label="Follow-up recipient email"
                    />
                    <Input
                      value={followupNote}
                      onChange={(e) => setFollowupNote(e.target.value)}
                      placeholder="Optional custom note"
                      aria-label="Follow-up custom note"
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