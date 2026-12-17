/** Career — Opportunity detail page with notes, docs, follow-ups */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Calendar, FileText, Bell, Clock, Star, X, ChevronLeft, Loader2, 
  Download, Copy, Edit, Trash2, AlertCircle, CheckCircle, MessageSquare, Send
} from 'lucide-react'

interface Opportunity {
  id: number
  title: string
  company: string | null
  description: string | null
  location: string | null
  deadline: string | null
  application_url: string | null
  source: string
  score?: any
  created_at?: string
}

interface ApplicationItem {
  id: number
  status: string
  notes: string | null
  follow_up_at: string | null
  opportunity_id: number
  opportunity: Opportunity
}

interface Document {
  id: number
  doc_type: 'resume' | 'cover_letter' | 'networking_draft'
  title: string
  opportunity_id: number | null
  version: number
  file_path: string | null
  created_at: string
}

interface Deadline {
  id?: number
  title: string
  company?: string | null
  deadline?: string | null
  days_remaining?: number
  is_overdue?: boolean
}

export default function OpportunityDetail({ opportunityId, onBack }: { opportunityId: number; onBack: () => void }) {
  const [opportunity, setOpportunity] = useState<Opportunity | null>(null)
  const [application, setApplication] = useState<ApplicationItem | null>(null)
  const [documents, setDocuments] = useState<Document[]>([])
  const [deadlines, setDeadlines] = useState<Deadline[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  const loadOpportunity = useCallback(async () => {
    try {
      const res = await api.get<{ opportunity: Opportunity }>(`/career/opportunities/${opportunityId}`)
      setOpportunity(res.opportunity)
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunityId])

  const loadApplication = useCallback(async () => {
    try {
      const res = await api.get<{ applications: ApplicationItem[] }>('/career/applications')
      const app = res.applications.find(a => a.opportunity_id === opportunityId)
      setApplication(app || null)
    } catch { /* */ }
  }, [opportunityId])

  const loadDocuments = useCallback(async () => {
    if (!opportunity) return
    try {
      const res = await api.get<{ documents: Document[] }>(`/documents?opportunity_id=${opportunityId}`)
      setDocuments(res.documents || [])
    } catch { /* */ }
  }, [opportunityId, opportunity])

  const loadDeadlines = useCallback(async () => {
    try {
      const res = await api.get<{ deadlines: Deadline[] }>('/gmail/deadlines')
      setDeadlines(res.deadlines.filter(d => d.title?.toLowerCase().includes((opportunity?.title || '').toLowerCase())).slice(0, 5))
    } catch { /* */ }
  }, [opportunity])

  useEffect(() => {
    setLoading(true)
    loadOpportunity().finally(() => setLoading(false))
  }, [loadOpportunity])

  useEffect(() => {
    if (opportunity) {
      loadApplication()
      loadDocuments()
      loadDeadlines()
    }
  }, [opportunity, loadApplication, loadDocuments, loadDeadlines])

  const handleStatusChange = useCallback(async (newStatus: string) => {
    if (!application) return
    try {
      await api.post('/career/applications', {
        opportunity_id: opportunityId,
        status: newStatus,
        notes: application.notes,
        follow_up_at: application.follow_up_at,
      })
      loadApplication()
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunityId, application, loadApplication])

  const handleNotesChange = useCallback(async (notes: string) => {
    if (!application) return
    try {
      await api.post('/career/applications', {
        opportunity_id: opportunityId,
        status: application.status,
        notes,
        follow_up_at: application.follow_up_at,
      })
      setApplication({ ...application, notes })
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunityId, application])

  const handleFollowUpChange = useCallback(async (date: string) => {
    if (!application) return
    try {
      await api.post('/career/applications', {
        opportunity_id: opportunityId,
        status: application.status,
        notes: application.notes,
        follow_up_at: date,
      })
      setApplication({ ...application, follow_up_at: date })
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunityId, application])

  const handleGenerateResume = useCallback(async () => {
    if (!opportunity) return
    try {
      const res = await api.post<{ document: any }>('/documents/resume', { opportunity_id: opportunityId })
      loadDocuments()
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunityId, opportunity])

  const handleGenerateCoverLetter = useCallback(async () => {
    if (!opportunity) return
    try {
      await api.post('/documents/cover-letter', { opportunity_id: opportunityId })
      loadDocuments()
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunityId])

  const handlePrepareReply = useCallback(async () => {
    if (!opportunity?.application_url) return
    try {
      const res = await api.post('/gmail/reply/prepare', { message_id: 'new-application' })
    } catch (e) {
      setErr(String(e))
    }
  }, [opportunity])

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <Loader2 size={32} className="animate-spin text-indigo-400" />
      </div>
    )
  }

  if (!opportunity) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center text-slate-500">
        <X size={48} className="mb-3" />
        <p>{err || 'Opportunity not found'}</p>
        <button onClick={onBack} className="mt-4 px-4 py-2 rounded-lg bg-indigo-500/20 text-indigo-300">
          Back to Pipeline
        </button>
      </div>
    )
  }

  const daysLeft = opportunity.deadline
    ? Math.ceil((new Date(opportunity.deadline).getTime() - Date.now()) / (1000 * 60 * 60 * 24))
    : null

  const isOverdue = daysLeft !== null && daysLeft < 0

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between p-4 border-b border-white/10">
        <button onClick={onBack} className="flex items-center gap-2 text-slate-400 hover:text-slate-200">
          <ChevronLeft size={16} /> Back to Pipeline
        </button>
        <span className="text-xs rounded-full px-2 py-0.5 bg-emerald-500/20 text-emerald-300">
          {application?.status || 'discovered'}
        </span>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-4 space-y-6">
        {/* Opportunity Info */}
        <div className="rounded-xl border border-white/10 p-4 space-y-3">
          <h3 className="text-xl font-semibold">{opportunity.title}</h3>
          {opportunity.company && <p className="text-slate-400">{opportunity.company}</p>}
          
          <div className="grid gap-2 sm:grid-cols-2 text-sm">
            {opportunity.location && (
              <div className="flex items-center gap-2 text-slate-300">
                <MapPin size={14} className="text-slate-500" /> {opportunity.location}
              </div>
            )}
            {opportunity.deadline && (
              <div className="flex items-center gap-2">
                {isOverdue ? (
                  <AlertCircle size={14} className="text-red-400" />
                ) : daysLeft === 0 ? (
                  <Clock size={14} className="text-amber-400" />
                ) : (
                  <Calendar size={14} className={daysLeft < 7 ? "text-amber-400" : "text-emerald-400"} />
                )}
                <span className={isOverdue ? "text-red-400" : daysLeft === 0 ? "text-amber-400" : "text-emerald-300"}>
                  {daysLeft < 0 ? `Overdue by ${Math.abs(daysLeft)} days` : daysLeft === 0 ? 'Due today!' : `${daysLeft} days remaining`}
                </span>
              </div>
            )}
          </div>

          {opportunity.description && (
            <div className="mt-3">
              <h4 className="text-sm font-medium mb-1">Description</h4>
              <p className="text-sm text-slate-300 whitespace-pre-wrap line-clamp-5">{opportunity.description}</p>
            </div>
          )}
        </div>

        {/* Application Status */}
        <div className="rounded-xl border border-white/10 p-4 space-y-3">
          <h3 className="font-medium flex items-center gap-2">
            <Star size={16} /> Application Status
          </h3>
          
          <div className="space-y-3">
            {/* Notes */}
            <div>
              <label className="text-xs text-slate-400 mb-1 block">Notes</label>
              <textarea
                value={application?.notes || ''}
                onChange={e => handleNotesChange(e.target.value)}
                placeholder="Add notes about this application..."
                className="w-full rounded-lg bg-white/5 border border-white/10 p-2 text-sm text-slate-100 outline-none focus:border-indigo-400 min-h-[80px]"
              />
            </div>

            {/* Follow-up */}
            <div className="flex items-center gap-3">
              <div>
                <label className="text-xs text-slate-400 block">Follow-up</label>
                <input
                  type="date"
                  value={application?.follow_up_at ? new Date(application.follow_up_at).toISOString().split('T')[0] : ''}
                  onChange={e => handleFollowUpChange(e.target.value)}
                  className="rounded-lg bg-white/5 border border-white/10 px-2 py-1 text-sm text-slate-100 outline-none focus:border-indigo-400"
                />
              </div>
              <button 
                onClick={() => application?.follow_up_at && handleFollowUpChange('')}
                className="px-2 py-1 rounded-lg bg-red-500/10 text-red-300 text-xs hover:bg-red-500/20"
              >
                Clear
              </button>
            </div>

            {/* Status Actions */}
            <div>
              <label className="text-xs text-slate-400 mb-2 block">Status</label>
              <div className="flex flex-wrap gap-2">
                {[
                  'discovered', 'shortlisted', 'interested', 'preparing_application', 'ready_for_review',
                  'applied', 'interview_scheduled', 'assessment_pending', 'offer_received', 'rejected', 'withdrawn', 'archived'
                ].map(status => (
                  <button
                    key={status}
                    onClick={() => handleStatusChange(status)}
                    className={`text-xs px-2.5 py-1 rounded-full transition ${
                      (application?.status || 'discovered') === status
                        ? 'bg-indigo-500/20 text-indigo-300 font-medium border border-indigo-500/30'
                        : 'bg-white/5 text-slate-400 hover:bg-white/10'
                    }`}
                  >
                    {status.replace('_', ' ').replace(/\b\w/g, l => l.toUpperCase())}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Documents */}
        <div className="rounded-xl border border-white/10 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-medium flex items-center gap-2">
              <FileText size={16} /> Documents
            </h3>
            <div className="flex gap-2">
              <button onClick={handleGenerateResume} className="px-2.5 py-1.5 rounded-lg bg-emerald-500/20 text-emerald-300 text-xs hover:bg-emerald-500/30">
                Generate Resume
              </button>
              <button onClick={handleGenerateCoverLetter} className="px-2.5 py-1.5 rounded-lg bg-indigo-500/20 text-indigo-300 text-xs hover:bg-indigo-500/30">
                Cover Letter
              </button>
            </div>
          </div>

          {documents.length === 0 ? (
            <p className="text-sm text-slate-500">No documents generated yet.</p>
          ) : (
            <div className="space-y-2">
              {documents.map(doc => (
                <div key={doc.id} className="rounded-lg border border-white/10 p-3 flex items-center justify-between">
                  <div>
                    <p className="font-medium text-sm">{doc.title}</p>
                    <p className="text-xs text-slate-400">Version {doc.version} • {new Date(doc.created_at).toLocaleString()}</p>
                  </div>
                  <div className="flex gap-2">
                    <button className="px-2 py-1 rounded-lg bg-white/5 border border-white/10 text-slate-300 hover:bg-white/10">
                      <Download size={12} />
                    </button>
                    <button className="px-2 py-1 rounded-lg bg-blue-500/20 text-blue-300 hover:bg-blue-500/30">
                      <Copy size={12} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Action Buttons */}
        <div className="flex gap-3">
          <button 
            onClick={handlePrepareReply}
            className="flex-1 px-4 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5 flex items-center justify-center gap-2"
          >
            <MessageSquare size={14} /> Prepare Reply
          </button>
          <button 
            onClick={() => opportunity.application_url && window.open(opportunity.application_url, '_blank')}
            disabled={!opportunity.application_url}
            className="flex-1 px-4 py-2 rounded-lg bg-emerald-500/20 text-emerald-300 text-sm hover:bg-emerald-500/30 disabled:opacity-50 flex items-center justify-center gap-2"
          >
            <Send size={14} /> Apply Now
          </button>
        </div>
      </div>
    </div>
  )
}

const MapPin = (size: { size?: number }) => <svg width={size.size || 16} height={size.size || 16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M20 16v-7a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v7"></path><path d="M12 12a3 3 0 1 0 0-6 3 3 0 0 0 0 6"></path></svg>