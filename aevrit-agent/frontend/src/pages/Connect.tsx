/** Aevrit Connect — Genuine integration statuses & companion workflows (local drafts only). */
import { useCallback, useEffect, useState } from 'react'
import { api, type GmailStatus } from '../lib/api'
import {
  Banner,
  Button,
  Input,
  PageHeader,
  Panel,
  PanelHeader,
  Select,
  StatusBadge,
  Textarea,
  EmptyState,
} from '../components/ui'
import {
  Calendar as CalIcon,
  Copy,
  Mail,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  UserPlus,
} from 'lucide-react'

interface PlatformStatus {
  connected: boolean
  status: string
  blocker?: string
  account?: { username?: string; name?: string; account_type?: string }
}

interface CalendarStatus {
  connected: boolean
  account_email?: string
  writes_enabled?: boolean
  can_write_events?: boolean
}

interface LinkedInItem {
  id?: number
  jobTitle: string
  company: string
  draft: string
  created: string
}

function statusBadgeTone(connected: boolean, status?: string): 'ok' | 'warn' | 'accent' | 'neutral' {
  if (connected) return 'ok'
  if (status === 'authorization_required') return 'warn'
  if (status === 'companion_only' || status === 'sandbox') return 'accent'
  return 'neutral'
}

function formatDate(d: string): string {
  const dt = new Date(d)
  return dt.toLocaleDateString() + ' ' + dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

export default function Connect() {
  const activeTab = 'linkedin' as const
  const [statuses, setStatuses] = useState<Record<string, PlatformStatus>>({})
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null)
  const [loadingStatus, setLoadingStatus] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // LinkedIn companion state
  const [liTitle, setLiTitle] = useState('')
  const [liCompany, setLiCompany] = useState('')
  const [liDesc, setLiDesc] = useState('')
  const [liTone, setLiTone] = useState<'professional' | 'warm' | 'direct'>('professional')
  const [liAnalysis, setLiAnalysis] = useState<{
    extracted_skills: string[]
    matching_skills: string[]
    missing_skills: string[]
  } | null>(null)
  const [liOutreachDraft, setLiOutreachDraft] = useState('')
  const [liHistory, setLiHistory] = useState<LinkedInItem[]>([])

  const [oauthCallbackUrl, setOauthCallbackUrl] = useState('')
  const [postText, setPostText] = useState('')
  const [postVisibility, setPostVisibility] = useState<'PUBLIC' | 'CONNECTIONS'>('CONNECTIONS')
  const [postBusy, setPostBusy] = useState(false)

  const requestPostReview = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!postText.trim() || postBusy) return
    setPostBusy(true); setErr(null); setNotice(null)
    try {
      await api.post('/connect/linkedin/post', { commentary: postText, visibility: postVisibility })
      setNotice('Post submitted for review. Open Approval Centre to inspect and decide; it has not been published.')
    } catch (error) { setErr(error instanceof Error ? error.message : 'Could not prepare post review. Open Approval Centre and authenticate first.') }
    finally { setPostBusy(false) }
  }

  const loadAll = useCallback(async () => {
    setLoadingStatus(true)
    const [gmRes, calRes, liRes, integRes] = await Promise.allSettled([
      api.get<GmailStatus>('/gmail/auth/status'),
      api.get<CalendarStatus>('/calendar/auth/status'),
      api.get<{ history: LinkedInItem[] }>('/connect/linkedin/history'),
      api.get<Record<string, PlatformStatus>>('/integrations'),
    ])
    const integ = integRes.status === 'fulfilled' ? integRes.value : {}
    if (integRes.status === 'fulfilled') setStatuses(integRes.value)
    if (liRes.status === 'fulfilled') setLiHistory(liRes.value.history || [])

    const gm = gmRes.status === 'fulfilled' ? gmRes.value : null
    const cal = calRes.status === 'fulfilled' ? calRes.value : null
    setGmail(gm?.connected ? gm : ((integ.gmail as unknown as GmailStatus) || gm || { connected: false }))
    setCalendar(cal?.connected ? cal : ((integ.calendar as unknown as CalendarStatus) || cal || { connected: false }))

    if (gmRes.status === 'rejected' && calRes.status === 'rejected' && integRes.status === 'rejected') {
      const reason = integRes.reason
      setErr(reason instanceof Error ? reason.message : String(reason))
    }
    setLoadingStatus(false)
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  // --- LinkedIn Handlers ---
  const handleLiAnalyze = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!liTitle.trim() || !liDesc.trim()) return
    setErr(null)
    setNotice(null)
    try {
      const res = await api.post<{
        extracted_skills: string[]
        matching_skills: string[]
        missing_skills: string[]
        outreach_draft: string
      }>('/connect/linkedin/analyze', {
        title: liTitle.trim(),
        company: liCompany.trim() || 'Hiring Team',
        description: liDesc.trim(),
        tone: liTone,
      })
      setLiAnalysis({
        extracted_skills: res.extracted_skills,
        matching_skills: res.matching_skills,
        missing_skills: res.missing_skills,
      })
      setLiOutreachDraft(res.outreach_draft)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleLiSave = async () => {
    if (!liOutreachDraft.trim()) return
    setErr(null)
    setNotice(null)
    try {
      await api.post('/connect/linkedin/history', {
        jobTitle: liTitle.trim() || 'Role',
        company: liCompany.trim() || 'Company',
        draft: liOutreachDraft.trim(),
        created: new Date().toISOString(),
      })
      setNotice('Saved LinkedIn outreach draft locally (no automated messaging).')
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleLiDelete = async (id?: number) => {
    if (!id) return
    try {
      await api.del(`/connect/linkedin/history/${id}`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const currentStatus = statuses[activeTab]

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Integrations & Connect"
        subtitle="Genuine connection states across Google and social platforms. Companion drafts stay local in SQLite and are never auto-sent."
        actions={
          <Button variant="secondary" size="sm" onClick={() => void loadAll()}>
            <RefreshCw size={13} /> Refresh Status
          </Button>
        }
      />

      {/* Genuine Integration Overview Matrix */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Panel className="p-3.5 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[var(--obs-text)] flex items-center gap-1.5 truncate">
              <Mail size={13} className="text-[var(--obs-cyan)] shrink-0" /> Gmail
            </span>
            <StatusBadge
              tone={gmail === null && loadingStatus ? 'neutral' : gmail?.connected ? 'ok' : 'warn'}
              dot
              className="shrink-0"
            >
              {gmail === null && loadingStatus ? 'checking' : gmail?.connected ? 'connected' : 'offline'}
            </StatusBadge>
          </div>
          <div className="mt-2 truncate text-[11px] text-[var(--obs-text-secondary)]">
            {gmail === null && loadingStatus ? 'Checking status…' : gmail?.connected ? gmail.email : 'OAuth required'}
          </div>
        </Panel>

        <Panel className="p-3.5 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[var(--obs-text)] flex items-center gap-1.5 truncate">
              <CalIcon size={13} className="text-[var(--obs-cool)] shrink-0" /> Calendar
            </span>
            <StatusBadge
              tone={calendar === null && loadingStatus ? 'neutral' : calendar?.connected ? 'ok' : 'warn'}
              dot
              className="shrink-0"
            >
              {calendar === null && loadingStatus ? 'checking' : calendar?.connected ? (calendar.can_write_events ? 'write enabled' : 'read-only') : 'offline'}
            </StatusBadge>
          </div>
          <div className="mt-2 truncate text-[11px] text-[var(--obs-text-secondary)]">
            {calendar === null && loadingStatus
              ? 'Checking status…'
              : calendar?.connected
                ? calendar.account_email || 'Read-only scope'
                : 'OAuth required'}
          </div>
        </Panel>

        {(['linkedin'] as const).map((plat) => {
          const st = statuses[plat]
          return (
            <button
              key={plat}
              type="button"
              className={`aevrit-panel min-w-0 p-3.5 text-left transition-colors cursor-pointer ${
                activeTab === plat ? 'border-[var(--obs-cyan)]/40 bg-[var(--obs-interactive)]' : 'hover:border-[var(--obs-line-strong)]'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium capitalize text-[var(--obs-text)] truncate">{plat}</span>
                <StatusBadge tone={statusBadgeTone(!!st?.connected, st?.status)} dot className="shrink-0">
                  {st?.connected ? 'connected' : st?.status === 'companion_only' ? 'companion' : st?.status || 'offline'}
                </StatusBadge>
              </div>
              <div className="mt-2 truncate text-[11px] text-[var(--obs-text-secondary)]">
                {st?.connected ? st.account?.name || st.account?.username || 'Authorized' : 'Companion drafts active'}
              </div>
            </button>
          )
        })}
      </div>

      {/* Truthful Status Banner */}
      <Banner
        tone={
          currentStatus?.connected
            ? 'success'
            : currentStatus?.status === 'authorization_required'
              ? 'warn'
              : 'info'
        }
      >
        <div className="space-y-1 text-xs">
          <div>
            <strong>
              Status:{' '}
              {currentStatus?.connected
                ? `Connected (${currentStatus.status})`
                : currentStatus?.status || 'disconnected'}
            </strong>
            {currentStatus?.blocker && <span> — {currentStatus.blocker}</span>}
          </div>
          {currentStatus?.connected && activeTab === 'linkedin' && currentStatus.account && (
            <div className="text-[var(--obs-ok)]">Connected as {currentStatus.account.name}</div>
          )}
          {activeTab === 'linkedin' && !currentStatus?.connected && (
            <div>
              Official API requires LinkedIn Developer App with &ldquo;Share on LinkedIn&rdquo; (
              <code className="font-mono-tech">w_member_social</code>) + OpenID Connect. Job
              scraping, InMail, and automated connection requests are not implemented.
            </div>
          )}
        </div>
      </Banner>

      {/* OAuth Connect Controls (LinkedIn) */}
      {(
        <Panel className="p-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <Button
              variant="primary"
              size="sm"
              onClick={async () => {
                setErr(null)
                setNotice(null)
                try {
                  const r = await api.get<{ authorization_url: string }>(`/connect/${activeTab}/auth/start`)
                  window.open(r.authorization_url, '_blank')
                  setNotice(
                    `Opened LinkedIn OAuth consent in a new tab. Complete consent, then paste the redirected localhost URL.`
                  )
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                }
              }}
            >
              Connect LinkedIn
            </Button>
            <Input
              value={oauthCallbackUrl}
              onChange={(e) => setOauthCallbackUrl(e.target.value)}
              placeholder="Paste redirected http://localhost:8766/callback?code=…&state=… URL"
              aria-label="OAuth callback redirect URL"
              className="flex-1 text-xs"
            />
            <Button
              variant="success"
              size="sm"
              disabled={!oauthCallbackUrl.trim()}
              onClick={async () => {
                setErr(null)
                setNotice(null)
                try {
                  const u = new URL(oauthCallbackUrl.trim())
                  const code = u.searchParams.get('code')
                  const state = u.searchParams.get('state')
                  if (!code || !state) {
                    throw new Error('Redirect URL must contain code & state parameters')
                  }
                  await api.post(`/connect/${activeTab}/auth/callback`, { code, state })
                  setOauthCallbackUrl('')
                  setNotice(`LinkedIn connected. Token stored locally (ACL-hardened).`)
                  await loadAll()
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                }
              }}
            >
              Complete Connection
            </Button>
            {currentStatus?.connected && (
              <Button
                variant="danger"
                size="sm"
                onClick={async () => {
                  try {
                    await api.del(`/connect/${activeTab}/auth`)
                    await loadAll()
                  } catch (e) {
                    setErr(e instanceof Error ? e.message : String(e))
                  }
                }}
              >
                Disconnect
              </Button>
            )}
          </div>
        </Panel>
      )}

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

      <Panel>
        <PanelHeader title="Prepare LinkedIn Post" subtitle="Review the exact text, account and audience in Approval Centre before publication." />
        <form onSubmit={requestPostReview} className="space-y-3 p-5">
          <Textarea aria-label="LinkedIn post text" placeholder="Write your LinkedIn post…" maxLength={3000} value={postText} onChange={(event) => setPostText(event.target.value)} />
          <Select aria-label="LinkedIn post audience" value={postVisibility} onChange={(event) => setPostVisibility(event.target.value as 'PUBLIC' | 'CONNECTIONS')}><option value="CONNECTIONS">Connections</option><option value="PUBLIC">Public</option></Select>
          <Button type="submit" disabled={!postText.trim() || postBusy} loading={postBusy}>Prepare for review</Button>
          <p className="text-xs text-[var(--obs-text-muted)]">Start a session in Approval Centre first. Preparing a post does not publish it; later edits here do not change the submitted copy.</p>
        </form>
      </Panel>

      {/* LINKEDIN */}
      {activeTab === 'linkedin' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <Panel>
            <PanelHeader title="Pasted LinkedIn Job Analysis & Outreach Draft" />
            <form onSubmit={handleLiAnalyze} className="space-y-3 p-5">
              <div className="grid gap-2 sm:grid-cols-3">
                <Input
                  required
                  value={liTitle}
                  onChange={(e) => setLiTitle(e.target.value)}
                  placeholder="Role Title *"
                  aria-label="LinkedIn role title"
                />
                <Input
                  value={liCompany}
                  onChange={(e) => setLiCompany(e.target.value)}
                  placeholder="Company"
                  aria-label="LinkedIn company"
                />
                <Select
                  value={liTone}
                  onChange={(e) => setLiTone(e.target.value as typeof liTone)}
                  aria-label="Outreach tone"
                >
                  <option value="professional">Professional</option>
                  <option value="warm">Warm</option>
                  <option value="direct">Direct</option>
                </Select>
              </div>
              <Textarea
                required
                rows={4}
                value={liDesc}
                onChange={(e) => setLiDesc(e.target.value)}
                placeholder="Paste the job description text here (never scraped automatically)…"
                aria-label="LinkedIn job description"
              />
              <Button type="submit" variant="primary" size="sm">
                <Sparkles size={13} /> Analyze JD & Draft Outreach
              </Button>

              {liAnalysis && (
                <Panel className="p-3 bg-[var(--obs-canvas)] border-[var(--obs-line)]">
                  <div>
                    <span className="text-[var(--obs-text-muted)]">Extracted skills:</span>{' '}
                    {liAnalysis.extracted_skills.join(', ') || 'None detected'}
                  </div>
                  <div className="mt-1 text-[var(--obs-ok)]">
                    Matching verified skills: {liAnalysis.matching_skills.join(', ') || 'None'}
                  </div>
                  <div className="mt-1 text-[var(--obs-warn)]">
                    Skill gaps: {liAnalysis.missing_skills.join(', ') || 'None'}
                  </div>
                </Panel>
              )}

              <Textarea
                rows={5}
                value={liOutreachDraft}
                onChange={(e) => setLiOutreachDraft(e.target.value)}
                placeholder="Editable recruiter/networking outreach draft…"
                aria-label="Editable LinkedIn outreach draft"
              />
              <div className="flex gap-2">
                <Button variant="success" size="sm" onClick={() => void handleLiSave()} disabled={!liOutreachDraft.trim()}>
                  <Save size={13} /> Save Outreach Draft
                </Button>
                <Button variant="secondary" size="sm" onClick={() => void navigator.clipboard.writeText(liOutreachDraft)} disabled={!liOutreachDraft.trim()}>
                  <Copy size={13} /> Copy
                </Button>
              </div>
            </form>
          </Panel>

          <Panel>
            <PanelHeader title={`Saved LinkedIn Outreach History (${liHistory.length})`} />
            <div className="max-h-96 space-y-2 overflow-y-auto p-5">
              {liHistory.map((h, i) => (
                <div key={h.id ?? i} className="space-y-1 rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)] p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[var(--obs-text)]">
                      {h.jobTitle} · {h.company}
                    </span>
                    {h.id && (
                      <button
                        type="button"
                        onClick={() => void handleLiDelete(h.id)}
                        className="rounded p-1 text-[var(--obs-text-muted)] hover:bg-[var(--obs-critical-soft)] hover:text-[var(--obs-critical)] cursor-pointer"
                        aria-label={`Delete outreach for ${h.jobTitle}`}
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                  <p className="whitespace-pre-wrap text-[var(--obs-text-secondary)]">{h.draft}</p>
                  <div className="flex items-center gap-2 text-[10px] text-[var(--obs-text-muted)]">
                    <span>{formatDate(h.created)}</span>
                  </div>
                </div>
              ))}
              {liHistory.length === 0 && (
                <EmptyState
                  icon={<UserPlus size={24} />}
                  title="No saved LinkedIn drafts yet"
                  description="Analyze job descriptions and save outreach drafts above."
                />
              )}
            </div>
          </Panel>
        </div>
      )}
    </div>
  )
}
