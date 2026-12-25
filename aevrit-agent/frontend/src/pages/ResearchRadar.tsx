import { useCallback, useEffect, useState } from 'react'
import {
  api,
  type ArxivPreprintItem,
  type RagAskResponse,
  type ResearchBriefingItem,
  type StageOutreachResponse,
} from '../lib/api'
import { BorderBeam, RadialScoreGauge, SpotlightCard, useToast } from '../components/motion'
import {
  BookOpen,
  CheckCircle2,
  ExternalLink,
  FileText,
  Mail,
  MessageSquare,
  Radar,
  RefreshCw,
  Send,
  Sparkles,
  X,
} from 'lucide-react'

function formatRelativeAge(iso: string | null): string {
  if (!iso) return 'unknown age'
  const ts = new Date(iso).getTime()
  if (Number.isNaN(ts)) return 'unknown age'
  const diffHours = Math.max(0, Math.round((Date.now() - ts) / 36e5))
  if (diffHours < 1) return 'just now'
  if (diffHours < 48) return `${diffHours}h ago`
  const days = Math.round(diffHours / 24)
  return `${days}d ago`
}

export default function ResearchRadar({
  onOpenApprovals,
}: {
  onOpenApprovals?: () => void
}) {
  const { pushToast } = useToast()
  const [briefing, setBriefing] = useState<ResearchBriefingItem | null>(null)
  const [preprints, setPreprints] = useState<ArxivPreprintItem[]>([])
  const [loading, setLoading] = useState(true)
  const [scanning, setScanning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Filters
  const [minScore, setMinScore] = useState<number>(0)
  const [category, setCategory] = useState<string>('')
  const [indexedOnly, setIndexedOnly] = useState<boolean>(false)

  // Ask Paper (RAG) drawer
  const [ragPaper, setRagPaper] = useState<ArxivPreprintItem | null>(null)
  const [ragQuery, setRagQuery] = useState('')
  const [ragLoading, setRagLoading] = useState(false)
  const [ragResult, setRagResult] = useState<RagAskResponse | null>(null)

  // Inline email verification modal for 48h outreach
  const [verifyPaper, setVerifyPaper] = useState<ArxivPreprintItem | null>(null)
  const [verifyAuthorName, setVerifyAuthorName] = useState<string>('')
  const [emailInput, setEmailInput] = useState<string>('')
  const [emailChecked, setEmailChecked] = useState<boolean>(true)
  const [stagingId, setStagingId] = useState<number | null>(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const qs = new URLSearchParams()
      if (minScore > 0) qs.set('min_score', String(minScore))
      if (indexedOnly) qs.set('indexed_only', 'true')
      if (category.trim()) qs.set('category', category.trim())
      const [bRes, pRes] = await Promise.all([
        api.get<{ ok: boolean; briefing: ResearchBriefingItem | null }>(
          '/research-radar/briefings/latest'
        ),
        api.get<{ ok: boolean; preprints: ArxivPreprintItem[] }>(
          `/research-radar/preprints?${qs.toString()}`
        ),
      ])
      setBriefing(bRes.briefing || null)
      setPreprints(pRes.preprints || [])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load Research Radar data.')
    } finally {
      setLoading(false)
    }
  }, [minScore, indexedOnly, category])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const handleScan = async () => {
    setScanning(true)
    setError(null)
    setNotice(null)
    try {
      const res = await api.post<{
        ok: boolean
        fetch?: { within_lookback?: number }
        indexed_ids?: number[]
      }>('/research-radar/scan', { push_telegram: false })
      setNotice(
        `Scan complete: ${res.fetch?.within_lookback ?? 0} fresh preprints processed, ${res.indexed_ids?.length ?? 0} PDFs indexed.`
      )
      pushToast({
        title: 'arXiv Radar Scan Complete',
        description: `${res.fetch?.within_lookback ?? 0} preprints · ${res.indexed_ids?.length ?? 0} PDFs indexed.`,
        tone: 'success',
      })
      await loadData()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'arXiv radar scan failed.')
    } finally {
      setScanning(false)
    }
  }

  const handleAskRag = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!ragPaper || !ragQuery.trim()) return
    setRagLoading(true)
    setError(null)
    try {
      const res = await api.post<RagAskResponse>('/research-radar/ask', {
        query: ragQuery.trim(),
        arxiv_id: ragPaper.arxiv_id,
        top_k: 5,
      })
      setRagResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'RAG query failed.')
    } finally {
      setRagLoading(false)
    }
  }

  const handleStageOutreach = async (
    paper: ArxivPreprintItem,
    emailOverride?: string,
    verifyEmail?: boolean
  ) => {
    setStagingId(paper.id)
    setError(null)
    setNotice(null)
    try {
      const body = emailOverride
        ? { email_override: emailOverride.trim(), verify_email: Boolean(verifyEmail) }
        : {}
      const res = await api.post<StageOutreachResponse>(
        `/research-radar/preprints/${paper.id}/stage-outreach`,
        body
      )
      if (res.status === 'needs_email_verification') {
        setVerifyPaper(paper)
        setVerifyAuthorName(res.professor?.name || paper.authors[0] || 'Lead Author')
        setEmailInput(res.professor?.email || '')
        setEmailChecked(true)
        return
      }
      setVerifyPaper(null)
      if (res.status === 'already_staged') {
        setNotice(`Already staged for arXiv:${paper.arxiv_id} — open Approval Center to review.`)
        pushToast({ title: 'Outreach already staged', description: `arXiv:${paper.arxiv_id}`, tone: 'info' })
      } else {
        setNotice(
          `Staged 48h grounded outreach draft for arXiv:${paper.arxiv_id} in Approval Center (pending only).`
        )
        pushToast({ title: '48h Outreach Staged', description: `arXiv:${paper.arxiv_id} queued for review.`, tone: 'success' })
      }
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to stage 48h outreach.')
    } finally {
      setStagingId(null)
    }
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--obs-border)] bg-[var(--obs-surface)] text-cyan-300">
            <Radar size={20} />
          </div>
          <div>
            <h1 className="font-display text-lg font-semibold text-[var(--obs-text)]">
              Research Radar
            </h1>
            <p className="text-xs text-[var(--obs-text-muted)]">
              Daily arXiv preprints, local FTS5 PDF RAG, and 48-hour grounded professor outreach
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {onOpenApprovals && (
            <button
              type="button"
              onClick={onOpenApprovals}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--obs-border)] bg-[var(--obs-surface)] px-3 py-1.5 text-xs font-medium text-[var(--obs-text)] hover:bg-[var(--obs-interactive)] cursor-pointer"
            >
              <Mail size={14} /> Approval Center
            </button>
          )}
          <button
            type="button"
            onClick={handleScan}
            disabled={scanning}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500/20 px-3.5 py-1.5 text-xs font-medium text-cyan-200 ring-1 ring-cyan-400/40 hover:bg-cyan-500/30 disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw size={14} className={scanning ? 'animate-spin' : ''} />
            {scanning ? 'Scanning arXiv…' : 'Scan arXiv Now'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
          {error}
        </div>
      )}
      {notice && (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          <span>{notice}</span>
          {onOpenApprovals && (
            <button
              type="button"
              onClick={onOpenApprovals}
              className="underline hover:text-white cursor-pointer"
            >
              Open Approvals
            </button>
          )}
        </div>
      )}

      {/* Morning Research Briefing */}
      <BorderBeam active={Boolean(briefing)} tone="cyan" className="rounded-2xl">
        <SpotlightCard glowTone="cyan" className="border-0 p-5 rounded-[15px]">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles size={16} className="text-amber-300" />
            <h2 className="text-sm font-semibold text-[var(--obs-text)]">
              Morning Research Briefing
            </h2>
            {briefing?.briefing_date && (
              <span className="rounded bg-[var(--obs-interactive)] px-2 py-0.5 text-[10px] text-[var(--obs-text-muted)]">
                {briefing.briefing_date}
              </span>
            )}
          </div>
          {briefing?.model_used && (
            <span className="text-[10px] text-[var(--obs-text-muted)]">
              model: {briefing.model_used}
            </span>
          )}
        </div>
        {briefing ? (
          <div className="space-y-3">
            <p className="text-sm text-[var(--obs-text)]">{briefing.headline}</p>
            <ul className="space-y-2">
              {briefing.bullets.map((b, i) => (
                <li
                  key={`${b.arxiv_id}-${i}`}
                  className="flex items-start gap-2.5 rounded-lg border border-[var(--obs-border)]/70 bg-[var(--obs-bg)]/50 px-3 py-2 text-xs text-[var(--obs-text-secondary)]"
                >
                  <span className="mt-0.5 font-mono text-[10px] text-cyan-300">
                    {i + 1}.
                  </span>
                  <div className="flex-1">
                    <span className="text-[var(--obs-text)]">{b.text}</span>{' '}
                    <a
                      href={b.abs_url || `https://arxiv.org/abs/${b.arxiv_id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-0.5 font-mono text-[11px] text-cyan-300 hover:underline"
                    >
                      [{b.arxiv_id}] <ExternalLink size={10} />
                    </a>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="text-xs text-[var(--obs-text-muted)]">
            No briefing generated yet. Click <strong>Scan arXiv Now</strong> to fetch and rank the latest preprints.
          </p>
        )}
      </SpotlightCard>
      </BorderBeam>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--obs-border)] bg-[var(--obs-surface)] px-4 py-3 text-xs">
        <label className="flex items-center gap-2 text-[var(--obs-text-secondary)]">
          Min Score:
          <select
            value={minScore}
            onChange={(e) => setMinScore(Number(e.target.value))}
            className="rounded border border-[var(--obs-border)] bg-[var(--obs-bg)] px-2 py-1 text-xs text-[var(--obs-text)]"
          >
            <option value={0}>All</option>
            <option value={50}>50+</option>
            <option value={70}>70+</option>
            <option value={85}>85+</option>
          </select>
        </label>
        <label className="flex items-center gap-2 text-[var(--obs-text-secondary)]">
          Category:
          <input
            type="text"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            placeholder="e.g. cs.LG"
            className="w-28 rounded border border-[var(--obs-border)] bg-[var(--obs-bg)] px-2 py-1 text-xs text-[var(--obs-text)]"
          />
        </label>
        <label className="flex items-center gap-1.5 text-[var(--obs-text-secondary)] cursor-pointer">
          <input
            type="checkbox"
            checked={indexedOnly}
            onChange={(e) => setIndexedOnly(e.target.checked)}
          />
          PDF Indexed only
        </label>
        <span className="ml-auto text-[11px] text-[var(--obs-text-muted)]">
          {preprints.length} preprint{preprints.length === 1 ? '' : 's'}
        </span>
      </div>

      {/* Fresh Preprints List */}
      {loading ? (
        <div className="rounded-xl border border-[var(--obs-border)] bg-[var(--obs-surface)] p-8 text-center text-xs text-[var(--obs-text-muted)]">
          Loading preprints…
        </div>
      ) : preprints.length === 0 ? (
        <div className="rounded-xl border border-[var(--obs-border)] bg-[var(--obs-surface)] p-8 text-center text-xs text-[var(--obs-text-muted)]">
          No preprints match the current filters.
        </div>
      ) : (
        <div className="space-y-3">
          {preprints.map((p) => (
            <article
              key={p.id}
              className="rounded-xl border border-[var(--obs-border)] bg-[var(--obs-surface)] p-4 transition hover:border-cyan-500/40"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    {p.relevance_score != null ? (
                      <RadialScoreGauge score={p.relevance_score} size={36} strokeWidth={3.5} label="Relevance" />
                    ) : (
                      <span className="rounded px-2 py-0.5 font-mono-tech text-[10px] font-semibold bg-[var(--obs-interactive)] text-[var(--obs-text-muted)]">
                        Unscored
                      </span>
                    )}
                    <span className="font-mono text-[11px] text-[var(--obs-text-muted)]">
                      arXiv:{p.arxiv_id}{p.version}
                    </span>
                    <span className="text-[11px] text-[var(--obs-text-muted)]">
                      · {formatRelativeAge(p.published_at)}
                    </span>
                    {p.indexed && (
                      <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                        <FileText size={10} /> PDF Indexed
                      </span>
                    )}
                    {p.outreach_approval_id && (
                      <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-200">
                        <CheckCircle2 size={10} /> Staged
                      </span>
                    )}
                  </div>
                  <h3 className="text-sm font-semibold text-[var(--obs-text)]">{p.title}</h3>
                  <p className="text-[11px] text-[var(--obs-text-muted)]">
                    {p.authors.slice(0, 5).join(', ')}
                    {p.authors.length > 5 ? ` +${p.authors.length - 5} more` : ''}
                  </p>
                  {p.relevance_rationale && (
                    <p className="text-xs text-[var(--obs-text-secondary)]">
                      {p.relevance_rationale}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {p.categories.map((cat) => (
                      <span
                        key={cat}
                        className="rounded border border-[var(--obs-border)] px-1.5 py-0.5 text-[10px] text-[var(--obs-text-muted)]"
                      >
                        {cat}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="flex shrink-0 flex-col gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setRagPaper(p)
                      setRagQuery('')
                      setRagResult(null)
                    }}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--obs-border)] bg-[var(--obs-bg)] px-3 py-1.5 text-xs text-[var(--obs-text)] hover:bg-[var(--obs-interactive)] cursor-pointer"
                  >
                    <MessageSquare size={13} /> Ask Paper (RAG)
                  </button>
                  <button
                    type="button"
                    disabled={stagingId === p.id}
                    onClick={() => void handleStageOutreach(p)}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-500/20 px-3 py-1.5 text-xs font-medium text-indigo-200 ring-1 ring-indigo-400/35 hover:bg-indigo-500/30 disabled:opacity-50 cursor-pointer"
                  >
                    <Send size={13} />
                    {stagingId === p.id
                      ? 'Staging…'
                      : p.outreach_approval_id
                        ? 'View Staged'
                        : 'Stage 48h Outreach'}
                  </button>
                  {p.abs_url && (
                    <a
                      href={p.abs_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center justify-center gap-1 text-[11px] text-cyan-300 hover:underline"
                    >
                      <BookOpen size={11} /> arXiv Page
                    </a>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Ask Paper (RAG) Drawer */}
      {ragPaper && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
          <div className="flex h-full w-full max-w-lg flex-col border-l border-[var(--obs-border)] bg-[var(--obs-surface)] p-5">
            <div className="mb-3 flex items-start justify-between gap-2">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-cyan-300">
                  Grounded PDF RAG · arXiv:{ragPaper.arxiv_id}
                </div>
                <h3 className="text-sm font-semibold text-[var(--obs-text)]">{ragPaper.title}</h3>
              </div>
              <button
                type="button"
                onClick={() => setRagPaper(null)}
                className="rounded p-1 text-[var(--obs-text-muted)] hover:bg-[var(--obs-interactive)] cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleAskRag} className="mb-4 flex gap-2">
              <input
                type="text"
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                placeholder="Ask about method, dataset, or limitations…"
                className="flex-1 rounded-lg border border-[var(--obs-border)] bg-[var(--obs-bg)] px-3 py-2 text-xs text-[var(--obs-text)]"
              />
              <button
                type="submit"
                disabled={ragLoading}
                className="rounded-lg bg-cyan-500/20 px-3 py-2 text-xs font-medium text-cyan-200 ring-1 ring-cyan-400/40 hover:bg-cyan-500/30 disabled:opacity-50 cursor-pointer"
              >
                {ragLoading ? 'Asking…' : 'Ask'}
              </button>
            </form>
            <div className="flex-1 space-y-4 overflow-y-auto pr-1 text-xs">
              {ragResult ? (
                <>
                  <div className="rounded-lg border border-[var(--obs-border)] bg-[var(--obs-bg)] p-3 text-[var(--obs-text)] whitespace-pre-wrap">
                    {ragResult.answer}
                  </div>
                  {ragResult.citations.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] font-semibold text-[var(--obs-text-secondary)]">
                        Page-Cited Passages
                      </div>
                      {ragResult.citations.map((c, idx) => (
                        <div
                          key={`${c.page_number}-${c.chunk_index}-${idx}`}
                          className="rounded-lg border border-[var(--obs-border)]/70 bg-[var(--obs-bg)]/60 p-2.5 text-[11px] text-[var(--obs-text-secondary)]"
                        >
                          <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-cyan-300">
                            <span>
                              [{idx + 1}] p.{c.page_number} · chunk {c.chunk_index}
                            </span>
                            <span>score {c.score}</span>
                          </div>
                          <p>{c.snippet}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="text-[var(--obs-text-muted)]">
                  Ask a technical question to retrieve BM25/FTS5-grounded passages with exact page numbers.
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Email Verification Modal (never fabricates emails) */}
      {verifyPaper && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md space-y-4 rounded-xl border border-[var(--obs-border)] bg-[var(--obs-surface)] p-5">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-sm font-semibold text-[var(--obs-text)]">
                  Verify Author Institutional Email
                </h3>
                <p className="text-xs text-[var(--obs-text-muted)]">
                  No verified email found for <strong>{verifyAuthorName}</strong> (arXiv:{verifyPaper.arxiv_id}).
                  Enter it manually to stage the draft.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setVerifyPaper(null)}
                className="rounded p-1 text-[var(--obs-text-muted)] hover:bg-[var(--obs-interactive)] cursor-pointer"
              >
                <X size={16} />
              </button>
            </div>
            <input
              type="email"
              value={emailInput}
              onChange={(e) => setEmailInput(e.target.value)}
              placeholder="professor@university.edu"
              className="w-full rounded-lg border border-[var(--obs-border)] bg-[var(--obs-bg)] px-3 py-2 text-xs text-[var(--obs-text)]"
            />
            <label className="flex items-center gap-2 text-xs text-[var(--obs-text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={emailChecked}
                onChange={(e) => setEmailChecked(e.target.checked)}
              />
              I verified this institutional email address
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setVerifyPaper(null)}
                className="rounded-lg border border-[var(--obs-border)] px-3 py-1.5 text-xs text-[var(--obs-text)] cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!emailInput.trim() || stagingId === verifyPaper.id}
                onClick={() => void handleStageOutreach(verifyPaper, emailInput, emailChecked)}
                className="rounded-lg bg-indigo-500/20 px-3 py-1.5 text-xs font-medium text-indigo-200 ring-1 ring-indigo-400/40 hover:bg-indigo-500/30 disabled:opacity-50 cursor-pointer"
              >
                Stage Draft
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
