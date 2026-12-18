/** OBSIDIAN Browser Intelligence Workspace — Authorized Read-Only Research (Phase 14). */
import { useCallback, useEffect, useState } from 'react'
import {
  Banner,
  Button,
  EmptyState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  inputClass,
} from '../components/ui'
import { ExternalLink, FileCheck2, Globe, Lock, ShieldAlert } from 'lucide-react'

interface BrowserActionLog {
  id: number
  url: string
  domain: string
  action_type: string
  status: string
  http_status: number | null
  reason: string | null
}

interface ExtractedEvidence {
  ref: number
  url: string
  title: string
  format: string
  excerpt_preview: string
}

interface BrowserTask {
  id: string
  objective: string
  authorized: boolean
  mode: string
  status: string
  visited_sources: { ref: number; url: string; domain: string; http_status: number }[]
  extracted_evidence: ExtractedEvidence[]
  report_markdown: string | null
  required_decisions: string[]
  error: string | null
  action_logs?: BrowserActionLog[]
}

interface BrowserPolicies {
  mode: string
  allowed_domains: string[]
  blocked_domains: string[]
}

export default function BrowserIntel() {
  const [policies, setPolicies] = useState<BrowserPolicies | null>(null)
  const [tasks, setTasks] = useState<BrowserTask[]>([])
  const [selected, setSelected] = useState<BrowserTask | null>(null)
  const [objective, setObjective] = useState('')
  const [urlsText, setUrlsText] = useState('')
  const [authorized, setAuthorized] = useState(false)
  const [running, setRunning] = useState(false)
  const [researchMode, setResearchMode] = useState<'quick' | 'technical' | 'academic' | 'comparative' | 'career' | 'extended'>('academic')
  const [researchRunning, setResearchRunning] = useState(false)
  const [reports, setReports] = useState<{ id: string; objective: string; mode: string; source_count: number; created_at: string | null }[]>([])
  const [activeReport, setActiveReport] = useState<Record<string, unknown> | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setErr(null)
    try {
      const [pRes, tRes, rRes] = await Promise.all([
        fetch('/api/browser/policies').then((r) => r.json()),
        fetch('/api/browser/tasks').then((r) => r.json()),
        fetch('/api/research/reports').then((r) => r.json()).catch(() => ({ reports: [] })),
      ])
      setPolicies(pRes)
      const list: BrowserTask[] = tRes.tasks || []
      setTasks(list)
      setSelected((prev) => (prev ? list.find((t) => t.id === prev.id) || list[0] || null : list[0] || null))
      setReports(rRes.reports || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault()
    const urls = urlsText
      .split(/\r?\n|,/)
      .map((u) => u.trim())
      .filter(Boolean)
    if (!objective.trim() || urls.length === 0) return

    setRunning(true)
    setErr(null)
    try {
      const res = await fetch('/api/browser/tasks', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          objective: objective.trim(),
          urls,
          authorized,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Browser task failed')
      setSelected(data)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Browser Intelligence"
        subtitle="Authorized, read-only public source extraction with domain allowlists, SSRF protection, and prompt-injection isolation."
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge tone="accent">read-only</StatusBadge>
            <StatusBadge tone="neutral">{policies?.allowed_domains.length ?? 0} allowed domains</StatusBadge>
          </div>
        }
      />

      {err && <Banner tone="error">{err}</Banner>}

      <Panel>
        <PanelHeader
          title="Authorized Research Task"
          subtitle="Requires explicit user authorization; blocks private IPs, auth/social/payment hosts, and CAPTCHAs"
          icon={<Globe className="w-4 h-4 text-[var(--accent-cyan)]" />}
          actions={
            <button
              type="button"
              onClick={() => {
                setObjective('Research Hermes Agent & FastAPI official metadata')
                setUrlsText('https://api.github.com/repos/fastapi/fastapi\nhttps://example.com')
                setAuthorized(true)
              }}
              className="text-xs font-mono text-[var(--accent-cyan)] hover:underline"
            >
              Load safe public sample
            </button>
          }
        />
        <form onSubmit={handleRun} className="p-4 space-y-3">
          <input
            className={inputClass + ' w-full'}
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="Research objective (e.g., Compare AI/ML internship requirements from official pages)..."
          />
          <textarea
            className={inputClass + ' w-full h-20 font-mono text-xs'}
            value={urlsText}
            onChange={(e) => setUrlsText(e.target.value)}
            placeholder="Target public URLs (one per line)..."
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-[var(--text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={authorized}
                onChange={(e) => setAuthorized(e.target.checked)}
              />
              <Lock className="w-3.5 h-3.5 text-[var(--accent-cyan)]" />
              Explicitly authorize read-only fetch for this session (no cookies or credentials shared)
            </label>
            <Button type="submit" disabled={running || !objective.trim() || !urlsText.trim()}>
              {running ? 'Extracting...' : 'Execute Research Task'}
            </Button>
          </div>
        </form>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Panel className="lg:col-span-1">
          <PanelHeader
            title="Task History"
            subtitle="Persisted browser audit records"
            icon={<FileCheck2 className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          {tasks.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No browser tasks yet"
                description="Authorize and run a public research task above."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-subtle)] max-h-[420px] overflow-y-auto">
              {tasks.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setSelected(t)}
                  className={`w-full text-left p-3.5 space-y-1.5 hover:bg-[var(--surface-elevated)] ${
                    selected?.id === t.id ? 'bg-[var(--surface-elevated)] border-l-2 border-[var(--accent-cyan)]' : ''
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge
                      tone={t.status === 'completed' ? 'ok' : t.status === 'blocked' ? 'warn' : 'danger'}
                    >
                      {t.status}
                    </StatusBadge>
                    <span className="text-[11px] font-mono text-[var(--text-muted)]">
                      {t.visited_sources.length} sources
                    </span>
                  </div>
                  <div className="text-xs text-[var(--text-primary)] line-clamp-2">{t.objective}</div>
                </button>
              ))}
            </div>
          )}
        </Panel>

        <Panel className="lg:col-span-2">
          <PanelHeader
            title="Extracted Evidence & Action Log"
            subtitle="Untrusted webpage content isolated; cookies and credentials never stored"
            icon={<ShieldAlert className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          {!selected ? (
            <div className="p-6">
              <EmptyState
                title="No task selected"
                description="Select a browser research task to inspect visited sources, extracted evidence, and action logs."
              />
            </div>
          ) : (
            <div className="p-4 space-y-4">
              {selected.required_decisions.length > 0 && (
                <Banner tone="warn">{selected.required_decisions.join(' | ')}</Banner>
              )}

              {selected.extracted_evidence.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-mono uppercase text-[var(--text-muted)]">
                    Extracted Evidence ({selected.extracted_evidence.length})
                  </div>
                  {selected.extracted_evidence.map((ev) => (
                    <div
                      key={ev.ref}
                      className="p-3 border border-[var(--border-subtle)] rounded bg-[var(--surface-base)] space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-medium text-[var(--accent-cyan)]">
                          [Source {ev.ref}] {ev.title}
                        </span>
                        <span className="text-[11px] font-mono text-[var(--text-muted)] flex items-center gap-1">
                          <ExternalLink className="w-3 h-3" />
                          {ev.format}
                        </span>
                      </div>
                      <div className="text-[11px] font-mono text-[var(--text-muted)] truncate">{ev.url}</div>
                      <div className="text-xs text-[var(--text-secondary)]">{ev.excerpt_preview}</div>
                    </div>
                  ))}
                </div>
              )}

              {selected.action_logs && selected.action_logs.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-xs font-mono uppercase text-[var(--text-muted)]">
                    Action Audit Log ({selected.action_logs.length})
                  </div>
                  <div className="divide-y divide-[var(--border-subtle)] border border-[var(--border-subtle)] rounded">
                    {selected.action_logs.map((log) => (
                      <div key={log.id} className="p-2.5 text-xs flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-mono text-[var(--text-primary)] truncate">{log.url}</div>
                          <div className="text-[11px] text-[var(--text-muted)]">{log.reason}</div>
                        </div>
                        <StatusBadge
                          tone={log.status === 'allowed' ? 'ok' : log.status === 'blocked' ? 'warn' : 'danger'}
                        >
                          {log.status}
                        </StatusBadge>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </Panel>
      </div>

      {/* AEVRIT DEEP RESEARCH */}
      <Panel>
        <PanelHeader
          title="Deep Research Engine"
          subtitle="Question decomposition, source authority/date checks, epistemic separation, and Markdown/DOCX export"
          icon={<FileCheck2 className="w-4 h-4 text-[var(--accent-cyan)]" />}
          actions={
            <div className="flex items-center gap-2">
              <select
                aria-label="Research mode"
                className={inputClass + ' text-xs'}
                value={researchMode}
                onChange={(e) => setResearchMode(e.target.value as typeof researchMode)}
              >
                <option value="quick">quick</option>
                <option value="technical">technical</option>
                <option value="academic">academic</option>
                <option value="comparative">comparative</option>
                <option value="career">career</option>
                <option value="extended">extended</option>
              </select>
              <Button
                type="button"
                disabled={researchRunning || !objective.trim()}
                onClick={async () => {
                  setResearchRunning(true)
                  setErr(null)
                  try {
                    const urls = urlsText
                      .split(/\r?\n|,/)
                      .map((u) => u.trim())
                      .filter(Boolean)
                    const res = await fetch('/api/research/run', {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({
                        objective: objective.trim(),
                        mode: researchMode,
                        urls,
                        authorized,
                      }),
                    })
                    const data = await res.json()
                    if (!res.ok) throw new Error(data.detail || 'Deep research failed')
                    setActiveReport(data)
                    await loadAll()
                  } catch (e) {
                    setErr(e instanceof Error ? e.message : String(e))
                  } finally {
                    setResearchRunning(false)
                  }
                }}
              >
                {researchRunning ? 'Synthesizing...' : 'Run Deep Research'}
              </Button>
            </div>
          }
        />
        <div className="p-4 space-y-3">
          {activeReport && (
            <div className="p-3 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)] space-y-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[var(--accent-cyan)]">
                  Report {String(activeReport.id || '').slice(0, 10)} • {String(activeReport.mode || '')}
                </span>
                <div className="flex items-center gap-2">
                  <a
                    href={`/api/research/reports/${String(activeReport.id)}/export?fmt=md`}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono text-[11px] text-[var(--accent-cyan)] hover:underline"
                  >
                    Export MD
                  </a>
                  <a
                    href={`/api/research/reports/${String(activeReport.id)}/export?fmt=docx`}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono text-[11px] text-[var(--accent-cyan)] hover:underline"
                  >
                    Export DOCX
                  </a>
                </div>
              </div>
              <pre className="text-[11px] font-mono text-[var(--text-secondary)] whitespace-pre-wrap max-h-60 overflow-y-auto">
                {String(activeReport.report_markdown || '')}
              </pre>
            </div>
          )}
          {reports.length > 0 && (
            <div className="divide-y divide-[var(--border-subtle)] border border-[var(--border-subtle)] rounded">
              {reports.slice(0, 5).map((r) => (
                <div key={r.id} className="p-2.5 text-xs flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-[var(--text-primary)] truncate">{r.objective}</div>
                    <div className="text-[11px] font-mono text-[var(--text-muted)]">
                      {r.mode} • {r.source_count} sources
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <a
                      href={`/api/research/reports/${r.id}/export?fmt=md`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] font-mono text-[var(--accent-cyan)] hover:underline"
                    >
                      MD
                    </a>
                    <a
                      href={`/api/research/reports/${r.id}/export?fmt=docx`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] font-mono text-[var(--accent-cyan)] hover:underline"
                    >
                      DOCX
                    </a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </Panel>
    </div>
  )
}
