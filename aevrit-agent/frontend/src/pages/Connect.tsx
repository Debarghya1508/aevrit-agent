/** Aevrit Connect — Genuine integration statuses & companion workflows (local drafts only). */
import { useCallback, useEffect, useState } from 'react'
import { api, type GmailStatus } from '../lib/api'
import {
  Banner,
  Button,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  inputClass,
} from '../components/ui'
import {
  Calendar as CalIcon,
  Copy,
  Image,
  Mail,
  MessageCircle,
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
}

interface WhatsAppDraft {
  id: string
  contact: string
  body: string
  tone: string
  created: string
}

interface LinkedInItem {
  id?: number
  jobTitle: string
  company: string
  draft: string
  created: string
}

interface InstagramEntry {
  id?: number
  date: string
  caption: string
  hashtags: string[]
  status: string
}

function statusBadgeTone(connected: boolean, status?: string): 'ok' | 'warn' | 'accent' | 'neutral' {
  if (connected) return 'ok'
  if (status === 'authorization_required') return 'warn'
  if (status === 'companion_only' || status === 'sandbox') return 'accent'
  return 'neutral'
}

export default function Connect() {
  const [activeTab, setActiveTab] = useState<'whatsapp' | 'linkedin' | 'instagram'>('whatsapp')
  const [statuses, setStatuses] = useState<Record<string, PlatformStatus>>({})
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // WhatsApp companion state
  const [waContact, setWaContact] = useState('')
  const [waIncoming, setWaIncoming] = useState('')
  const [waDraft, setWaDraft] = useState('')
  const [waTone, setWaTone] = useState<'professional' | 'casual' | 'friendly' | 'concise'>(
    'professional'
  )
  const [waDrafts, setWaDrafts] = useState<WhatsAppDraft[]>([])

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

  // Instagram companion state
  const [igIdeas, setIgIdeas] = useState<string[]>([])
  const [igCaption, setIgCaption] = useState('')
  const [igHashtagsText, setIgHashtagsText] = useState('#ai #ml #buildinpublic')
  const [igDate, setIgDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [igCalendar, setIgCalendar] = useState<InstagramEntry[]>([])
  const [oauthCallbackUrl, setOauthCallbackUrl] = useState('')

  const loadAll = useCallback(async () => {
    try {
      const [integ, wa, li, ig, gm, cal] = await Promise.all([
        api.get<Record<string, PlatformStatus>>('/integrations'),
        api.get<{ drafts: WhatsAppDraft[] }>('/connect/whatsapp/drafts'),
        api.get<{ history: LinkedInItem[] }>('/connect/linkedin/history'),
        api.get<{ calendar: InstagramEntry[] }>('/connect/instagram/calendar'),
        api.get<GmailStatus>('/gmail/auth/status').catch(() => ({ connected: false })),
        api.get<CalendarStatus>('/calendar/auth/status').catch(() => ({ connected: false })),
      ])
      setStatuses(integ)
      setWaDrafts(wa.drafts || [])
      setLiHistory(li.history || [])
      setIgCalendar(ig.calendar || [])
      setGmail(gm?.connected ? gm : ((integ.gmail as unknown as GmailStatus) || gm))
      setCalendar(cal?.connected ? cal : ((integ.calendar as unknown as CalendarStatus) || cal))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  // --- WhatsApp Handlers ---
  const handleWaGenerate = () => {
    if (!waIncoming.trim()) {
      setErr('Paste or import an incoming message first.')
      return
    }
    setErr(null)
    const name = waContact.trim() || 'there'
    const templates: Record<string, string> = {
      professional: `Hi ${name}, thank you for reaching out regarding "${waIncoming.trim().slice(0, 70)}". I will review this carefully and follow up shortly.`,
      casual: `Hey ${name}! Thanks for the message. Checking on this now and will get back to you soon.`,
      friendly: `Hi ${name}! Really appreciate you sharing this. Let me take a look and reply shortly.`,
      concise: `Thanks ${name} — received and reviewing now. Will follow up soon.`,
    }
    setWaDraft(templates[waTone])
  }

  const handleWaSave = async () => {
    if (!waDraft.trim()) return
    setErr(null)
    setNotice(null)
    const draft: WhatsAppDraft = {
      id: crypto.randomUUID(),
      contact: waContact.trim() || 'Manual Contact',
      body: waDraft.trim(),
      tone: waTone,
      created: new Date().toISOString(),
    }
    try {
      await api.post('/connect/whatsapp/drafts', draft)
      setNotice('Saved WhatsApp reply draft locally (not sent — copy & send manually).')
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleWaDelete = async (id: string) => {
    try {
      await api.del(`/connect/whatsapp/drafts/${id}`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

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

  // --- Instagram Handlers ---
  const handleIgIdeas = async () => {
    setErr(null)
    try {
      const res = await api.get<{ profile: Record<string, Record<string, string>> }>(
        '/profile/verified'
      )
      const skills = Object.values(res.profile?.skill || {}).slice(0, 3)
      const projects = Object.values(res.profile?.project || {}).slice(0, 2)
      setIgIdeas([
        `Building with ${skills[0] || 'AI/ML'}: lessons from ${projects[0] || 'my latest research prototype'}`,
        `3 practical workflows I automated using ${skills[1] || 'LLMs'} & ${skills[2] || 'Python'}`,
        `Behind the scenes: evaluating agentic AI systems safely in local environments`,
      ])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleIgSaveCalendar = async () => {
    if (!igCaption.trim() || !igDate) return
    setErr(null)
    setNotice(null)
    const tags = igHashtagsText
      .split(/\s+/)
      .map((t) => t.trim())
      .filter(Boolean)
    try {
      await api.post('/connect/instagram/calendar', {
        date: igDate,
        caption: igCaption.trim(),
        hashtags: tags,
        status: 'scheduled',
      })
      setNotice(`Scheduled local Instagram draft for ${igDate} (manual posting required).`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleIgToggleStatus = async (item: InstagramEntry) => {
    if (!item.id) return
    const next = item.status === 'scheduled' ? 'posted_manually' : 'scheduled'
    try {
      await api.patch(`/connect/instagram/calendar/${item.id}`, { status: next })
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleIgDelete = async (id?: number) => {
    if (!id) return
    try {
      await api.del(`/connect/instagram/calendar/${id}`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const currentStatus = statuses[activeTab]

  return (
    <div className="space-y-5">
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
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="aevrit-panel p-3.5 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#F0F4F8] flex items-center gap-1.5 truncate">
              <Mail size={13} className="text-[#71DFFF] shrink-0" /> Gmail
            </span>
            <StatusBadge tone={gmail?.connected ? 'ok' : 'warn'} dot className="shrink-0">
              {gmail?.connected ? 'connected' : 'offline'}
            </StatusBadge>
          </div>
          <div className="mt-2 truncate text-[11px] text-[#A0AAB8]">
            {gmail?.connected ? gmail.email : 'OAuth required'}
          </div>
        </div>

        <div className="aevrit-panel p-3.5 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#F0F4F8] flex items-center gap-1.5 truncate">
              <CalIcon size={13} className="text-[#9CB8FF] shrink-0" /> Calendar
            </span>
            <StatusBadge tone={calendar?.connected ? 'ok' : 'warn'} dot className="shrink-0">
              {calendar?.connected ? 'read-only' : 'offline'}
            </StatusBadge>
          </div>
          <div className="mt-2 truncate text-[11px] text-[#A0AAB8]">
            {calendar?.connected ? calendar.account_email || 'Read-only scope' : 'OAuth required'}
          </div>
        </div>

        {(['whatsapp', 'linkedin', 'instagram'] as const).map((plat) => {
          const st = statuses[plat]
          return (
            <button
              key={plat}
              type="button"
              onClick={() => setActiveTab(plat)}
              className={`aevrit-panel min-w-0 p-3.5 text-left transition-colors cursor-pointer ${
                activeTab === plat ? 'border-[#71DFFF]/40 bg-[#10151D]' : 'hover:border-slate-200/20'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium capitalize text-[#F0F4F8] truncate">{plat}</span>
                <StatusBadge tone={statusBadgeTone(!!st?.connected, st?.status)} dot className="shrink-0">
                  {st?.connected ? 'connected' : st?.status === 'companion_only' ? 'companion' : st?.status || 'offline'}
                </StatusBadge>
              </div>
              <div className="mt-2 truncate text-[11px] text-[#A0AAB8]">
                {st?.connected
                  ? st.account?.name || st.account?.username || 'Authorized'
                  : 'Companion drafts active'}
              </div>
            </button>
          )
        })}
      </div>

      {/* Platform Tabs */}
      <div className="inline-flex rounded-lg border border-slate-400/15 bg-[#0b1019] p-1">
        {(
          [
            { id: 'whatsapp', label: 'WhatsApp', icon: MessageCircle },
            { id: 'linkedin', label: 'LinkedIn', icon: UserPlus },
            { id: 'instagram', label: 'Instagram', icon: Image },
          ] as const
        ).map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setActiveTab(id)}
            className={`inline-flex items-center gap-2 rounded-md px-4 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
              activeTab === id
                ? 'bg-sky-500/15 text-sky-300'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Icon size={14} /> {label}
          </button>
        ))}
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
          {currentStatus?.connected && activeTab === 'instagram' && currentStatus.account && (
            <div className="text-emerald-300">
              Connected as @{currentStatus.account.username} ({currentStatus.account.account_type})
            </div>
          )}
          {currentStatus?.connected && activeTab === 'linkedin' && currentStatus.account && (
            <div className="text-emerald-300">Connected as {currentStatus.account.name}</div>
          )}
          {activeTab === 'whatsapp' && !currentStatus?.connected && (
            <div>
              Official Cloud API requires Meta Business Portfolio → WhatsApp Business Account →
              Phone Number ID → System User token + public HTTPS webhook. Set{' '}
              <code className="font-mono-tech">AEVRIT_WHATSAPP_*</code> in{' '}
              <code className="font-mono-tech">.env</code> to connect.
            </div>
          )}
          {activeTab === 'instagram' && !currentStatus?.connected && (
            <div>
              Official API requires Instagram Professional account + Meta app with{' '}
              <code className="font-mono-tech">instagram_business_basic</code> &amp;{' '}
              <code className="font-mono-tech">instagram_business_content_publish</code>.
            </div>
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

      {/* OAuth Connect Controls (Instagram / LinkedIn) */}
      {activeTab !== 'whatsapp' && (
        <Panel className="p-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <Button
              variant="primary"
              size="sm"
              onClick={async () => {
                setErr(null)
                setNotice(null)
                try {
                  const r = await api.get<{ authorization_url: string }>(
                    `/connect/${activeTab}/auth/start`
                  )
                  window.open(r.authorization_url, '_blank')
                  setNotice(
                    `Opened ${activeTab === 'instagram' ? 'Instagram' : 'LinkedIn'} OAuth consent in a new tab. Complete consent, then paste the redirected localhost URL.`
                  )
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                }
              }}
            >
              Connect {activeTab === 'instagram' ? 'Instagram' : 'LinkedIn'}
            </Button>
            <input
              value={oauthCallbackUrl}
              onChange={(e) => setOauthCallbackUrl(e.target.value)}
              placeholder="Paste redirected http://localhost:8766/callback?code=…&state=… URL"
              aria-label="OAuth callback redirect URL"
              className={`${inputClass} flex-1 text-xs`}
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
                  setNotice(
                    `${activeTab === 'instagram' ? 'Instagram' : 'LinkedIn'} connected. Token stored locally (ACL-hardened).`
                  )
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

      {/* WHATSAPP */}
      {activeTab === 'whatsapp' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <Panel>
            <PanelHeader title="User-Provided Message & Reply Draft" />
            <div className="space-y-3 p-5">
              <div className="grid gap-2 sm:grid-cols-2">
                <input
                  value={waContact}
                  onChange={(e) => setWaContact(e.target.value)}
                  placeholder="Contact name"
                  aria-label="WhatsApp contact name"
                  className={inputClass}
                />
                <select
                  value={waTone}
                  onChange={(e) => setWaTone(e.target.value as typeof waTone)}
                  aria-label="WhatsApp reply tone"
                  className={inputClass}
                >
                  <option value="professional">Tone: Professional</option>
                  <option value="friendly">Tone: Friendly</option>
                  <option value="casual">Tone: Casual</option>
                  <option value="concise">Tone: Concise</option>
                </select>
              </div>
              <textarea
                rows={3}
                value={waIncoming}
                onChange={(e) => setWaIncoming(e.target.value)}
                placeholder="Paste the message you received on WhatsApp…"
                aria-label="Incoming WhatsApp message"
                className={inputClass}
              />
              <Button variant="primary" size="sm" onClick={handleWaGenerate}>
                Generate Reply Draft
              </Button>
              <textarea
                rows={4}
                value={waDraft}
                onChange={(e) => setWaDraft(e.target.value)}
                placeholder="Editable WhatsApp reply draft…"
                aria-label="Editable WhatsApp reply draft"
                className={inputClass}
              />
              <div className="flex gap-2">
                <Button
                  variant="success"
                  size="sm"
                  onClick={() => void handleWaSave()}
                  disabled={!waDraft.trim()}
                >
                  <Save size={13} /> Save Local Draft
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void navigator.clipboard.writeText(waDraft)}
                  disabled={!waDraft.trim()}
                >
                  <Copy size={13} /> Copy
                </Button>
              </div>
            </div>
          </Panel>

          <Panel>
            <PanelHeader title={`Saved WhatsApp Drafts (${waDrafts.length})`} />
            <div className="max-h-96 space-y-2 overflow-y-auto p-5">
              {waDrafts.map((d) => (
                <div
                  key={d.id}
                  className="space-y-1 rounded-lg border border-slate-400/10 bg-[#0b1019] p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-100">
                      {d.contact} · <span className="text-sky-300">{d.tone}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleWaDelete(d.id)}
                      className="rounded p-1 text-slate-400 hover:bg-rose-500/15 hover:text-rose-300 cursor-pointer"
                      aria-label={`Delete draft for ${d.contact}`}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                  <p className="whitespace-pre-wrap text-slate-300">{d.body}</p>
                </div>
              ))}
              {waDrafts.length === 0 && (
                <p className="text-xs text-slate-400">No saved WhatsApp drafts yet.</p>
              )}
            </div>
          </Panel>
        </div>
      )}

      {/* LINKEDIN */}
      {activeTab === 'linkedin' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <Panel>
            <PanelHeader title="Pasted LinkedIn Job Analysis & Outreach Draft" />
            <form onSubmit={handleLiAnalyze} className="space-y-3 p-5">
              <div className="grid gap-2 sm:grid-cols-3">
                <input
                  required
                  value={liTitle}
                  onChange={(e) => setLiTitle(e.target.value)}
                  placeholder="Role Title *"
                  aria-label="LinkedIn role title"
                  className={inputClass}
                />
                <input
                  value={liCompany}
                  onChange={(e) => setLiCompany(e.target.value)}
                  placeholder="Company"
                  aria-label="LinkedIn company"
                  className={inputClass}
                />
                <select
                  value={liTone}
                  onChange={(e) => setLiTone(e.target.value as typeof liTone)}
                  aria-label="Outreach tone"
                  className={inputClass}
                >
                  <option value="professional">Professional</option>
                  <option value="warm">Warm</option>
                  <option value="direct">Direct</option>
                </select>
              </div>
              <textarea
                required
                rows={4}
                value={liDesc}
                onChange={(e) => setLiDesc(e.target.value)}
                placeholder="Paste the job description text here (never scraped automatically)…"
                aria-label="LinkedIn job description"
                className={inputClass}
              />
              <Button type="submit" variant="primary" size="sm">
                <Sparkles size={13} /> Analyze JD & Draft Outreach
              </Button>

              {liAnalysis && (
                <div className="space-y-1 rounded-lg border border-slate-400/15 bg-[#0b1019] p-3 text-xs">
                  <div>
                    <span className="text-slate-400">Extracted skills:</span>{' '}
                    {liAnalysis.extracted_skills.join(', ') || 'None detected'}
                  </div>
                  <div className="text-emerald-300">
                    Matching verified skills: {liAnalysis.matching_skills.join(', ') || 'None'}
                  </div>
                  <div className="text-amber-300">
                    Skill gaps: {liAnalysis.missing_skills.join(', ') || 'None'}
                  </div>
                </div>
              )}

              <textarea
                rows={5}
                value={liOutreachDraft}
                onChange={(e) => setLiOutreachDraft(e.target.value)}
                placeholder="Editable recruiter/networking outreach draft…"
                aria-label="Editable LinkedIn outreach draft"
                className={inputClass}
              />
              <div className="flex gap-2">
                <Button
                  variant="success"
                  size="sm"
                  onClick={() => void handleLiSave()}
                  disabled={!liOutreachDraft.trim()}
                >
                  <Save size={13} /> Save Outreach Draft
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void navigator.clipboard.writeText(liOutreachDraft)}
                  disabled={!liOutreachDraft.trim()}
                >
                  <Copy size={13} /> Copy
                </Button>
              </div>
            </form>
          </Panel>

          <Panel>
            <PanelHeader title={`Saved LinkedIn Outreach History (${liHistory.length})`} />
            <div className="max-h-96 space-y-2 overflow-y-auto p-5">
              {liHistory.map((h, i) => (
                <div
                  key={h.id ?? i}
                  className="space-y-1 rounded-lg border border-slate-400/10 bg-[#0b1019] p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-100">
                      {h.jobTitle} · {h.company}
                    </span>
                    {h.id && (
                      <button
                        type="button"
                        onClick={() => void handleLiDelete(h.id)}
                        className="rounded p-1 text-slate-400 hover:bg-rose-500/15 hover:text-rose-300 cursor-pointer"
                        aria-label={`Delete outreach for ${h.jobTitle}`}
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                  <p className="whitespace-pre-wrap text-slate-300">{h.draft}</p>
                </div>
              ))}
              {liHistory.length === 0 && (
                <p className="text-xs text-slate-400">No saved LinkedIn drafts yet.</p>
              )}
            </div>
          </Panel>
        </div>
      )}

      {/* INSTAGRAM */}
      {activeTab === 'instagram' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <Panel>
            <PanelHeader
              title="Caption Draft & Content Ideas"
              actions={
                <Button variant="secondary" size="sm" onClick={() => void handleIgIdeas()}>
                  Suggest Ideas from Profile
                </Button>
              }
            />
            <div className="space-y-3 p-5">
              {igIdeas.length > 0 && (
                <div className="space-y-1.5">
                  {igIdeas.map((idea, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() =>
                        setIgCaption(`${idea}\n\nSharing key takeaways from building in public.`)
                      }
                      className="block w-full rounded-lg border border-slate-400/15 bg-[#0b1019] p-2.5 text-left text-xs text-slate-300 hover:border-sky-400/40 cursor-pointer"
                    >
                      {idea}
                    </button>
                  ))}
                </div>
              )}
              <textarea
                rows={4}
                value={igCaption}
                onChange={(e) => setIgCaption(e.target.value)}
                placeholder="Write or edit Instagram caption draft…"
                aria-label="Instagram caption draft"
                className={inputClass}
              />
              <div className="grid gap-2 sm:grid-cols-2">
                <input
                  value={igHashtagsText}
                  onChange={(e) => setIgHashtagsText(e.target.value)}
                  placeholder="Hashtags (space separated)"
                  aria-label="Instagram hashtags"
                  className={inputClass}
                />
                <input
                  type="date"
                  value={igDate}
                  onChange={(e) => setIgDate(e.target.value)}
                  aria-label="Scheduled post date"
                  className={inputClass}
                />
              </div>
              <Button
                variant="primary"
                size="sm"
                onClick={() => void handleIgSaveCalendar()}
                disabled={!igCaption.trim()}
              >
                <CalIcon size={13} /> Schedule in Content Calendar
              </Button>
            </div>
          </Panel>

          <Panel>
            <PanelHeader title={`Content Calendar (${igCalendar.length})`} />
            <div className="max-h-96 space-y-2 overflow-y-auto p-5">
              {igCalendar.map((c, idx) => (
                <div
                  key={c.id ?? idx}
                  className="space-y-1.5 rounded-lg border border-slate-400/10 bg-[#0b1019] p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-tech font-semibold text-slate-100">{c.date}</span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleIgToggleStatus(c)}
                        className="cursor-pointer"
                      >
                        <StatusBadge tone={c.status === 'posted_manually' ? 'ok' : 'warn'}>
                          {c.status}
                        </StatusBadge>
                      </button>
                      {c.id && (
                        <button
                          type="button"
                          onClick={() => void handleIgDelete(c.id)}
                          className="rounded p-1 text-slate-400 hover:bg-rose-500/15 hover:text-rose-300 cursor-pointer"
                          aria-label={`Delete scheduled post for ${c.date}`}
                        >
                          <Trash2 size={13} />
                        </button>
                      )}
                    </div>
                  </div>
                  <p className="whitespace-pre-wrap text-slate-300">{c.caption}</p>
                  <div className="text-sky-300">{(c.hashtags || []).join(' ')}</div>
                </div>
              ))}
              {igCalendar.length === 0 && (
                <p className="text-xs text-slate-400">No scheduled Instagram posts yet.</p>
              )}
            </div>
          </Panel>
        </div>
      )}
    </div>
  )
}
