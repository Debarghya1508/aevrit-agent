/** Aevrit Career Autopilot — discovery, eligibility, ranking, tailoring, tracking & local follow-up drafts. */
import { useCallback, useEffect, useState } from 'react'
import { api, type ScoredOpportunity, type GeneratedDocument } from '../lib/api'
import {
  Search, FileText, Sparkles, Plus, Globe, Star, XCircle, ThumbsUp, ThumbsDown,
  Save, Download, MailPlus, SlidersHorizontal, AlertTriangle, CheckCircle2, HelpCircle, Calendar
} from 'lucide-react'

const SOURCE_BADGE: Record<string, string> = {
  gmail: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  public_feed: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  manual: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  synthetic_fixture: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
}

const APP_STATUSES = [
  'discovered', 'shortlisted', 'interested', 'preparing_application', 'ready_for_review',
  'applied', 'interview_scheduled', 'assessment_pending', 'offer_received',
  'rejected', 'withdrawn', 'archived',
]

function EligibilityBadge({ eligible }: { eligible?: boolean | null }) {
  if (eligible === true) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded border bg-emerald-500/15 text-emerald-300 border-emerald-500/30">
        <CheckCircle2 size={11} /> Eligible
      </span>
    )
  }
  if (eligible === false) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded border bg-red-500/15 text-red-300 border-red-500/30">
        <XCircle size={11} /> Ineligible
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded border bg-amber-500/15 text-amber-300 border-amber-500/30">
      <HelpCircle size={11} /> Eligibility uncertain
    </span>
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

  const loadOpps = useCallback(async (keepId?: number) => {
    try {
      const params = new URLSearchParams({ limit: '100' })
      if (sourceFilter !== 'all') params.set('source', sourceFilter)
      if (statusFilter !== 'all') params.set('status', statusFilter)
      const res = await api.get<{ opportunities: ScoredOpportunity[] }>(`/career/opportunities?${params}`)
      setOpps(res.opportunities)
      const targetId = keepId ?? selected?.id
      if (targetId) {
        const refreshed = res.opportunities.find(o => o.id === targetId) || null
        setSelected(refreshed)
        if (refreshed) {
          setTrackStatus(refreshed.application_status || 'discovered')
          setTrackNotes(refreshed.application_notes || '')
          setTrackFollowUp(refreshed.follow_up_at ? refreshed.follow_up_at.split('T')[0] : '')
        }
      }
    } catch (e) { setErr(String(e)) }
  }, [sourceFilter, statusFilter, selected?.id])

  const loadWeights = useCallback(async () => {
    try {
      const r = await api.get<{ weights: Record<string, number> }>('/career/ranking/weights')
      setWeights(r.weights)
    } catch { /* */ }
  }, [])

  const loadVersions = useCallback(async (oppId: number) => {
    try {
      const r = await api.get<{ documents: GeneratedDocument[] }>(`/documents?opportunity_id=${oppId}`)
      setVersions(r.documents || [])
    } catch { /* */ }
  }, [])

  useEffect(() => { loadOpps() }, [sourceFilter, statusFilter]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadWeights() }, [loadWeights])

  const selectOpportunity = (o: ScoredOpportunity) => {
    setSelected(o)
    setJd(o.description || '')
    setActiveDoc(null)
    setEditedContent('')
    setTrackStatus(o.application_status || 'discovered')
    setTrackNotes(o.application_notes || '')
    setTrackFollowUp(o.follow_up_at ? o.follow_up_at.split('T')[0] : '')
    loadVersions(o.id)
  }

  const discoverGmail = async () => {
    setBusy('discover_gmail'); setErr(''); setNotice('')
    try {
      const r = await api.post<{ ok?: boolean; error?: string; detail?: string; discovered?: number; stored?: number; duplicates_skipped?: number }>('/career/discover')
      if (r.ok === false) {
        setErr(r.detail || r.error || 'Gmail discovery failed')
      } else {
        setNotice(`Gmail scan complete: discovered ${r.discovered ?? 0}, stored ${r.stored ?? 0}, duplicates skipped ${r.duplicates_skipped ?? 0}.`)
        await loadOpps()
      }
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  const discoverPublic = async () => {
    setBusy('discover_public'); setErr(''); setNotice('')
    try {
      const r = await api.post<{
        sources_checked: string[]
        discovered: number
        stored: number
        duplicates_skipped: number
        errors: Array<{ url: string; error: string }>
      }>('/career/discover/public', {})
      const errNote = r.errors?.length ? ` (${r.errors.length} feed error(s))` : ''
      setNotice(`Public feeds (${r.sources_checked.join(', ')}): stored ${r.stored}, skipped ${r.duplicates_skipped} duplicates${errNote}.`)
      await loadOpps()
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  const addManual = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formTitle.trim()) return
    setBusy('add_manual'); setErr(''); setNotice('')
    try {
      const res = await api.post<{ ok: boolean; duplicate: boolean; opportunity_id: number }>('/career/opportunities', {
        title: formTitle.trim(),
        company: formCompany.trim() || null,
        location: formLocation.trim() || null,
        url: formUrl.trim() || null,
        deadline: formDeadline || null,
        eligibility: formEligibility.trim() || null,
        eligibility_confirmed: formEligConfirmed,
        source: formSource,
        description: formDesc.trim() || null,
      })
      setNotice(
        res.duplicate
          ? `Duplicate detected across sources — linked to existing opportunity #${res.opportunity_id}.`
          : `Added ${formSource === 'synthetic_fixture' ? 'synthetic fixture' : 'manual'} opportunity #${res.opportunity_id}.`
      )
      setShowAdd(false)
      setFormTitle(''); setFormCompany(''); setFormLocation(''); setFormUrl('')
      setFormDeadline(''); setFormEligibility(''); setFormEligConfirmed(false); setFormDesc('')
      await loadOpps(res.opportunity_id)
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  const handleFeedback = async (opp: ScoredOpportunity, fb: 'shortlisted' | 'rejected' | 'interested' | 'not_interested') => {
    setErr(''); setNotice('')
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
      const deltaKeys = Object.entries(r.weight_adjustments || {}).map(([k, v]) => `${k}: ${v > 0 ? '+' : ''}${v}`).join(', ')
      setNotice(`Recorded '${fb}' for "${opp.title}".${deltaKeys ? ` Weight shift: ${deltaKeys}.` : ''}`)
      await loadWeights()
      await loadOpps(opp.id)
    } catch (e) { setErr(String(e)) }
  }

  const saveTracker = async () => {
    if (!selected) return
    setBusy('tracker'); setErr(''); setNotice('')
    try {
      await api.post('/career/applications', {
        opportunity_id: selected.id,
        status: trackStatus,
        notes: trackNotes,
        follow_up_at: trackFollowUp ? `${trackFollowUp}T09:00:00+00:00` : null,
      })
      setNotice(`Saved application tracker for "${selected.title}" (status: ${trackStatus}).`)
      await loadOpps(selected.id)
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  const generateDoc = async (kind: 'resume' | 'cover-letter') => {
    if (!selected) return
    setBusy(kind); setErr(''); setNotice('')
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
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  const saveEditedVersion = async () => {
    if (!activeDoc || !selected) return
    setBusy('save_edit'); setErr(''); setNotice('')
    try {
      const r = await api.post<GeneratedDocument>(`/documents/${activeDoc.id}/edit`, {
        content: editedContent,
      })
      const newDoc: GeneratedDocument = { ...r, id: r.document_id ?? r.id }
      setActiveDoc(newDoc)
      setEditedContent(newDoc.content)
      await loadVersions(selected.id)
      setNotice(`Saved edited document as new version v${newDoc.version}.`)
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  const prepareFollowUpDraft = async () => {
    if (!selected) return
    setBusy('followup'); setErr(''); setNotice('')
    try {
      const r = await api.post<{ draft: { id: number; subject: string }; note: string }>(
        `/career/opportunities/${selected.id}/followup-draft`,
        {
          recipient: followupRecipient.trim() || null,
          custom_note: followupNote.trim() || null,
        },
      )
      setNotice(`Follow-up Local Draft #${r.draft.id} ("${r.draft.subject}") saved to AEVRIT SQLite (never auto-sent; view in Smart Inbox -> Local Drafts).`)
      setFollowupNote('')
    } catch (e) { setErr(String(e)) } finally { setBusy('') }
  }

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">Career Autopilot</h2>
          <p className="text-sm text-slate-400">
            Discover from Gmail, permitted public feeds, or pasted JDs · Eligibility-gated explainable ranking · Verified-facts tailoring & local drafts
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => setShowAdd(v => !v)}
            className="rounded-lg border border-indigo-500/40 bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 text-sm px-3 py-2 flex items-center gap-1.5">
            <Plus size={14} /> Add / Paste JD
          </button>
          <button onClick={discoverPublic} disabled={busy !== ''}
            className="rounded-lg border border-white/15 hover:bg-white/5 disabled:opacity-40 text-slate-200 text-sm px-3 py-2 flex items-center gap-1.5">
            <Globe size={14} /> {busy === 'discover_public' ? 'Scanning Feeds…' : 'Scan Public Feeds'}
          </button>
          <button onClick={discoverGmail} disabled={busy !== ''}
            className="rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-sm px-3 py-2 flex items-center gap-1.5">
            <Search size={14} /> {busy === 'discover_gmail' ? 'Scanning Gmail…' : 'Discover from Gmail'}
          </button>
          <button onClick={() => setShowWeights(v => !v)}
            className={`rounded-lg border text-sm px-3 py-2 flex items-center gap-1.5 ${showWeights ? 'border-indigo-400 bg-indigo-500/20 text-indigo-200' : 'border-white/15 text-slate-300 hover:bg-white/5'}`}>
            <SlidersHorizontal size={14} /> Weights
          </button>
        </div>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{notice}</div>}

      {/* Transparent Weights Panel */}
      {showWeights && weights && (
        <div className="rounded-xl border border-white/10 bg-[#111827] p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-medium">Ranking Weights (auto-adjusted by your feedback)</h3>
            <button
              onClick={async () => { await api.post('/career/ranking/weights/reset'); await loadWeights(); await loadOpps() }}
              className="text-xs text-slate-400 hover:text-slate-200 underline"
            >
              Reset to defaults
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            {Object.entries(weights).map(([k, v]) => (
              <div key={k} className="rounded-lg border border-white/10 p-2.5 bg-white/[0.02]">
                <div className="text-[11px] text-slate-400">{k.replace('_', ' ')}</div>
                <div className="text-sm font-mono text-indigo-300 mt-0.5">{(v * 100).toFixed(1)}%</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Add / Paste JD Form */}
      {showAdd && (
        <form onSubmit={addManual} className="rounded-xl border border-indigo-500/30 bg-[#111827] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Add User-Provided JD or Synthetic Fixture</h3>
            <button type="button" onClick={() => setShowAdd(false)} className="text-xs text-slate-400">Cancel</button>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
            <input required value={formTitle} onChange={e => setFormTitle(e.target.value)} placeholder="Role Title *"
              className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input value={formCompany} onChange={e => setFormCompany(e.target.value)} placeholder="Organization / Company"
              className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input value={formLocation} onChange={e => setFormLocation(e.target.value)} placeholder="Location (or Remote)"
              className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input value={formUrl} onChange={e => setFormUrl(e.target.value)} placeholder="Application URL"
              className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <input type="date" value={formDeadline} onChange={e => setFormDeadline(e.target.value)}
              className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <select value={formSource} onChange={e => setFormSource(e.target.value as 'manual' | 'synthetic_fixture')}
              className="rounded-lg bg-slate-900 border border-white/10 px-3 py-2 text-sm outline-none">
              <option value="manual">Source: Manual / User JD</option>
              <option value="synthetic_fixture">Source: Synthetic Fixture</option>
            </select>
          </div>
          <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center">
            <input value={formEligibility} onChange={e => setFormEligibility(e.target.value)}
              placeholder="Stated eligibility (e.g. B.Tech 2027 AI/ML students)"
              className="flex-1 w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <label className="flex items-center gap-2 text-xs text-slate-300 whitespace-nowrap">
              <input type="checkbox" checked={formEligConfirmed} onChange={e => setFormEligConfirmed(e.target.checked)} />
              Eligibility explicitly confirmed
            </label>
          </div>
          <textarea rows={3} value={formDesc} onChange={e => setFormDesc(e.target.value)}
            placeholder="Paste full job description (skills like Python, PyTorch, LLMs, RAG, NLP, Computer Vision are extracted automatically)"
            className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
          <div className="flex justify-end">
            <button type="submit" disabled={busy !== ''}
              className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-sm px-4 py-2">
              {busy === 'add_manual' ? 'Saving…' : 'Save Opportunity'}
            </button>
          </div>
        </form>
      )}

      {/* Source & Status Filters */}
      <div className="flex flex-wrap gap-3 items-center text-xs">
        <div className="flex items-center gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
          {(['all', 'gmail', 'public_feed', 'manual', 'synthetic_fixture'] as const).map(s => (
            <button key={s} onClick={() => setSourceFilter(s)}
              className={`px-2.5 py-1 rounded ${sourceFilter === s ? 'bg-indigo-500/25 text-indigo-200' : 'text-slate-400 hover:text-slate-200'}`}>
              {s === 'all' ? 'All Sources' : s}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
          {(['all', 'discovered', 'shortlisted', 'applied', 'rejected'] as const).map(st => (
            <button key={st} onClick={() => setStatusFilter(st)}
              className={`px-2.5 py-1 rounded ${statusFilter === st ? 'bg-indigo-500/25 text-indigo-200' : 'text-slate-400 hover:text-slate-200'}`}>
              {st === 'all' ? 'All Statuses' : st}
            </button>
          ))}
        </div>
      </div>

      {/* Main Split Workspace */}
      <div className="grid lg:grid-cols-12 gap-5">
        {/* Left: Ranked Opportunities */}
        <section className="lg:col-span-5 space-y-3">
          {opps.length === 0 ? (
            <div className="rounded-xl border border-white/10 bg-[#111827] p-6 text-sm text-slate-500">
              No opportunities match your filters. Use <strong>+ Add / Paste JD</strong>, <strong>Scan Public Feeds</strong>, or <strong>Discover from Gmail</strong>.
            </div>
          ) : (
            <ul className="space-y-3 max-h-[75vh] overflow-y-auto pr-1">
              {opps.map((o) => {
                const srcClass = SOURCE_BADGE[o.source] || 'bg-white/5 text-slate-400 border-white/10'
                return (
                  <li key={o.id} onClick={() => selectOpportunity(o)}
                    className={`rounded-xl border p-4 cursor-pointer transition-colors ${
                      selected?.id === o.id
                        ? 'border-indigo-400/60 bg-indigo-500/10'
                        : 'border-white/10 bg-[#111827] hover:border-white/20'
                    }`}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-medium text-sm text-slate-100">{o.title}</div>
                        <div className="text-xs text-slate-400 mt-0.5">
                          {o.company || 'Organization unknown'} · {o.location || (o.remote ? 'Remote' : 'Location unknown')}
                        </div>
                      </div>
                      <span className="shrink-0 rounded-md bg-indigo-500/20 text-indigo-300 font-mono text-xs px-2 py-1">
                        {Math.round(o.score.total * 100)}%
                      </span>
                    </div>

                    <div className="flex flex-wrap gap-1.5 mt-2">
                      <span className={`text-[11px] px-1.5 py-0.5 rounded border ${srcClass}`}>
                        {o.source}
                      </span>
                      <EligibilityBadge eligible={o.score.eligible} />
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-white/5 text-slate-300 border border-white/10">
                        {o.application_status || 'discovered'}
                      </span>
                      {o.deadline && (
                        <span className="text-[11px] px-1.5 py-0.5 rounded bg-white/5 text-slate-400">
                          Due {o.deadline.slice(0, 10)}
                        </span>
                      )}
                    </div>

                    {/* Quick Shortlist / Reject / Feedback */}
                    <div className="flex flex-wrap gap-1.5 mt-3 pt-2 border-t border-white/5" onClick={e => e.stopPropagation()}>
                      <button onClick={() => handleFeedback(o, 'shortlisted')}
                        className="text-[11px] px-2 py-1 rounded bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-200 flex items-center gap-1">
                        <Star size={11} /> Shortlist
                      </button>
                      <button onClick={() => handleFeedback(o, 'rejected')}
                        className="text-[11px] px-2 py-1 rounded bg-red-500/15 hover:bg-red-500/25 text-red-300 flex items-center gap-1">
                        <XCircle size={11} /> Reject
                      </button>
                      <button onClick={() => handleFeedback(o, 'interested')}
                        className="text-[11px] px-2 py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 flex items-center gap-1">
                        <ThumbsUp size={11} /> +Boost
                      </button>
                      <button onClick={() => handleFeedback(o, 'not_interested')}
                        className="text-[11px] px-2 py-1 rounded bg-white/5 hover:bg-white/10 text-slate-300 flex items-center gap-1">
                        <ThumbsDown size={11} /> -Downrank
                      </button>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </section>

        {/* Right: Evaluation, Document Prep, Versions, Tracker & Follow-Up */}
        <section className="lg:col-span-7 space-y-4">
          {!selected ? (
            <div className="rounded-xl border border-white/10 bg-[#111827] p-6 text-sm text-slate-500">
              Select any opportunity on the left to inspect eligibility, skill gaps, uncertainties, tailor documents, or prepare a follow-up local draft.
            </div>
          ) : (
            <>
              {/* Evaluation & Eligibility Card */}
              <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
                <div className="flex items-start justify-between gap-2 flex-wrap">
                  <div>
                    <h3 className="text-base font-semibold text-slate-100">{selected.title}</h3>
                    <p className="text-xs text-slate-400">
                      {selected.company || 'Organization unknown'} · Source: <strong>{selected.source}</strong>
                      {selected.application_url && (
                        <> · <a href={selected.application_url} target="_blank" rel="noreferrer" className="text-indigo-400 underline">Posting link</a></>
                      )}
                    </p>
                  </div>
                  <EligibilityBadge eligible={selected.score.eligible} />
                </div>

                {selected.description && (
                  <p className="text-xs text-slate-300 whitespace-pre-wrap bg-white/[0.02] border border-white/5 rounded-lg p-3">
                    {selected.description}
                  </p>
                )}

                <div className="grid sm:grid-cols-2 gap-3 text-xs">
                  <div className="rounded-lg bg-emerald-500/5 border border-emerald-500/20 p-3 space-y-1">
                    <div className="font-medium text-emerald-300">Matching Skills & Reasons</div>
                    {selected.score.matching_skills.length > 0 && (
                      <div className="text-slate-200">Skills: {selected.score.matching_skills.join(', ')}</div>
                    )}
                    {selected.score.reasons.map((r, i) => <div key={i} className="text-emerald-200/80">+ {r}</div>)}
                    {selected.score.reasons.length === 0 && <div className="text-slate-500">No strong profile matches detected yet.</div>}
                  </div>

                  <div className="rounded-lg bg-amber-500/5 border border-amber-500/20 p-3 space-y-1">
                    <div className="font-medium text-amber-300 flex items-center gap-1">
                      <AlertTriangle size={12} /> Skill Gaps, Blockers & Uncertainties
                    </div>
                    {selected.score.missing_skills.length > 0 && (
                      <div className="text-amber-200">Skill gaps to close: {selected.score.missing_skills.join(', ')}</div>
                    )}
                    {selected.score.eligibility_blockers?.map((b, i) => <div key={`b${i}`} className="text-red-300">Blocker: {b}</div>)}
                    {selected.score.uncertainties?.map((u, i) => <div key={`u${i}`} className="text-amber-200/90">? {u}</div>)}
                    {selected.score.missing_fields?.map((m, i) => <div key={`m${i}`} className="text-slate-400">Missing: {m}</div>)}
                  </div>
                </div>
              </div>

              {/* Tailor Documents + Editable Preview + Versions */}
              <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
                <h3 className="font-medium flex items-center gap-2 text-sm">
                  <Sparkles size={15} className="text-indigo-400" /> Verified-Facts Document Tailoring (A14)
                </h3>
                <textarea value={jd} onChange={e => setJd(e.target.value)} rows={3}
                  placeholder="Optional JD override (defaults to listing description)"
                  className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none focus:border-indigo-400" />
                <div className="flex flex-wrap gap-2">
                  <button onClick={() => generateDoc('resume')} disabled={busy !== ''}
                    className="rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-xs px-3 py-2 flex items-center gap-1.5">
                    <FileText size={13} /> {busy === 'resume' ? 'Generating…' : 'Generate Tailored Resume (.docx)'}
                  </button>
                  <button onClick={() => generateDoc('cover-letter')} disabled={busy !== ''}
                    className="rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40 text-xs px-3 py-2 flex items-center gap-1.5">
                    <FileText size={13} /> {busy === 'cover-letter' ? 'Generating…' : 'Generate Cover Letter'}
                  </button>
                </div>

                {activeDoc && (
                  <div className="border-t border-white/10 pt-3 space-y-2">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="text-xs font-semibold text-indigo-200">
                        Preview & Edit — {activeDoc.title} (v{activeDoc.version})
                      </span>
                      <div className="flex items-center gap-2">
                        <button onClick={saveEditedVersion} disabled={busy !== ''}
                          className="text-xs px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-200 flex items-center gap-1">
                          <Save size={12} /> Save as New Version
                        </button>
                        <a href={`/api/documents/${activeDoc.id}/download?format=docx`}
                          className="text-xs px-2.5 py-1 rounded border border-white/15 text-slate-200 hover:bg-white/5 flex items-center gap-1">
                          <Download size={12} /> .docx
                        </a>
                        <a href={`/api/documents/${activeDoc.id}/download?format=md`}
                          className="text-xs px-2.5 py-1 rounded border border-white/15 text-slate-200 hover:bg-white/5 flex items-center gap-1">
                          <Download size={12} /> .md
                        </a>
                      </div>
                    </div>
                    <textarea rows={9} value={editedContent} onChange={e => setEditedContent(e.target.value)}
                      className="w-full rounded-lg bg-black/40 border border-white/10 p-3 text-xs font-mono text-slate-200 outline-none focus:border-indigo-400" />
                    <details>
                      <summary className="text-[11px] text-slate-400 cursor-pointer">Provenance (verified profile facts used)</summary>
                      <pre className="text-[10px] text-slate-400 mt-1 overflow-x-auto">{JSON.stringify(activeDoc.provenance, null, 2)}</pre>
                    </details>
                  </div>
                )}

                {versions.length > 0 && (
                  <div className="border-t border-white/10 pt-3">
                    <div className="text-xs font-medium text-slate-400 mb-2">Saved Versions for this Opportunity ({versions.length})</div>
                    <div className="flex flex-wrap gap-2">
                      {versions.map(v => (
                        <button key={v.id} onClick={() => { setActiveDoc(v); setEditedContent(v.content) }}
                          className={`text-xs px-2.5 py-1 rounded border ${activeDoc?.id === v.id ? 'border-indigo-400 bg-indigo-500/20 text-indigo-200' : 'border-white/10 text-slate-300 hover:bg-white/5'}`}>
                          {v.doc_type} v{v.version}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Application Status + Follow-Up Date + Local Follow-Up Draft */}
              <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
                <h3 className="font-medium flex items-center gap-2 text-sm">
                  <Calendar size={15} className="text-indigo-400" /> Application Tracker & Follow-Up Local Draft
                </h3>
                <div className="grid sm:grid-cols-2 gap-3 text-xs">
                  <label className="text-slate-400">
                    Status
                    <select value={trackStatus} onChange={e => setTrackStatus(e.target.value)}
                      className="mt-1 w-full rounded-lg bg-slate-900 border border-white/10 px-2.5 py-1.5 text-sm text-slate-100">
                      {APP_STATUSES.map(s => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </label>
                  <label className="text-slate-400">
                    Follow-up reminder date
                    <input type="date" value={trackFollowUp} onChange={e => setTrackFollowUp(e.target.value)}
                      className="mt-1 w-full rounded-lg bg-white/5 border border-white/10 px-2.5 py-1.5 text-sm text-slate-100" />
                  </label>
                </div>
                <textarea rows={2} value={trackNotes} onChange={e => setTrackNotes(e.target.value)}
                  placeholder="Application notes…"
                  className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-xs outline-none focus:border-indigo-400" />
                <div className="flex justify-end">
                  <button onClick={saveTracker} disabled={busy !== ''}
                    className="rounded-lg border border-white/15 hover:bg-white/5 text-xs px-3 py-1.5 text-slate-200">
                    Save Tracker
                  </button>
                </div>

                <div className="border-t border-white/10 pt-3 space-y-2">
                  <div className="text-xs text-slate-400">
                    Prepare follow-up message as a <strong>Local Draft (SQLite only, never auto-sent)</strong>:
                  </div>
                  <div className="grid sm:grid-cols-2 gap-2">
                    <input value={followupRecipient} onChange={e => setFollowupRecipient(e.target.value)}
                      placeholder="Recipient email (optional)"
                      className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-xs outline-none focus:border-indigo-400" />
                    <input value={followupNote} onChange={e => setFollowupNote(e.target.value)}
                      placeholder="Optional custom note (e.g. mention portfolio link)"
                      className="rounded-lg bg-white/5 border border-white/10 px-3 py-1.5 text-xs outline-none focus:border-indigo-400" />
                  </div>
                  <button onClick={prepareFollowUpDraft} disabled={busy !== ''}
                    className="rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-200 text-xs px-3 py-2 flex items-center gap-1.5">
                    <MailPlus size={13} /> {busy === 'followup' ? 'Saving Draft…' : 'Prepare Follow-up Local Draft'}
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  )
}
