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
  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PUT', body: body ? JSON.stringify(body) : undefined }),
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
  message_id?: string
  thread_id?: string
  title?: string
  subject?: string
  company?: string | null
  from?: string | null
  deadline?: string | null
  date?: string | null
  keyword?: string | null
  context?: string | null
  source_snippet?: string | null
}

export interface GroundedSourceItem {
  source_api: string
  external_id: string
  title?: string
  year?: number | null
  url?: string | null
}

export interface ResumeTailoringSectionDiff {
  section: string
  before: string
  after: string
}

export interface ResumeTailoringMeta {
  status: 'compiled_1page' | 'overflow_fallback' | 'compiler_unavailable' | 'skipped' | string
  compiler_used: string
  page_count?: number | null
  pdf_filename?: string | null
  pdf_path?: string | null
  pdf_sha256?: string | null
  base_pdf_path?: string | null
  using_tailored_pdf: boolean
  section_diffs?: ResumeTailoringSectionDiff[]
  keywords_highlighted?: string[]
  warning?: string | null
  model_used?: string | null
}

export interface ArxivPreprintItem {
  id: number
  arxiv_id: string
  version: string
  title: string
  authors: string[]
  categories: string[]
  abstract: string
  pdf_url: string | null
  abs_url: string | null
  published_at: string | null
  relevance_score: number | null
  relevance_rationale: string | null
  matched_topics: string[]
  local_pdf_path: string | null
  indexed: boolean
  indexed_at: string | null
  outreach_approval_id: string | null
}

export interface ResearchBriefingBullet {
  arxiv_id: string
  title?: string
  abs_url?: string
  text: string
}

export interface ResearchBriefingItem {
  id: number
  briefing_date: string
  headline: string
  bullets: ResearchBriefingBullet[]
  top_preprint_ids: number[]
  model_used: string | null
  telegram_sent_at: string | null
  created_at: string | null
}

export interface RagCitation {
  arxiv_id: string
  title: string
  page_number: number
  chunk_index: number
  snippet: string
  score: number
}

export interface RagAskResponse {
  ok: boolean
  grounded: boolean
  answer: string
  citations: RagCitation[]
  model_used: string | null
}

export interface StageOutreachResponse {
  ok: boolean
  status: 'staged' | 'already_staged' | 'needs_email_verification' | string
  message?: string
  approval?: Approval
  professor?: {
    id: number
    name: string
    email: string | null
    email_verified: boolean
  }
  preprint_id?: number
  arxiv_id?: string
}

export interface ApprovalPayload {
  to?: string
  subject?: string
  body?: string
  application_url?: string
  form_fields?: Record<string, string>
  grounded_sources?: GroundedSourceItem[]
  resume_tailoring?: ResumeTailoringMeta
  resume_pdf_path?: string | null
  attachment_path?: string | null
  [key: string]: unknown
}

export interface Approval {
  id: string
  action_type: string
  agent_type?: string
  priority?: string
  match_score?: number | null
  model_used?: string | null
  summary?: string | null
  payload_hash?: string
  has_approval_token?: boolean
  execution_result?: {
    dry_run?: boolean
    simulated?: boolean
    message?: string
    screenshot_paths?: string[]
    error?: string
    [key: string]: unknown
  } | null
  user_feedback?: string | null
  recipient?: string | null
  status: string
  payload: ApprovalPayload
  created_at: string
  decided_at?: string | null
  executed_at?: string | null
}

export interface ApprovalEventItem {
  id: number
  approval_id: string
  level: string
  stage: string
  message: string
  meta?: Record<string, unknown>
  created_at: string | null
}

export interface RuntimeConfigData {
  dry_run: boolean
  daily_email_cap: number
  daily_job_app_cap: number
  professor_cooldown_days: number
  followup_delay_days: number
  auto_tailor_resume?: boolean
  auto_prep_dossier?: boolean
  voice_enabled?: boolean
  voice_tts_enabled?: boolean
  telegram_voice_reply?: boolean
  playwright_sandbox_mode?: 'auto' | 'docker_required' | 'local'
  allow_cloud_processing: boolean
  hmac_key_configured: boolean
  effective_calendar_writes_enabled: boolean
  effective_linkedin_publishes_enabled: boolean
  updated_at: string | null
}

export interface VoiceStatus {
  stt_available: boolean
  stt_engines: string[]
  whisper_model?: string
  tts_available: boolean
  tts_engines: string[]
  tts_voice?: string
  voice_enabled: boolean
  voice_tts_enabled: boolean
  telegram_voice_reply: boolean
  recognition_engine?: string | null
  recognition_status?: string
  synthesis_engine?: string | null
}

export interface VoiceCommandCitation {
  arxiv_id: string
  title?: string
  page_number: number
  chunk_index?: number
  snippet?: string
}

