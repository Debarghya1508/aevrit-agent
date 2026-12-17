/** Aevrit Connect — Companion workflows for WhatsApp, LinkedIn, Instagram.
 * All workflows are "companion mode": prepare drafts locally, user reviews and sends manually.
 */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  MessageCircle, UserPlus, Image, Copy, Save, Clock, Loader2
} from 'lucide-react'

interface WhatsAppConversation {
  id: string
  contact_name: string
  contact_phone: string
  last_message: string
  last_message_time: string
  unread_count: number
  messages: WhatsAppMessage[]
}

interface WhatsAppMessage {
  id: string
  from_me: boolean
  body: string
  timestamp: string
  type: 'text' | 'image' | 'document'
}

export default function Connect() {
  const [activeTab, setActiveTab] = useState<'whatsapp' | 'linkedin' | 'instagram'>('whatsapp')
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  // WhatsApp state
  const [waConversations, setWaConversations] = useState<WhatsAppConversation[]>([])
  const [waSelectedConv, setWaSelectedConv] = useState<WhatsAppConversation | null>(null)
  const [waDraft, setWaDraft] = useState('')
  const [waTone, setWaTone] = useState<'professional' | 'casual' | 'friendly' | 'concise'>('professional')
  const [waDrafts, setWaDrafts] = useState<{ id: string; contact: string; body: string; tone: string; created: string }[]>([])

  // LinkedIn state
  const [liJobs, setLiJobs] = useState<{ id: string; title: string; company: string; url: string; description: string }[]>([])
  const [liSelectedJob, setLiSelectedJob] = useState<{ id: string; title: string; company: string; url: string; description: string } | null>(null)
  const [liOutreachDraft, setLiOutreachDraft] = useState('')
  const [liTone, setLiTone] = useState<'professional' | 'warm' | 'direct'>('professional')
  const [liHistory, setLiHistory] = useState<{ jobTitle: string; company: string; draft: string; created: string }[]>([])

  // Instagram state
  const [igIdeas, setIgIdeas] = useState<string[]>([])
  const [igSelectedIdea, setIgSelectedIdea] = useState<string>('')
  const [igCaptionDraft, setIgCaptionDraft] = useState('')
  const [igHashtags, setIgHashtags] = useState<string[]>([])
  const [igCalendar, setIgCalendar] = useState<{ date: string; caption: string; hashtags: string[]; status: string }[]>([])

  const loadWhatsAppDrafts = useCallback(async () => {
    try {
      const res = await api.get<{ drafts: typeof waDrafts }>('/connect/whatsapp/drafts')
      setWaDrafts(res.drafts || [])
    } catch { /* */ }
  }, [])

  const loadLinkedInHistory = useCallback(async () => {
    try {
      const res = await api.get<{ history: typeof liHistory }>('/connect/linkedin/history')
      setLiHistory(res.history || [])
    } catch { /* */ }
  }, [])

  const loadInstagramCalendar = useCallback(async () => {
    try {
      const res = await api.get<{ calendar: typeof igCalendar }>('/connect/instagram/calendar')
      setIgCalendar(res.calendar || [])
    } catch { /* */ }
  }, [])

  useEffect(() => {
    loadWhatsAppDrafts()
    loadLinkedInHistory()
    loadInstagramCalendar()
  }, [loadWhatsAppDrafts, loadLinkedInHistory, loadInstagramCalendar])

  // --- WhatsApp Handlers ---
  const handleWaImport = useCallback(async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const text = await file.text()
    // Parse simple JSON export format
    try {
      const data = JSON.parse(text)
      setWaConversations(data.conversations || [])
      if (data.conversations?.[0]) setWaSelectedConv(data.conversations[0])
    } catch {
      setErr('Invalid WhatsApp export format. Expected JSON with conversations array.')
    }
  }, [])

  const handleWaGenerateReply = useCallback(async () => {
    if (!waSelectedConv) return
    setLoading(true)
    setErr(null)
    try {
      const context = waSelectedConv.messages.slice(-5).map(m => 
        `${m.from_me ? 'Me' : waSelectedConv.contact_name}: ${m.body}`
      ).join('\n')
      // In a real implementation, this would call a local LLM or the backend
      const reply = await generateWhatsAppReply(context, waTone)
      setWaDraft(reply)
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [waSelectedConv, waTone])

  const handleWaSaveDraft = useCallback(async () => {
    if (!waSelectedConv || !waDraft.trim()) return
    const draft = {
      id: crypto.randomUUID(),
      contact: waSelectedConv.contact_name,
      body: waDraft,
      tone: waTone,
      created: new Date().toISOString(),
    }
    setWaDrafts(prev => [draft, ...prev])
    try {
      await api.post('/connect/whatsapp/drafts', draft)
    } catch { /* */ }
  }, [waSelectedConv, waDraft, waTone])

  const handleWaCopyDraft = useCallback(() => {
    navigator.clipboard.writeText(waDraft)
  }, [waDraft])

  // --- LinkedIn Handlers ---
  const handleLiPasteJob = useCallback((e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const formData = new FormData(e.currentTarget)
    const url = formData.get('url') as string
    const description = formData.get('description') as string
    if (!url || !description) return
    const job = {
      id: crypto.randomUUID(),
      title: extractJobTitle(url, description),
      company: extractCompany(url, description),
      url,
      description,
    }
    setLiJobs(prev => [job, ...prev])
    setLiSelectedJob(job)
    e.currentTarget.reset()
  }, [])

  const handleLiAnalyzeFit = useCallback(async () => {
    if (!liSelectedJob) return
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ profile: any }>('/profile/verified')
      const analysis = await analyzeLinkedInFit(liSelectedJob, res.profile)
      setLiOutreachDraft(analysis.outreachDraft)
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [liSelectedJob])

  const handleLiSaveOutreach = useCallback(async () => {
    if (!liSelectedJob || !liOutreachDraft.trim()) return
    const record = {
      jobTitle: liSelectedJob.title,
      company: liSelectedJob.company,
      draft: liOutreachDraft,
      created: new Date().toISOString(),
    }
    setLiHistory(prev => [record, ...prev])
    try {
      await api.post('/connect/linkedin/history', record)
    } catch { /* */ }
  }, [liSelectedJob, liOutreachDraft])

  // --- Instagram Handlers ---
  const handleIgGenerateIdeas = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ profile: any }>('/profile/verified')
      const ideas = await generateInstagramIdeas(res.profile)
      setIgIdeas(ideas)
      if (ideas.length) setIgSelectedIdea(ideas[0])
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const handleIgGenerateCaption = useCallback(async () => {
    if (!igSelectedIdea) return
    setLoading(true)
    setErr(null)
    try {
      const result = await generateInstagramCaption(igSelectedIdea)
      setIgCaptionDraft(result.caption)
      setIgHashtags(result.hashtags)
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [igSelectedIdea])

  const handleIgSaveToCalendar = useCallback(async () => {
    if (!igCaptionDraft.trim()) return
    const date = prompt('Schedule for date (YYYY-MM-DD):')
    if (!date) return
    const entry = {
      date,
      caption: igCaptionDraft,
      hashtags: igHashtags,
      status: 'scheduled',
    }
    setIgCalendar(prev => [...prev, entry].sort((a, b) => a.date.localeCompare(b.date)))
    try {
      await api.post('/connect/instagram/calendar', entry)
    } catch { /* */ }
  }, [igCaptionDraft, igHashtags])

  const handleIgCopyCaption = useCallback(() => {
    const fullCaption = `${igCaptionDraft}\n\n${igHashtags.join(' ')}`
    navigator.clipboard.writeText(fullCaption)
  }, [igCaptionDraft, igHashtags])

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] gap-4">
      {/* Header */}
      <div>
        <h2 className="text-2xl font-semibold mb-1">Aevrit Connect</h2>
        <p className="text-sm text-slate-500">
          Companion workflows for social platforms. Prepare drafts locally, review, and send manually — no platform automation.
        </p>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      {/* Tab Bar */}
      <div className="flex gap-1 bg-white/5 border border-white/10 rounded-lg p-1">
        <button onClick={() => setActiveTab('whatsapp')} className={`flex items-center gap-2 px-4 py-2 rounded-md text-sm transition ${activeTab === 'whatsapp' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
          <MessageCircle size={16} /> WhatsApp
        </button>
        <button onClick={() => setActiveTab('linkedin')} className={`flex items-center gap-2 px-4 py-2 rounded-md text-sm transition ${activeTab === 'linkedin' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
          <UserPlus size={16} /> LinkedIn
        </button>
        <button onClick={() => setActiveTab('instagram')} className={`flex items-center gap-2 px-4 py-2 rounded-md text-sm transition ${activeTab === 'instagram' ? 'bg-indigo-500/20 text-indigo-300' : 'text-slate-400 hover:text-slate-200'}`}>
          <Image size={16} /> Instagram
        </button>
      </div>

      {/* Tab Content */}
      <div className="flex-1 overflow-hidden rounded-xl border border-white/10 bg-[#0d1220]">
        {activeTab === 'whatsapp' && (
          <WhatsAppPanel
            conversations={waConversations}
            selectedConv={waSelectedConv}
            onSelectConv={setWaSelectedConv}
            draft={waDraft}
            setDraft={setWaDraft}
            tone={waTone}
            setTone={setWaTone}
            drafts={waDrafts}
            onImport={handleWaImport}
            onGenerateReply={handleWaGenerateReply}
            onSaveDraft={handleWaSaveDraft}
            onCopyDraft={handleWaCopyDraft}
            loading={loading}
          />
        )}
        {activeTab === 'linkedin' && (
          <LinkedInPanel
            jobs={liJobs}
            selectedJob={liSelectedJob}
            onSelectJob={setLiSelectedJob}
            outreachDraft={liOutreachDraft}
            setOutreachDraft={setLiOutreachDraft}
            tone={liTone}
            setTone={setLiTone}
            history={liHistory}
            onPasteJob={handleLiPasteJob}
            onAnalyzeFit={handleLiAnalyzeFit}
            onSaveOutreach={handleLiSaveOutreach}
            loading={loading}
          />
        )}
        {activeTab === 'instagram' && (
          <InstagramPanel
            ideas={igIdeas}
            selectedIdea={igSelectedIdea}
            setSelectedIdea={setIgSelectedIdea}
            captionDraft={igCaptionDraft}
            setCaptionDraft={setIgCaptionDraft}
            hashtags={igHashtags}
            calendar={igCalendar}
            onGenerateIdeas={handleIgGenerateIdeas}
            onGenerateCaption={handleIgGenerateCaption}
            onSaveToCalendar={handleIgSaveToCalendar}
            onCopyCaption={handleIgCopyCaption}
            loading={loading}
          />
        )}
      </div>
    </div>
  )
}

/* ============ WhatsApp Panel ============ */
function WhatsAppPanel(props: {
  conversations: WhatsAppConversation[]
  selectedConv: WhatsAppConversation | null
  onSelectConv: (c: WhatsAppConversation | null) => void
  draft: string
  setDraft: (d: string) => void
  tone: 'professional' | 'casual' | 'friendly' | 'concise'
  setTone: (t: 'professional' | 'casual' | 'friendly' | 'concise') => void
  drafts: { id: string; contact: string; body: string; tone: string; created: string }[]
  onImport: (e: React.ChangeEvent<HTMLInputElement>) => void
  onGenerateReply: () => void
  onSaveDraft: () => void
  onCopyDraft: () => void
  loading: boolean
}) {
  const { conversations, selectedConv, onSelectConv, draft, setDraft, tone, setTone, drafts, onImport, onGenerateReply, onSaveDraft, onCopyDraft, loading } = props

  return (
    <div className="flex h-full">
      {/* Conversation List */}
      <div className="w-72 border-r border-white/10 flex flex-col">
        <div className="p-3 border-b border-white/10 flex items-center justify-between">
          <h3 className="font-medium">Conversations</h3>
          <input type="file" accept=".json" onChange={onImport} className="sr-only" id="wa-import" />
          <label htmlFor="wa-import" className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer">Import JSON</label>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {conversations.length === 0 && (
            <div className="text-center text-slate-500 text-xs py-8">Import a WhatsApp export (JSON)</div>
          )}
          {conversations.map(conv => (
            <button
              key={conv.id}
              onClick={() => onSelectConv(conv)}
              className={`w-full text-left p-3 rounded-lg transition ${selectedConv?.id === conv.id ? 'bg-indigo-500/15 border border-indigo-500/30' : 'hover:bg-white/5'}`}
            >
              <div className="flex items-center justify-between">
                <span className="font-medium text-sm truncate">{conv.contact_name}</span>
                {conv.unread_count > 0 && <span className="text-xs px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">{conv.unread_count}</span>}
              </div>
              <div className="text-xs text-slate-400 truncate mt-1">{conv.last_message}</div>
              <div className="text-xs text-slate-500 mt-0.5">{new Date(conv.last_message_time).toLocaleString()}</div>
            </button>
          ))}
        </div>
      </div>

      {/* Message Thread / Composer */}
      <div className="flex-1 flex flex-col">
        {selectedConv ? (
          <>
            {/* Thread View */}
            <div className="flex-1 overflow-y-auto p-4 space-y-3 border-b border-white/10">
              {selectedConv.messages.map(msg => (
                <div key={msg.id} className={`flex ${msg.from_me ? 'justify-end' : 'justify-start'}`}>
                  <div className={`max-w-[70%] rounded-2xl px-4 py-2 ${msg.from_me ? 'bg-indigo-500/30 text-slate-100' : 'bg-white/5 text-slate-300'}`}>
                    <p className="text-sm">{msg.body}</p>
                    <p className="text-xs text-slate-500 mt-1 text-right">{new Date(msg.timestamp).toLocaleTimeString()}</p>
                  </div>
                </div>
              ))}
            </div>

            {/* Composer */}
            <div className="p-4 space-y-3">
              <div className="flex items-center gap-2">
                <label className="text-xs text-slate-400">Tone:</label>
                <select value={tone} onChange={e => setTone(e.target.value as 'professional' | 'casual' | 'friendly' | 'concise')} className="rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-sm text-slate-100 outline-none focus:border-indigo-400">
                  <option value="professional">Professional</option>
                  <option value="casual">Casual</option>
                  <option value="friendly">Friendly</option>
                  <option value="concise">Concise</option>
                </select>
                <button onClick={onGenerateReply} disabled={loading} className="ml-auto px-3 py-1.5 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 disabled:opacity-50 flex items-center gap-1">
                  <Loader2 size={14} className={loading ? 'animate-spin' : 'hidden'} /> Generate Reply
                </button>
              </div>
              <textarea
                value={draft}
                onChange={e => setDraft(e.target.value)}
                placeholder="Reply draft…"
                className="w-full rounded-lg bg-white/5 border border-white/10 p-3 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[100px]"
              />
              <div className="flex gap-2">
                <button onClick={onCopyDraft} className="flex-1 px-3 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5 flex items-center justify-center gap-1">
                  <Copy size={14} /> Copy to Clipboard
                </button>
                <button onClick={onSaveDraft} className="flex-1 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 flex items-center justify-center gap-1">
                  <Save size={14} /> Save Draft
                </button>
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-slate-500">
            <MessageCircle size={48} className="mb-3 text-slate-600" />
            <p>Select a conversation or import WhatsApp export</p>
          </div>
        )}

        {/* Saved Drafts */}
        {drafts.length > 0 && (
          <div className="border-t border-white/10 p-4">
            <h4 className="font-medium mb-3">Saved Drafts</h4>
            <div className="space-y-2 max-h-40 overflow-y-auto">
              {drafts.map(d => (
                <div key={d.id} className="rounded-lg border border-white/10 p-3 text-sm">
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-medium">{d.contact}</span>
                    <span className="text-xs text-slate-400">{d.tone}</span>
                  </div>
                  <p className="text-slate-400 line-clamp-2">{d.body}</p>
                  <div className="text-xs text-slate-500 mt-1">{new Date(d.created).toLocaleString()}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

/* ============ LinkedIn Panel ============ */
function LinkedInPanel(props: {
  jobs: { id: string; title: string; company: string; url: string; description: string }[]
  selectedJob: { id: string; title: string; company: string; url: string; description: string } | null
  onSelectJob: (j: { id: string; title: string; company: string; url: string; description: string } | null) => void
  outreachDraft: string
  setOutreachDraft: (d: string) => void
  tone: 'professional' | 'warm' | 'direct'
  setTone: (t: 'professional' | 'warm' | 'direct') => void
  history: { jobTitle: string; company: string; draft: string; created: string }[]
  onPasteJob: (e: React.FormEvent<HTMLFormElement>) => void
  onAnalyzeFit: () => void
  onSaveOutreach: () => void
  loading: boolean
}) {
  const { jobs, selectedJob, onSelectJob, outreachDraft, setOutreachDraft, tone, setTone, history, onPasteJob, onAnalyzeFit, onSaveOutreach, loading } = props

  return (
    <div className="flex h-full">
      {/* Job List */}
      <div className="w-72 border-r border-white/10 flex flex-col">
        <div className="p-3 border-b border-white/10">
          <h3 className="font-medium mb-3">Tracked Opportunities</h3>
          <form onSubmit={onPasteJob} className="space-y-2">
            <input name="url" placeholder="Job URL" className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400" required />
            <textarea name="description" placeholder="Paste job description..." className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[80px]" required />
            <button type="submit" className="w-full px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30">Add Job</button>
          </form>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {jobs.length === 0 && <div className="text-center text-slate-500 text-xs py-8">Paste job URLs to track</div>}
          {jobs.map(job => (
            <button
              key={job.id}
              onClick={() => onSelectJob(job)}
              className={`w-full text-left p-3 rounded-lg transition ${selectedJob?.id === job.id ? 'bg-indigo-500/15 border border-indigo-500/30' : 'hover:bg-white/5'}`}
            >
              <div className="font-medium text-sm truncate">{job.title}</div>
              <div className="text-xs text-slate-400 truncate mt-0.5">{job.company}</div>
            </button>
          ))}
        </div>
      </div>

      {/* Analysis & Outreach */}
      <div className="flex-1 flex flex-col">
        {selectedJob ? (
          <>
            <div className="p-4 border-b border-white/10 space-y-2">
              <h3 className="font-medium">{selectedJob.title}</h3>
              <p className="text-slate-400">{selectedJob.company}</p>
              <a href={selectedJob.url} target="_blank" rel="noopener noreferrer" className="text-xs text-indigo-400 hover:underline">View on LinkedIn</a>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              <div className="rounded-lg border border-white/10 p-4">
                <div className="flex items-center justify-between mb-3">
                  <h4 className="font-medium">Fit Analysis & Outreach</h4>
                  <select value={tone} onChange={e => setTone(e.target.value as 'professional' | 'warm' | 'direct')} className="rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-sm text-slate-100 outline-none focus:border-indigo-400">
                    <option value="professional">Professional</option>
                    <option value="warm">Warm</option>
                    <option value="direct">Direct</option>
                  </select>
                </div>
                <button onClick={onAnalyzeFit} disabled={loading} className="w-full mb-3 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 disabled:opacity-50 flex items-center justify-center gap-1">
                  <Loader2 size={14} className={loading ? 'animate-spin' : 'hidden'} /> Analyze Fit & Generate Outreach
                </button>
                <textarea
                  value={outreachDraft}
                  onChange={e => setOutreachDraft(e.target.value)}
                  placeholder="Outreach draft will appear here…"
                  className="w-full rounded-lg bg-white/5 border border-white/10 p-3 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[150px]"
                />
                <div className="flex gap-2">
                  <button onClick={() => navigator.clipboard.writeText(outreachDraft)} className="flex-1 px-3 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5 flex items-center justify-center gap-1">
                    <Copy size={14} /> Copy
                  </button>
                  <button onClick={onSaveOutreach} className="flex-1 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 flex items-center justify-center gap-1">
                    <Save size={14} /> Save to History
                  </button>
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-slate-500">
            <UserPlus size={48} className="mb-3 text-slate-600" />
            <p>Select a job or add one above</p>
          </div>
        )}

        {/* History */}
        {history.length > 0 && (
          <div className="border-t border-white/10 p-4">
            <h4 className="font-medium mb-3">Outreach History</h4>
            <div className="space-y-2 max-h-40 overflow-y-auto">
              {history.map((h, i) => (
                <div key={i} className="rounded-lg border border-white/10 p-3 text-sm">
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-medium">{h.jobTitle}</span>
                    <span className="text-xs text-slate-400">{h.company}</span>
                  </div>
                  <p className="text-slate-400 line-clamp-2">{h.draft}</p>
                  <div className="text-xs text-slate-500 mt-1">{new Date(h.created).toLocaleString()}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

/* ============ Instagram Panel ============ */
function InstagramPanel(props: {
  ideas: string[]
  selectedIdea: string
  setSelectedIdea: (s: string) => void
  captionDraft: string
  setCaptionDraft: (d: string) => void
  hashtags: string[]
  calendar: { date: string; caption: string; hashtags: string[]; status: string }[]
  onGenerateIdeas: () => void
  onGenerateCaption: () => void
  onSaveToCalendar: () => void
  onCopyCaption: () => void
  loading: boolean
}) {
  const { ideas, selectedIdea, setSelectedIdea, captionDraft, setCaptionDraft, hashtags, calendar, onGenerateIdeas, onGenerateCaption, onSaveToCalendar, onCopyCaption, loading } = props

  return (
    <div className="flex h-full">
      {/* Ideas & Generation */}
      <div className="w-72 border-r border-white/10 flex flex-col">
        <div className="p-3 border-b border-white/10">
          <h3 className="font-medium mb-3">Content Ideas</h3>
          <button onClick={onGenerateIdeas} disabled={loading} className="w-full mb-3 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 disabled:opacity-50 flex items-center justify-center gap-1">
            <Loader2 size={14} className={loading ? 'animate-spin' : 'hidden'} /> Generate Ideas
          </button>
          <div className="space-y-1 max-h-[300px] overflow-y-auto">
            {ideas.length === 0 && <div className="text-center text-slate-500 text-xs py-8">Generate ideas to start</div>}
            {ideas.map((idea, i) => (
              <button
                key={i}
                onClick={() => setSelectedIdea(idea)}
                className={`w-full text-left p-3 rounded-lg transition ${selectedIdea === idea ? 'bg-indigo-500/15 border border-indigo-500/30' : 'hover:bg-white/5'}`}
              >
                <p className="text-sm text-slate-300">{idea}</p>
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Caption Generator & Calendar */}
      <div className="flex-1 flex flex-col">
        {selectedIdea ? (
          <>
            <div className="p-4 border-b border-white/10">
              <h3 className="font-medium mb-1">Selected Idea</h3>
              <p className="text-sm text-slate-400">{selectedIdea}</p>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              <div className="rounded-lg border border-white/10 p-4">
                <div className="flex items-center justify-between mb-3">
                  <h4 className="font-medium">Caption Generator</h4>
                </div>
                <button onClick={onGenerateCaption} disabled={loading} className="w-full mb-3 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 disabled:opacity-50 flex items-center justify-center gap-1">
                  <Loader2 size={14} className={loading ? 'animate-spin' : 'hidden'} /> Generate Caption & Hashtags
                </button>
                <textarea
                  value={captionDraft}
                  onChange={e => setCaptionDraft(e.target.value)}
                  placeholder="Generated caption will appear here…"
                  className="w-full rounded-lg bg-white/5 border border-white/10 p-3 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[100px]"
                />
                {hashtags.length > 0 && (
                  <div className="mt-3">
                    <p className="text-xs text-slate-400 mb-1">Hashtags:</p>
                    <div className="flex flex-wrap gap-1">
                      {hashtags.map((tag, i) => (
                        <span key={i} className="text-xs px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300">{tag}</span>
                      ))}
                    </div>
                  </div>
                )}
                <div className="flex gap-2 mt-3">
                  <button onClick={onCopyCaption} className="flex-1 px-3 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5 flex items-center justify-center gap-1">
                    <Copy size={14} /> Copy Caption + Hashtags
                  </button>
                  <button onClick={onSaveToCalendar} className="flex-1 px-3 py-2 rounded-lg bg-indigo-500/20 text-indigo-300 text-sm hover:bg-indigo-500/30 flex items-center justify-center gap-1">
                    <Clock size={14} /> Schedule
                  </button>
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-slate-500">
            <Image size={48} className="mb-3 text-slate-600" />
            <p>Select an idea or generate new ones</p>
          </div>
        )}

        {/* Calendar */}
        {calendar.length > 0 && (
          <div className="border-t border-white/10 p-4">
            <h4 className="font-medium mb-3">Content Calendar</h4>
            <div className="space-y-2 max-h-40 overflow-y-auto">
              {calendar.sort((a, b) => a.date.localeCompare(b.date)).map((entry, i) => (
                <div key={i} className="rounded-lg border border-white/10 p-3 text-sm">
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-medium">{entry.date}</span>
                    <span className={`text-xs px-2 py-0.5 rounded ${entry.status === 'scheduled' ? 'bg-amber-500/20 text-amber-300' : 'bg-emerald-500/20 text-emerald-300'}`}>
                      {entry.status}
                    </span>
                  </div>
                  <p className="text-slate-400 line-clamp-2">{entry.caption}</p>
                  <div className="flex flex-wrap gap-1 mt-1">
                    {entry.hashtags.slice(0, 5).map((tag, j) => (
                      <span key={j} className="text-xs px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300">{tag}</span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

/* ============ Local Generation Helpers (deterministic templates) ============ */

async function generateWhatsAppReply(context: string, tone: string): Promise<string> {
  // Deterministic template-based reply generation
  const templates: Record<string, string[]> = {
    professional: [
      "Thank you for your message. I'll review this and get back to you shortly.",
      "I appreciate you reaching out. Let me check on this and follow up.",
      "Thanks for the update. I'll look into this and respond by end of day.",
    ],
    casual: [
      "Hey! Thanks for the msg. I'll take a look and get back to you.",
      "Got it — thanks for letting me know. Will check on this.",
      "Cheers! I'll review and reply soon.",
    ],
    friendly: [
      "Hi there! Thanks for reaching out. I'll check on this and get back to you soon.",
      "Hey! Appreciate the message. Let me look into it and follow up.",
      "Thanks so much for the update! I'll review and respond shortly.",
    ],
    concise: [
      "Received. Will respond shortly.",
      "Thanks. Checking on this now.",
      "Noted. Will follow up.",
    ],
  }
  const opts = templates[tone] || templates.professional
  // Simple hash of context to pick consistent template
  let hash = 0
  for (let i = 0; i < context.length; i++) hash = ((hash << 5) - hash) + context.charCodeAt(i)
  return opts[Math.abs(hash) % opts.length]
}

async function analyzeLinkedInFit(job: { title: string; company: string; description: string }, profile: any): Promise<{ outreachDraft: string }> {
  const skills = Object.keys(profile.skill || {}).slice(0, 5).join(', ')
  const experience = Object.keys(profile.experience || {}).slice(0, 3).join(', ')
  
  return {
    outreachDraft: `Hi [Name],

I came across the ${job.title} role at ${job.company} and it aligns well with my background in ${skills || 'relevant areas'}. My experience with ${experience || 'related projects'} has prepared me for the challenges this position presents.

I'd welcome the opportunity to discuss how I can contribute to your team. Would you be open to a brief conversation?

Best regards,
[Your Name]`
  }
}

async function generateInstagramIdeas(profile: any): Promise<string[]> {
  const interests = Object.keys(profile.interest || {}).slice(0, 3)
  const skills = Object.keys(profile.skill || {}).slice(0, 3)
  const projects = Object.keys(profile.project || {}).slice(0, 2)
  
  return [
    `Behind-the-scenes of my ${projects[0] || 'latest project'} — tools, challenges, and lessons learned`,
    `${skills[0] || 'Tech'} tip: How I approach ${skills[1] || 'problem-solving'} in daily work`,
    `Weekend project showcase: ${projects[1] || 'building something new'} from concept to deployment`,
    `Career insight: What I wish I knew before starting in ${interests[0] || 'this field'}`,
    `Tool spotlight: My current ${skills[2] || 'development'} stack and why it works for me`,
  ].filter(Boolean)
}

async function generateInstagramCaption(idea: string): Promise<{ caption: string; hashtags: string[] }> {
  const baseTags = ['#tech', '#developer', '#coding', '#softwareengineer', '#programming', '#buildinpublic']
  const ideaTags = idea.toLowerCase().split(' ').filter(w => w.length > 3).slice(0, 3).map(w => `#${w}`)
  
  return {
    caption: `${idea}\n\nSharing my journey — hope this helps someone! 🚀\n\nWhat are you working on this week?`,
    hashtags: [...baseTags, ...ideaTags].slice(0, 15)
  }
}

function extractJobTitle(_url: string, description: string): string {
  const match = description.match(/(?:^|\n)([A-Z][a-zA-Z\s]{5,50}(?:Engineer|Developer|Analyst|Manager|Scientist|Researcher|Intern))/m)
  return match ? match[1].trim() : 'Software Engineering Role'
}

function extractCompany(_url: string, description: string): string {
  const match = description.match(/(?:at|@)\s+([A-Z][a-zA-Z0-9\s&.\-]{2,40})/m)
  return match ? match[1].trim() : 'Company'
}