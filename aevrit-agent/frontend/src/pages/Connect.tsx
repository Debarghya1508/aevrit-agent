/** Aevrit Connect — Companion workflows for WhatsApp, LinkedIn, Instagram (local drafts only). */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  MessageCircle, UserPlus, Image, Copy, Save, Trash2, Info, Sparkles, Calendar as CalIcon
} from 'lucide-react'

interface PlatformStatus {
  connected: boolean
  status: string
  blocker?: string
  account?: { username?: string; name?: string; account_type?: string }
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

export default function Connect() {
  const [activeTab, setActiveTab] = useState<'whatsapp' | 'linkedin' | 'instagram'>('whatsapp')
  const [statuses, setStatuses] = useState<Record<string, PlatformStatus>>({})
  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // WhatsApp companion state
  const [waContact, setWaContact] = useState('')
  const [waIncoming, setWaIncoming] = useState('')
  const [waDraft, setWaDraft] = useState('')
  const [waTone, setWaTone] = useState<'professional' | 'casual' | 'friendly' | 'concise'>('professional')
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
      const [integ, wa, li, ig] = await Promise.all([
        api.get<Record<string, PlatformStatus>>('/integrations'),
        api.get<{ drafts: WhatsAppDraft[] }>('/connect/whatsapp/drafts'),
        api.get<{ history: LinkedInItem[] }>('/connect/linkedin/history'),
        api.get<{ calendar: InstagramEntry[] }>('/connect/instagram/calendar'),
      ])
      setStatuses(integ)
      setWaDrafts(wa.drafts || [])
      setLiHistory(li.history || [])
      setIgCalendar(ig.calendar || [])
    } catch (e) { setErr(String(e)) }
  }, [])

  useEffect(() => { loadAll() }, [loadAll])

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
    setErr(null); setNotice(null)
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
    } catch (e) { setErr(String(e)) }
  }

  const handleWaDelete = async (id: string) => {
    try {
      await api.del(`/connect/whatsapp/drafts/${id}`)
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  // --- LinkedIn Handlers ---
  const handleLiAnalyze = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!liTitle.trim() || !liDesc.trim()) return
    setErr(null); setNotice(null)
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
    } catch (e) { setErr(String(e)) }
  }

  const handleLiSave = async () => {
    if (!liOutreachDraft.trim()) return
    setErr(null); setNotice(null)
    try {
      await api.post('/connect/linkedin/history', {
        jobTitle: liTitle.trim() || 'Role',
        company: liCompany.trim() || 'Company',
        draft: liOutreachDraft.trim(),
        created: new Date().toISOString(),
      })
      setNotice('Saved LinkedIn outreach draft locally (no automated messaging).')
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  const handleLiDelete = async (id?: number) => {
    if (!id) return
    try {
      await api.del(`/connect/linkedin/history/${id}`)
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  // --- Instagram Handlers ---
  const handleIgIdeas = async () => {
    setErr(null)
    try {
      const res = await api.get<{ profile: Record<string, Record<string, string>> }>('/profile/verified')
      const skills = Object.values(res.profile?.skill || {}).slice(0, 3)
      const projects = Object.values(res.profile?.project || {}).slice(0, 2)
      setIgIdeas([
        `Building with ${skills[0] || 'AI/ML'}: lessons from ${projects[0] || 'my latest research prototype'}`,
        `3 practical workflows I automated using ${skills[1] || 'LLMs'} & ${skills[2] || 'Python'}`,
        `Behind the scenes: evaluating agentic AI systems safely in local environments`,
      ])
    } catch (e) { setErr(String(e)) }
  }

  const handleIgSaveCalendar = async () => {
    if (!igCaption.trim() || !igDate) return
    setErr(null); setNotice(null)
    const tags = igHashtagsText.split(/\s+/).map(t => t.trim()).filter(Boolean)
    try {
      await api.post('/connect/instagram/calendar', {
        date: igDate,
        caption: igCaption.trim(),
        hashtags: tags,
        status: 'scheduled',
      })
      setNotice(`Scheduled local Instagram draft for ${igDate} (manual posting required).`)
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  const handleIgToggleStatus = async (item: InstagramEntry) => {
    if (!item.id) return
    const next = item.status === 'scheduled' ? 'posted_manually' : 'scheduled'
    try {
      await api.patch(`/connect/instagram/calendar/${item.id}`, { status: next })
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  const handleIgDelete = async (id?: number) => {
    if (!id) return
    try {
      await api.del(`/connect/instagram/calendar/${id}`)
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  const currentStatus = statuses[activeTab]

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-2xl font-semibold">Aevrit Connect (Companion Mode)</h2>
        <p className="text-sm text-slate-400">
          Manual companion workflows for WhatsApp, LinkedIn, and Instagram. Drafts stay local in SQLite — never auto-sent or scraped.
        </p>
      </div>

      {/* Tab Bar */}
      <div className="flex gap-1 bg-white/5 border border-white/10 rounded-lg p-1 w-fit">
        <button onClick={() => setActiveTab('whatsapp')}
          className={`flex items-center gap-2 px-4 py-2 rounded-md text-sm ${activeTab === 'whatsapp' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
          <MessageCircle size={15} /> WhatsApp
        </button>
        <button onClick={() => setActiveTab('linkedin')}
          className={`flex items-center gap-2 px-4 py-2 rounded-md text-sm ${activeTab === 'linkedin' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
          <UserPlus size={15} /> LinkedIn
        </button>
        <button onClick={() => setActiveTab('instagram')}
          className={`flex items-center gap-2 px-4 py-2 rounded-md text-sm ${activeTab === 'instagram' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
          <Image size={15} /> Instagram
        </button>
      </div>

      {/* Truthful Integration Status Banner */}
      <div className={`rounded-lg border p-3 text-xs flex items-start gap-2 ${
        currentStatus?.connected
          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
          : currentStatus?.status === 'authorization_required'
            ? 'border-orange-500/30 bg-orange-500/10 text-orange-200'
            : 'border-amber-500/30 bg-amber-500/10 text-amber-200'
      }`}>
        <Info size={15} className="shrink-0 mt-0.5" />
        <div>
          <strong>
            Status: {currentStatus?.connected ? `Connected (${currentStatus.status})` : (currentStatus?.status || 'disconnected')}
          </strong>
          {currentStatus?.blocker && <span> — {currentStatus.blocker}</span>}
          {currentStatus?.connected && activeTab === 'instagram' && currentStatus.account && (
            <div className="mt-1 text-emerald-300">Connected as @{currentStatus.account.username} ({currentStatus.account.account_type})</div>
          )}
          {currentStatus?.connected && activeTab === 'linkedin' && currentStatus.account && (
            <div className="mt-1 text-emerald-300">Connected as {currentStatus.account.name}</div>
          )}
          {activeTab === 'whatsapp' && !currentStatus?.connected && (
            <div className="mt-1">
              Official Cloud API path requires: Meta Business Portfolio → WhatsApp Business Account → Phone Number ID →
              System User token (whatsapp_business_messaging) → public HTTPS webhook. Set AEVRIT_WHATSAPP_PHONE_NUMBER_ID,
              AEVRIT_WHATSAPP_ACCESS_TOKEN, AEVRIT_WHATSAPP_VERIFY_TOKEN in <code>.env</code> to connect (sandbox test
              number is free; personal-account bridges violate WhatsApp ToS).
            </div>
          )}
          {activeTab === 'instagram' && !currentStatus?.connected && (
            <div className="mt-1">
              Official API path requires: Instagram Professional (Business/Creator) account + Meta app with
              instagram_business_basic &amp; instagram_business_content_publish. Set AEVRIT_INSTAGRAM_CLIENT_ID /
              AEVRIT_INSTAGRAM_CLIENT_SECRET, then click <em>Connect Instagram</em> (localhost redirect allowed in
              Development Mode for app admins/testers).
            </div>
          )}
          {activeTab === 'linkedin' && !currentStatus?.connected && (
            <div className="mt-1">
              Official API path requires: LinkedIn Developer App with self-serve 'Share on LinkedIn' (w_member_social)
              + 'Sign In with LinkedIn using OpenID Connect'. Set AEVRIT_LINKEDIN_CLIENT_ID / AEVRIT_LINKEDIN_CLIENT_SECRET,
              then click <em>Connect LinkedIn</em>. Job scraping, InMail and automated connection requests remain
              unavailable via public API and are not implemented.
            </div>
          )}
        </div>
      </div>

      {/* OAuth Connect Buttons (Instagram / LinkedIn) */}
      {activeTab !== 'whatsapp' && (
        <div className="flex items-center gap-2">
          <button
            onClick={async () => {
              setErr(null); setNotice(null)
              try {
                const r = await api.get<{ authorization_url: string }>(`/connect/${activeTab}/auth/start`)
                window.open(r.authorization_url, '_blank')
                setNotice(`Opened ${activeTab === 'instagram' ? 'Instagram' : 'LinkedIn'} OAuth consent in a new tab. Complete consent, then paste the redirected localhost URL below.`)
              } catch (e: any) { setErr(e?.message || String(e)) }
            }}
            className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2"
          >
            Connect {activeTab === 'instagram' ? 'Instagram' : 'LinkedIn'}
          </button>
          <input value={oauthCallbackUrl} onChange={e => setOauthCallbackUrl(e.target.value)}
            placeholder="Paste redirected http://localhost:8766/callback?code=…&state=… URL"
            className="flex-1 rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none focus:border-indigo-400" />
          <button
            onClick={async () => {
              setErr(null); setNotice(null)
              try {
                const u = new URL(oauthCallbackUrl.trim())
                const code = u.searchParams.get('code')
                const state = u.searchParams.get('state')
                if (!code || !state) throw new Error('Redirect URL must contain code & state parameters')
                await api.post(`/connect/${activeTab}/auth/callback`, { code, state })
                setOauthCallbackUrl('')
                setNotice(`${activeTab === 'instagram' ? 'Instagram' : 'LinkedIn'} connected. Token stored locally (ACL-hardened).`)
                await loadAll()
              } catch (e: any) { setErr(e?.message || String(e)) }
            }}
            disabled={!oauthCallbackUrl.trim()}
            className="rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-200 text-xs px-3 py-2 disabled:opacity-40"
          >
            Complete Connection
          </button>
          {currentStatus?.connected && (
            <button
              onClick={async () => {
                try { await api.del(`/connect/${activeTab}/auth`); await loadAll() } catch (e: any) { setErr(e?.message || String(e)) }
              }}
              className="rounded-lg border border-white/15 text-xs px-3 py-2 text-slate-300"
            >
              Disconnect
            </button>
          )}
        </div>
      )}

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{notice}</div>}

      {/* WHATSAPP */}
      {activeTab === 'whatsapp' && (
        <div className="grid lg:grid-cols-2 gap-5">
          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm">User-Provided Message & Reply Draft</h3>
            <div className="grid sm:grid-cols-2 gap-2">
              <input value={waContact} onChange={e => setWaContact(e.target.value)} placeholder="Contact name"
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
              <select value={waTone} onChange={e => setWaTone(e.target.value as typeof waTone)}
                className="rounded-lg bg-slate-900 border border-white/10 px-3 py-2 text-sm outline-none">
                <option value="professional">Tone: Professional</option>
                <option value="friendly">Tone: Friendly</option>
                <option value="casual">Tone: Casual</option>
                <option value="concise">Tone: Concise</option>
              </select>
            </div>
            <textarea rows={3} value={waIncoming} onChange={e => setWaIncoming(e.target.value)}
              placeholder="Paste the message you received on WhatsApp…"
              className="w-full rounded-lg bg-white/5 border border-white/10 p-3 text-sm outline-none focus:border-indigo-400" />
            <button onClick={handleWaGenerate}
              className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2">
              Generate Reply Draft
            </button>
            <textarea rows={4} value={waDraft} onChange={e => setWaDraft(e.target.value)}
              placeholder="Editable WhatsApp reply draft…"
              className="w-full rounded-lg bg-black/30 border border-white/10 p-3 text-sm outline-none focus:border-indigo-400" />
            <div className="flex gap-2">
              <button onClick={handleWaSave} disabled={!waDraft.trim()}
                className="rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-200 text-xs px-3 py-2 flex items-center gap-1 disabled:opacity-40">
                <Save size={13} /> Save Local Draft
              </button>
              <button onClick={() => navigator.clipboard.writeText(waDraft)} disabled={!waDraft.trim()}
                className="rounded-lg border border-white/15 text-xs px-3 py-2 text-slate-300 flex items-center gap-1 disabled:opacity-40">
                <Copy size={13} /> Copy
              </button>
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm">Saved WhatsApp Drafts ({waDrafts.length})</h3>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {waDrafts.map(d => (
                <div key={d.id} className="rounded-lg border border-white/10 p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-100">{d.contact} · <span className="text-indigo-300">{d.tone}</span></span>
                    <button onClick={() => handleWaDelete(d.id)} className="text-slate-400 hover:text-red-300"><Trash2 size={13} /></button>
                  </div>
                  <p className="text-slate-300 whitespace-pre-wrap">{d.body}</p>
                </div>
              ))}
              {waDrafts.length === 0 && <p className="text-xs text-slate-500">No saved WhatsApp drafts yet.</p>}
            </div>
          </div>
        </div>
      )}

      {/* LINKEDIN */}
      {activeTab === 'linkedin' && (
        <div className="grid lg:grid-cols-2 gap-5">
          <form onSubmit={handleLiAnalyze} className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm">Pasted LinkedIn Job Analysis & Outreach Draft</h3>
            <div className="grid sm:grid-cols-3 gap-2">
              <input required value={liTitle} onChange={e => setLiTitle(e.target.value)} placeholder="Role Title *"
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none" />
              <input value={liCompany} onChange={e => setLiCompany(e.target.value)} placeholder="Company"
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none" />
              <select value={liTone} onChange={e => setLiTone(e.target.value as typeof liTone)}
                className="rounded-lg bg-slate-900 border border-white/10 px-3 py-2 text-sm outline-none">
                <option value="professional">Professional</option>
                <option value="warm">Warm</option>
                <option value="direct">Direct</option>
              </select>
            </div>
            <textarea required rows={4} value={liDesc} onChange={e => setLiDesc(e.target.value)}
              placeholder="Paste the job description text here (never scraped automatically)…"
              className="w-full rounded-lg bg-white/5 border border-white/10 p-3 text-sm outline-none focus:border-indigo-400" />
            <button type="submit" className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2 flex items-center gap-1.5">
              <Sparkles size={13} /> Analyze JD & Draft Outreach
            </button>

            {liAnalysis && (
              <div className="rounded-lg border border-white/10 bg-black/20 p-3 text-xs space-y-1">
                <div><span className="text-slate-400">Extracted skills:</span> {liAnalysis.extracted_skills.join(', ') || 'None detected'}</div>
                <div className="text-emerald-300">Matching verified skills: {liAnalysis.matching_skills.join(', ') || 'None'}</div>
                <div className="text-amber-300">Skill gaps: {liAnalysis.missing_skills.join(', ') || 'None'}</div>
              </div>
            )}

            <textarea rows={5} value={liOutreachDraft} onChange={e => setLiOutreachDraft(e.target.value)}
              placeholder="Editable recruiter/networking outreach draft…"
              className="w-full rounded-lg bg-black/30 border border-white/10 p-3 text-sm outline-none focus:border-indigo-400" />
            <div className="flex gap-2">
              <button type="button" onClick={handleLiSave} disabled={!liOutreachDraft.trim()}
                className="rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-200 text-xs px-3 py-2 flex items-center gap-1 disabled:opacity-40">
                <Save size={13} /> Save Outreach Draft
              </button>
              <button type="button" onClick={() => navigator.clipboard.writeText(liOutreachDraft)} disabled={!liOutreachDraft.trim()}
                className="rounded-lg border border-white/15 text-xs px-3 py-2 text-slate-300 flex items-center gap-1 disabled:opacity-40">
                <Copy size={13} /> Copy
              </button>
            </div>
          </form>

          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm">Saved LinkedIn Outreach History ({liHistory.length})</h3>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {liHistory.map((h, i) => (
                <div key={h.id ?? i} className="rounded-lg border border-white/10 p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-100">{h.jobTitle} · {h.company}</span>
                    {h.id && <button onClick={() => handleLiDelete(h.id)} className="text-slate-400 hover:text-red-300"><Trash2 size={13} /></button>}
                  </div>
                  <p className="text-slate-300 whitespace-pre-wrap">{h.draft}</p>
                </div>
              ))}
              {liHistory.length === 0 && <p className="text-xs text-slate-500">No saved LinkedIn drafts yet.</p>}
            </div>
          </div>
        </div>
      )}

      {/* INSTAGRAM */}
      {activeTab === 'instagram' && (
        <div className="grid lg:grid-cols-2 gap-5">
          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="font-medium text-sm">Caption Draft & Content Ideas</h3>
              <button onClick={handleIgIdeas} className="text-xs px-2.5 py-1 rounded bg-indigo-500/20 text-indigo-300 hover:bg-indigo-500/30">
                Suggest Ideas from Profile
              </button>
            </div>
            {igIdeas.length > 0 && (
              <div className="space-y-1.5">
                {igIdeas.map((idea, idx) => (
                  <button key={idx} onClick={() => setIgCaption(`${idea}\n\nSharing key takeaways from building in public.`)}
                    className="block w-full text-left text-xs p-2 rounded border border-white/10 hover:bg-white/5 text-slate-300">
                    {idea}
                  </button>
                ))}
              </div>
            )}
            <textarea rows={4} value={igCaption} onChange={e => setIgCaption(e.target.value)}
              placeholder="Write or edit Instagram caption draft…"
              className="w-full rounded-lg bg-white/5 border border-white/10 p-3 text-sm outline-none focus:border-indigo-400" />
            <div className="grid sm:grid-cols-2 gap-2">
              <input value={igHashtagsText} onChange={e => setIgHashtagsText(e.target.value)} placeholder="Hashtags (space separated)"
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none" />
              <input type="date" value={igDate} onChange={e => setIgDate(e.target.value)}
                className="rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none" />
            </div>
            <button onClick={handleIgSaveCalendar} disabled={!igCaption.trim()}
              className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2 flex items-center gap-1.5 disabled:opacity-40">
              <CalIcon size={13} /> Schedule in Content Calendar
            </button>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm">Content Calendar ({igCalendar.length})</h3>
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {igCalendar.map((c, idx) => (
                <div key={c.id ?? idx} className="rounded-lg border border-white/10 p-3 text-xs space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100">{c.date}</span>
                    <div className="flex items-center gap-2">
                      <button onClick={() => handleIgToggleStatus(c)}
                        className={`px-2 py-0.5 rounded ${c.status === 'posted_manually' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-amber-500/20 text-amber-300'}`}>
                        {c.status}
                      </button>
                      {c.id && <button onClick={() => handleIgDelete(c.id)} className="text-slate-400 hover:text-red-300"><Trash2 size={13} /></button>}
                    </div>
                  </div>
                  <p className="text-slate-300 whitespace-pre-wrap">{c.caption}</p>
                  <div className="text-indigo-300">{(c.hashtags || []).join(' ')}</div>
                </div>
              ))}
              {igCalendar.length === 0 && <p className="text-xs text-slate-500">No scheduled Instagram posts yet.</p>}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