export interface VoiceCommandResponse {
  transcript: string
  intent: string
  reply_text: string
  citations: VoiceCommandCitation[]
  pending_approval_ids: string[]
  safety_blocked: boolean
  tts_available: boolean
}

export interface LLMUsageSummary {
  total_requests: number
  total_cost_usd: number
  total_prompt_tokens: number
  total_completion_tokens: number
  by_provider?: Record<string, { requests: number; cost_usd: number; tokens: number }>
  recent?: Array<{
    id: number
    agent_type: string
    provider: string
    model: string
    prompt_tokens: number
    completion_tokens: number
    estimated_cost_usd: number
    latency_ms: number
    fallback_used: boolean
    success: boolean
    error?: string | null
    created_at?: string | null
  }>
  allow_cloud_processing?: boolean
  cloud_warning?: string
}

export interface ScoredOpportunity {
  id: number
  title: string
  company?: string | null
  description?: string | null
  required_skills?: string[]
  eligibility?: string | null
  eligibility_confirmed?: boolean
  location?: string | null
  remote?: boolean | null
  deadline?: string | null
  application_url?: string | null
  source: string
  source_ref?: string | null
  discovered_at?: string | null
  application_status?: string
  application_notes?: string | null
  follow_up_at?: string | null
  score: {
    total: number
    eligible?: boolean | null
    eligibility_reasons?: string[]
    eligibility_blockers?: string[]
    uncertainties?: string[]
    missing_fields?: string[]
    components: Record<string, number>
    matching_skills: string[]
    missing_skills: string[]
    reasons: string[]
    concerns: string[]
    suggested_action: string
  }
}

export interface GeneratedDocument {
  id: number
  document_id?: number
  doc_type: string
  opportunity_id: number | null
  title: string
  version: number
  file_path: string | null
  content: string
  provenance: Record<string, unknown> | null
  created_at?: string | null
}

export interface FlowJob {
  id: number
  name: string
  schedule: string
  timezone?: string
  workflow: string
  enabled: boolean
  is_one_time?: boolean
  missed_policy?: string
  max_retries?: number
  last_run_at: string | null
  next_run_at?: string | null
  last_status: string | null
  last_error: string | null
  last_output?: Record<string, unknown> | null
}

export interface ProfileFact {
  id: number
  category: string
  key: string
  value: string
  provenance: string
  is_verified: boolean
}

export interface ProfessorContactData {
  id: number
  name: string
  institution: string | null
  department: string | null
  email: string | null
  email_verified: boolean
  homepage_url: string | null
  openalex_id: string | null
  semantic_scholar_id: string | null
  research_topics: string[]
  status: string
  last_contacted_at: string | null
  cooldown_until: string | null
  cooldown_active: boolean
  followup_due_at: string | null
  followup_due: boolean
  last_thread_id: string | null
  notes: string | null
  paper_count: number
  created_at: string | null
}

export interface PaperSourceData {
  id: number
  professor_id: number
  source_api: string
  external_id: string
  title: string
  year: number | null
  venue: string | null
  url: string | null
  abstract_snippet: string | null
  raw_response: Record<string, unknown>
  fetched_at: string | null
}

export interface ProfCrmSummary {
  total: number
  by_status: Record<string, number>
  cooldown_active: number
  followup_due: number
  missing_email: number
  professors: ProfessorContactData[]
}

export interface ProfDiscoverResult {
  discovered_professors: number
  new_papers: number
  sources_queried: string[]
  semantic_scholar_rate_limited: boolean
  warnings: string[]
}

export interface UserProfileYamlData {
  path: string
  content: string
  parsed: Record<string, unknown>
}

export interface JobApplicationRunData {
  id: number
  opportunity_id: number
  approval_id: string
  application_url: string
  ats_type: string | null
  status: string
  dry_run: boolean
  screenshot_paths: string[]
  form_fields: Record<string, unknown>
  handoff_reason: string | null
  started_at: string | null
  finished_at: string | null
}

export interface JobDiscoverResult {
  discovered: number
  stored: number
  duplicates_skipped: number
  total_fetched: number
  filtered_out: number
  errors: Array<{ source: string; error: string }>
}

export interface JobScoreStageResult {
  threshold: number
  staged_count: number
  staged: Array<{
    approval_id: string
    opportunity_id: number
    title: string
    company: string | null
    match_score: number
    model_used: string
    application_url: string
    resume_warning?: string | null
  }>
  skipped_low_score: Array<{ opportunity_id: number; title: string; match_score: number }>
  skipped_duplicates: Array<{ opportunity_id: number; title: string; reason: string }>
  errors: Array<{ opportunity_id: number; title: string; error: string }>
}

export interface JobTrackGmailResult {
  checked: number
  updated: number
  skipped_duplicates: number
  events: Array<{
    message_id: string
    application_id: number
    company: string
    classification: string
    new_status: string
    model_used: string
  }>
}

