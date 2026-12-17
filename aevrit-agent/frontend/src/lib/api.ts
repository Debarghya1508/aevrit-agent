/** Shared API client for Aevrit Studio — loopback only. */
const BASE = '/api'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    ...init,
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(typeof detail.detail === 'string' ? detail.detail : JSON.stringify(detail))
  }
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: body ? JSON.stringify(body) : undefined }),
  del: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
}

// Types for API requests
export interface HumanSessionInitReq {
  gmail_status: GmailStatus
}

export interface GmailStatus {
  connected: boolean
  email?: string
  messages_total?: number
  scopes?: string[]
}

export interface InboxSummary {
  total_listed: number
  categories: Record<string, number>
  top: { from: string; subject: string; date: string }[]
}

export interface GmailMessage {
  id: string
  thread_id: string
  from_addr: string | null
  to: string | null
  subject: string | null
  snippet: string | null
  date: string | null
  labels: string[]
  category?: string
  has_attachments?: boolean
  body?: string | null
  attachments?: Array<{ filename: string; mime_type: string | null; size: number | null; attachment_id: string }>
}

export interface LocalDraft {
  id: number
  to: string
  subject: string
  body: string
  thread_id: string | null
  source_message_id: string | null
  is_gmail_draft: boolean
  gmail_draft_id: string | null
  created_at: string | null
  updated_at: string | null
}

export interface Deadline {
  id?: number
  title: string
  company?: string | null
  deadline?: string | null
  date?: string | null
  source_snippet?: string | null
}

export interface Approval {
  id: string
  action_type: string
  status: string
  payload: { to: string; subject: string; body: string }
  created_at: string
  decided_at?: string | null
}

export interface ScoredOpportunity {
  id: number
  title: string
  company?: string | null
  description?: string | null
  location?: string | null
  deadline?: string | null
  application_url?: string | null
  source: string
  discovered_at?: string | null
  score: {
    total: number
    components: Record<string, number>
    matching_skills: string[]
    missing_skills: string[]
    reasons: string[]
    concerns: string[]
    suggested_action: string
  }
}

export interface FlowJob {
  id: number
  name: string
  schedule: string
  workflow: string
  enabled: boolean
  last_run_at: string | null
  last_status: string | null
  last_error: string | null
}

export interface ProfileFact {
  id: number
  category: string
  key: string
  value: string
  provenance: string
  is_verified: boolean
}
