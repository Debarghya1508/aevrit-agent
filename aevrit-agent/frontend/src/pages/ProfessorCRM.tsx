/** Professor Outreach CRM — live discovery, verified papers, manual email verification, draft staging, 30-day cooldown & follow-up badges. */
import { useCallback, useEffect, useState } from 'react'
import {
  api,
  generatePrepDossier,
  type PaperSourceData,
  type ProfCrmSummary,
  type ProfDiscoverResult,
  type ProfessorContactData,
} from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  Input,
  LoadingState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
} from '../components/ui'
import {
  BookOpen,
  CheckCircle2,
  Clock,
  ExternalLink,
  GraduationCap,
  Mail,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
} from 'lucide-react'

export default function ProfessorCRM() {
  const [crm, setCrm] = useState<ProfCrmSummary | null>(null)
  const [selected, setSelected] = useState<ProfessorContactData | null>(null)
  const [papers, setPapers] = useState<PaperSourceData[]>([])
  const [loading, setLoading] = useState(false)
  const [discovering, setDiscovering] = useState(false)
  const [stagingId, setStagingId] = useState<number | null>(null)
  const [preppingId, setPreppingId] = useState<number | null>(null)
  const [savingEmail, setSavingEmail] = useState(false)
  const [emailInput, setEmailInput] = useState('')
  const [notesInput, setNotesInput] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [err, setErr] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [warnings, setWarnings] = useState<string[]>([])

  const loadCrm = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const data = await api.get<ProfCrmSummary>('/prof-outreach/crm')
      setCrm(data)
      if (selected) {
        const fresh = data.professors.find((p) => p.id === selected.id) || null
        setSelected(fresh)
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [selected])

  useEffect(() => {
    void loadCrm()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const selectProfessor = async (prof: ProfessorContactData) => {
    setSelected(prof)
    setEmailInput(prof.email || '')
    setNotesInput(prof.notes || '')
    setPapers([])
    try {
      const res = await api.get<{ papers: PaperSourceData[] }>(`/prof-outreach/professors/${prof.id}/papers`)
      setPapers(res.papers || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const runDiscovery = async () => {
    setDiscovering(true)
    setErr(null)
    setSuccess(null)
    setWarnings([])
    try {
      const res = await api.post<ProfDiscoverResult>('/prof-outreach/discover', { per_source_limit: 5 })
      setSuccess(
        `Discovery finished: ${res.discovered_professors} new professor(s), ${res.new_papers} new verified paper(s) from ${res.sources_queried.join(', ') || 'none'}.`
      )
      if (res.warnings?.length) setWarnings(res.warnings)
      await loadCrm()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setDiscovering(false)
    }
  }

  const saveProfessorDetails = async () => {
    if (!selected) return
    setSavingEmail(true)
    setErr(null)
    setSuccess(null)
    try {
      const updated = await api.patch<ProfessorContactData>(`/prof-outreach/professors/${selected.id}`, {
        email: emailInput.trim(),
        email_verified: emailInput.trim().length > 0,
        notes: notesInput,
      })
      setSelected(updated)
      setSuccess(`Updated contact details for ${updated.name}.`)
      await loadCrm()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setSavingEmail(false)
    }
  }

  const stageDraft = async (prof: ProfessorContactData) => {
    setStagingId(prof.id)
    setErr(null)
    setSuccess(null)
    try {
      const res = await api.post<{ approval: { id: string }; model_used: string; attachment_warning?: string | null }>(
        '/prof-outreach/draft',
        { professor_id: prof.id }
      )
      const warnNote = res.attachment_warning ? ` (${res.attachment_warning})` : ''
      setSuccess(
        `Staged draft for ${prof.name} in Approval Center (id=${res.approval.id.slice(0, 8)}, model=${res.model_used})${warnNote}.`
      )
      await loadCrm()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setStagingId(null)
    }
  }

  const professors = (crm?.professors || []).filter((p) =>
    statusFilter === 'all' ? true : p.status === statusFilter
  )

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Professor CRM"
        subtitle="Academic outreach pipeline backed by verified OpenAlex, Semantic Scholar, and arXiv citations."
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone="ok" dot>
              30-Day Cooldown Guard Active
            </StatusBadge>
            <Button variant="secondary" size="sm" onClick={() => void loadCrm()} loading={loading}>
              <RefreshCw size={13} /> Refresh
            </Button>
            <Button variant="primary" size="sm" onClick={() => void runDiscovery()} loading={discovering}>
              <Search size={13} /> Run Discovery
            </Button>
          </div>
        }
      />

      {err && (
        <Banner tone="error" onDismiss={() => setErr(null)}>
          {err}
        </Banner>
      )}
      {success && (
        <Banner tone="success" onDismiss={() => setSuccess(null)}>
          {success}
        </Banner>
      )}
      {warnings.length > 0 && (
        <Banner tone="warn" onDismiss={() => setWarnings([])}>
          <ul className="list-disc pl-4 space-y-0.5">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </Banner>
      )}

      {/* Summary metrics */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Panel className="p-4">
          <div className="text-[11px] text-[var(--obs-text-muted)]">Total Faculty</div>
          <div className="mt-1 font-mono-tech text-xl font-semibold text-[var(--obs-text)]">{crm?.total ?? 0}</div>
        </Panel>
        <Panel className="p-4">
          <div className="text-[11px] text-[var(--obs-text-muted)]">Missing Email</div>
          <div className="mt-1 font-mono-tech text-xl font-semibold text-[var(--obs-warn)]">{crm?.missing_email ?? 0}</div>
        </Panel>
        <Panel className="p-4">
          <div className="text-[11px] text-[var(--obs-text-muted)]">Cooldown Active</div>
          <div className="mt-1 font-mono-tech text-xl font-semibold text-[var(--obs-cyan)]">{crm?.cooldown_active ?? 0}</div>
        </Panel>
        <Panel className="p-4">
          <div className="text-[11px] text-[var(--obs-text-muted)]">Follow-up Due</div>
          <div className="mt-1 font-mono-tech text-xl font-semibold text-[var(--obs-ok)]">{crm?.followup_due ?? 0}</div>
        </Panel>
      </div>

      {/* Filter bar */}
      <div className="flex flex-wrap gap-2">
        {['all', 'discovered', 'drafted', 'contacted', 'replied'].map((st) => (
          <Button
            key={st}
            size="sm"
            variant={statusFilter === st ? 'primary' : 'ghost'}
            onClick={() => setStatusFilter(st)}
          >
            {st.charAt(0).toUpperCase() + st.slice(1)}
          </Button>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Professor list */}
        <Panel className="lg:col-span-5">
          <PanelHeader
            title="Discovered Faculty"
            subtitle="Click a row to inspect verified papers, edit email, or stage a draft."
            icon={<GraduationCap size={15} className="text-[var(--obs-cyan)]" />}
          />
          {loading && !crm ? (
            <div className="p-6">
              <LoadingState label="Loading professors…" />
            </div>
          ) : professors.length === 0 ? (
            <div className="p-8">
              <EmptyState
                icon={<ShieldCheck size={24} className="text-[var(--obs-ok)]" />}
                title="No professors yet"
                description="Click 'Run Discovery' to query OpenAlex, Semantic Scholar, and arXiv using data/user_profile.yaml."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--obs-line-subtle)] max-h-[560px] overflow-y-auto">
              {professors.map((prof) => {
                const active = selected?.id === prof.id
                return (
                  <button
                    key={prof.id}
                    type="button"
                    onClick={() => void selectProfessor(prof)}
                    className={`w-full text-left p-4 transition-colors hover:bg-[var(--obs-elevated)] ${
                      active ? 'bg-[var(--obs-elevated)] border-l-2 border-[var(--obs-cyan)]' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-medium text-sm text-[var(--obs-text)]">{prof.name}</div>
                        <div className="text-xs text-[var(--obs-text-muted)]">
                          {prof.institution || 'Unknown institution'} · {prof.paper_count} paper(s)
                        </div>
                      </div>
                      <StatusBadge
                        tone={
                          prof.status === 'contacted' || prof.status === 'replied'
                            ? 'ok'
                            : prof.status === 'drafted'
                              ? 'accent'
                              : 'neutral'
                        }
                      >
                        {prof.status}
                      </StatusBadge>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {prof.email ? (
                        <StatusBadge tone={prof.email_verified ? 'ok' : 'warn'}>
                          {prof.email_verified ? 'Email Verified' : 'Unverified Email'}
                        </StatusBadge>
                      ) : (
                        <StatusBadge tone="warn">Email Missing</StatusBadge>
                      )}
                      {prof.cooldown_active && (
                        <StatusBadge tone="accent">
                          <Clock size={10} className="mr-1 inline" />
                          Cooldown until {prof.cooldown_until?.slice(0, 10)}
                        </StatusBadge>
                      )}
                      {prof.cooldown_active && prof.cooldown_until && (() => {
                        const msLeft = Math.max(0, new Date(prof.cooldown_until).getTime() - Date.now())
                        const daysLeft = Math.ceil(msLeft / 86_400_000)
                        const pct = Math.min(100, Math.max(4, ((30 - Math.min(30, daysLeft)) / 30) * 100))
                        return (
                          <div className="mt-2 w-full space-y-1">
                            <div className="flex items-center justify-between font-mono-tech text-[10px] text-[var(--obs-text-muted)]">
                              <span>30-day cooldown</span>
                              <span className="tabular-nums">{daysLeft}d remaining</span>
                            </div>
                            <div className="h-1 w-full overflow-hidden rounded-full bg-[var(--obs-interactive)]">
                              <div
                                className="h-full rounded-full bg-gradient-to-r from-[var(--obs-cyan)] to-[var(--obs-indigo)] transition-all duration-500"
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </div>
                        )
                      })()}
                      {prof.followup_due && (
                        <StatusBadge tone="ok">Follow-up Due</StatusBadge>
                      )}
                    </div>
                  </button>
                )
              })}
            </div>
          )}
        </Panel>

        {/* Detail pane */}
        <Panel className="lg:col-span-7">
          <PanelHeader
            title={selected ? selected.name : 'Select a Professor'}
            subtitle={
              selected
                ? `${selected.institution || 'Unknown institution'}${selected.last_thread_id ? ` · Thread ${selected.last_thread_id}` : ''}`
                : 'Inspect verbatim papers, verify institutional email, and stage a citation-grounded draft.'
            }
            icon={<BookOpen size={15} className="text-[var(--obs-cyan)]" />}
            actions={
              selected ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={preppingId === selected.id}
                    onClick={async () => {
                      setPreppingId(selected.id)
                      setErr(null)
                      setSuccess(null)
                      try {
                        const r = await generatePrepDossier({
                          dossier_type: 'lab_meeting',
                          professor_id: selected.id,
                          stage_calendar: true,
                        })
                        setSuccess(
                          `Lab-meeting Prep Dossier #${r.dossier.id} ready (${r.dossier.calendar_approval_ids.length} Calendar approval(s) staged). Open Prep Dossiers to review.`
                        )
                      } catch (e) {
                        setErr(e instanceof Error ? e.message : String(e))
                      } finally {
                        setPreppingId(null)
                      }
                    }}
                  >
                    <BookOpen size={13} /> Generate Lab Prep
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    loading={stagingId === selected.id}
                    disabled={!selected.email || selected.cooldown_active || selected.paper_count === 0}
                    onClick={() => void stageDraft(selected)}
                  >
                    <Send size={13} /> Stage Draft
                  </Button>
                </div>
              ) : null
            }
          />
          {!selected ? (
            <div className="p-8">
              <EmptyState
                icon={<Mail size={24} className="text-[var(--obs-text-muted)]" />}
                title="No faculty selected"
                description="Choose a professor on the left to verify their institutional email and inspect stored paper citations."
              />
            </div>
          ) : (
            <div className="space-y-5 p-5">
              {/* Manual email verification */}
              <div className="space-y-3 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[var(--obs-text)]">Institutional Email Verification</span>
                  {selected.email_verified ? (
                    <StatusBadge tone="ok">
                      <CheckCircle2 size={11} className="mr-1 inline" /> Verified
                    </StatusBadge>
                  ) : (
                    <StatusBadge tone="warn">Manual verification required</StatusBadge>
                  )}
                </div>
                <div className="flex gap-2">
                  <Input
                    type="email"
                    value={emailInput}
                    onChange={(e) => setEmailInput(e.target.value)}
                    placeholder="professor@institute.ac.in (never auto-guessed)"
                  />
                  <Button variant="secondary" size="sm" loading={savingEmail} onClick={() => void saveProfessorDetails()}>
                    Verify & Save
                  </Button>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Notes</label>
                  <Input
                    type="text"
                    value={notesInput}
                    onChange={(e) => setNotesInput(e.target.value)}
                    placeholder="Research fit notes, lab link, etc."
                  />
                </div>
                {(selected.cooldown_until || selected.followup_due_at) && (
                  <div className="flex flex-wrap gap-3 text-[11px] text-[var(--obs-text-muted)]">
                    {selected.cooldown_until && (
                      <span>Cooldown until: <strong className="text-[var(--obs-text)]">{selected.cooldown_until.slice(0, 10)}</strong></span>
                    )}
                    {selected.followup_due_at && (
                      <span>Follow-up due: <strong className="text-[var(--obs-text)]">{selected.followup_due_at.slice(0, 10)}</strong></span>
                    )}
                  </div>
                )}
              </div>

              {/* Verified papers */}
              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--obs-text-muted)]">
                  Verified Paper Sources ({papers.length})
                </h4>
                {papers.length === 0 ? (
                  <p className="text-xs text-[var(--obs-text-muted)]">No papers stored for this contact.</p>
                ) : (
                  <div className="space-y-2.5 max-h-[320px] overflow-y-auto pr-1">
                    {papers.map((p) => (
                      <div
                        key={p.id}
                        className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)] p-3"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="text-sm font-medium text-[var(--obs-text)]">{p.title}</div>
                          <StatusBadge tone="accent">{p.source_api}</StatusBadge>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-[var(--obs-text-muted)]">
                          <span>{p.year || 'n.d.'}</span>
                          {p.venue && <span>· {p.venue}</span>}
                          <span className="font-mono-tech truncate max-w-[200px]">{p.external_id}</span>
                          {p.url && (
                            <a
                              href={p.url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-0.5 text-[var(--obs-cyan)] hover:underline"
                            >
                              Link <ExternalLink size={10} />
                            </a>
                          )}
                        </div>
                        {p.abstract_snippet && (
                          <p className="mt-1.5 text-xs text-[var(--obs-text-secondary)] line-clamp-3">
                            {p.abstract_snippet}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}