export interface PrepDossier {
  id: number
  dossier_type: 'lab_meeting' | 'job_interview'
  professor_id: number | null
  application_id: number | null
  opportunity_id: number | null
  trigger_message_id: string | null
  title: string
  event_datetime: string | null
  summary: string
  structured_content: {
    executive_brief?: string
    key_papers_breakdown?: Array<{
      paper_source_id?: number
      source_api?: string
      external_id?: string
      title?: string
      year?: number
      url?: string
      core_method?: string
      key_limitation?: string
      talking_point?: string
    }>
    role_and_stack_breakdown?: string[]
    project_overlap_map?: Array<{ project?: string; connection?: string } | string>
    likely_technical_questions?: Array<{ question?: string; answer_framework?: string } | string>
    smart_questions_to_ask?: string[]
    prep_checklist_48h?: string[]
  }
  grounded_sources: Array<{
    source_api?: string
    source_type?: string
    external_id?: string
    title?: string
    company?: string
    url?: string
  }>
  markdown_filename: string | null
  calendar_approval_ids: string[]
  model_used: string | null
  status: 'ready' | 'archived'
  created_at: string | null
  updated_at: string | null
}

export const listPrepDossiers = (params?: { dossier_type?: string; status?: string }) => {
  const qs = new URLSearchParams()
  if (params?.dossier_type) qs.set('dossier_type', params.dossier_type)
  if (params?.status) qs.set('status', params.status)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return api.get<{ ok: boolean; count: number; dossiers: PrepDossier[] }>(`/prep-dossiers${suffix}`)
}

export const getPrepDossier = (id: number) =>
  api.get<{ ok: boolean; dossier: PrepDossier }>(`/prep-dossiers/${id}`)

export const updatePrepDossierStatus = (id: number, status: 'ready' | 'archived') =>
  api.patch<{ ok: boolean; dossier: PrepDossier }>(`/prep-dossiers/${id}`, { status })

export const generatePrepDossier = (body: {
  dossier_type: 'lab_meeting' | 'job_interview'
  professor_id?: number
  application_id?: number
  stage_calendar?: boolean
  event_datetime?: string
  reply_text?: string
  force?: boolean
}) =>
  api.post<{
    ok: boolean
    dossier: PrepDossier
    calendar_staging?: { approval_ids?: string[]; staged_count?: number; deduplicated?: boolean } | null
  }>('/prep-dossiers/generate', body)

export const stagePrepDossierCalendar = (id: number) =>
  api.post<{ ok: boolean; dossier_id: number; staged_count: number; approval_ids: string[]; deduplicated: boolean }>(
    `/prep-dossiers/${id}/stage-calendar`
  )

export const dossierDownloadUrl = (filename: string) =>
  `/api/artifacts/dossiers/${encodeURIComponent(filename)}`

export interface SandboxStatusData {
  ok: boolean
  docker_cli: boolean
  daemon_reachable: boolean
  image_present: boolean
  available: boolean
  image: string
  reason: string
  sandbox_mode: 'auto' | 'docker_required' | 'local'
}

export interface SkillEvolutionRun {
  id: number
  skill_name: string
  baseline_sha256: string
  proposed_sha256: string
  unified_diff: string
  metrics_snapshot: Record<string, unknown>
  rationale: string
  approval_id: string | null
  backup_path: string | null
  status: 'proposed' | 'applied' | 'dry_run_applied' | 'rejected' | 'rolled_back'
  created_at: string | null
}

export interface SkillEvolutionMetricsResponse {
  ok: boolean
  auto_evolvable_skills: string[]
  telemetry: {
    generated_at?: string
    professor_outreach: {
      contacted_count: number
      replied_count: number
      reply_rate: number
      edit_count: number
      edit_rate: number
      avg_edit_distance: number
      top_feedback_rules: string[]
    }
    job_hunter: {
      staged_count: number
      approved_count: number
      rejected_count: number
      approval_rate: number
      rejection_rate: number
      needs_human_handoff_count: number
      needs_human_handoff_rate: number
      applications_total: number
      interview_or_assessment_count: number
      interview_conversion_rate: number
      edit_count: number
      edit_rate: number
      avg_edit_distance: number
      top_feedback_rules: string[]
    }
  }
  runs: SkillEvolutionRun[]
}

export const getSandboxStatus = () => api.get<SandboxStatusData>('/sandbox/status')

export const getSkillEvolutionMetrics = () =>
  api.get<SkillEvolutionMetricsResponse>('/skills/evolution/metrics')

export const proposeSkillEvolution = (skill_name: string) =>
  api.post<{ ok: boolean; status: string; approval_id?: string; run?: SkillEvolutionRun }>(
    '/skills/evolution/propose',
    { skill_name }
  )

export const stageSkillEvolutionRollback = (run_id: number) =>
  api.post<{ ok: boolean; status: string; approval_id?: string; run?: SkillEvolutionRun }>(
    `/skills/evolution/${run_id}/rollback`
  )
