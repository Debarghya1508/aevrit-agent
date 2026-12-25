/** Personal Knowledge Base & Grounded RAG Workspace (Phase 11). */
import { useCallback, useEffect, useRef, useState } from 'react'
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
import {
  Database,
  Eye,
  EyeOff,
  FileText,
  FolderPlus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from 'lucide-react'

interface KnowledgeSource {
  id: number
  path: string
  label: string
  enabled: boolean
  sensitivity: string
  last_indexed_at: string | null
  doc_count: number
  status: string
  error: string | null
}

interface KnowledgeDocument {
  id: number
  source_id: number | null
  file_path: string
  title: string
  file_type: string
  content_hash: string
  size_bytes: number
  sensitivity: string
  excluded: boolean
  chunk_count: number
  status: string
  indexed_at: string | null
}

interface KnowledgeChunkPreview {
  id: number
  chunk_index: number
  heading: string | null
  content: string
  char_count: number
}

interface Citation {
  ref: number
  doc_id: number
  chunk_id: number
  title: string
  file_path: string
  file_type: string
  sensitivity: string
  chunk_index: number
  heading: string | null
  snippet: string
  score: number
  vector_sim: number
  fts_rank: number | null
}

interface RagResponse {
  query: string
  answer: string
  citations: Citation[]
  insufficient_evidence: boolean
  abstained?: boolean
  intent?: string
  contradictions?: string[]
  claim_verification?: { claims_with_citations: number; verified_claims: number; all_citations_valid: boolean }
  retried: boolean
  privacy_blocked: boolean
  synthesized_by?: string
  latency_ms: number
}

interface KnowledgeStats {
  sources: number
  documents: number
  chunks: number
  fts_entries: number
  retrieval_mode: string
  embedding_dim: number
}

export default function Knowledge() {
  const [stats, setStats] = useState<KnowledgeStats | null>(null)
  const [sources, setSources] = useState<KnowledgeSource[]>([])
  const [docs, setDocs] = useState<KnowledgeDocument[]>([])
  const [docSearch, setDocSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Add source form
  const [folderPath, setFolderPath] = useState('')
  const [folderLabel, setFolderLabel] = useState('')
  const [folderSensitivity, setFolderSensitivity] = useState<'private' | 'public' | 'restricted'>('private')
  const [indexing, setIndexing] = useState(false)

  // Grounded RAG query
  const [ragQuery, setRagQuery] = useState('')
  const [ragResult, setRagResult] = useState<RagResponse | null>(null)
  const [querying, setQuerying] = useState(false)

  // Preview inspector
  const [previewDoc, setPreviewDoc] = useState<KnowledgeDocument | null>(null)
  const [previewChunks, setPreviewChunks] = useState<KnowledgeChunkPreview[]>([])
  const previewRef = useRef<HTMLDivElement>(null)
  const [vaultAudit, setVaultAudit] = useState<{ dpapi_available?: boolean; allow_cloud_processing?: boolean; pipelines_enforced?: string[] } | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const [stRes, srcRes, docRes, vRes] = await Promise.all([
        fetch('/api/knowledge/stats').then((r) => r.json()),
        fetch('/api/knowledge/sources').then((r) => r.json()),
        fetch(`/api/knowledge/documents?include_excluded=true${docSearch ? `&search=${encodeURIComponent(docSearch)}` : ''}`).then((r) => r.json()),
        fetch('/api/vault/audit').then((r) => r.json()).catch(() => null),
      ])
      setStats(stRes)
      setSources(srcRes.sources || [])
      setDocs(docRes.documents || [])
      setVaultAudit(vRes)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [docSearch])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleAddSource = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!folderPath.trim()) return
    setIndexing(true)
    setErr(null)
    setNotice(null)
    try {
      const res = await fetch('/api/knowledge/sources', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          path: folderPath.trim(),
          label: folderLabel.trim() || undefined,
          sensitivity: folderSensitivity,
          auto_index: true,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to add source')
      setFolderPath('')
      setFolderLabel('')
      const st = data.stats || {}
      setNotice(`Indexed folder: ${st.indexed ?? 0} new, ${st.updated ?? 0} updated, ${st.unchanged ?? 0} unchanged.`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setIndexing(false)
    }
  }

  const handleReindex = async (sourceId: number) => {
    setIndexing(true)
    setErr(null)
    try {
      const res = await fetch(`/api/knowledge/sources/${sourceId}/reindex`, { method: 'POST' })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Reindex failed')
      const st = data.stats || {}
      setNotice(`Reindex complete: ${st.indexed ?? 0} new, ${st.updated ?? 0} updated, ${st.deleted ?? 0} deleted.`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setIndexing(false)
    }
  }

  const handleRemoveSource = async (sourceId: number) => {
    setErr(null)
    try {
      const res = await fetch(`/api/knowledge/sources/${sourceId}`, { method: 'DELETE' })
      if (!res.ok) throw new Error('Failed to remove source')
      setNotice('Authorized source and derived document chunks removed.')
      if (previewDoc?.source_id === sourceId) {
        setPreviewDoc(null)
        setPreviewChunks([])
      }
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  useEffect(() => {
    if (previewDoc) previewRef.current?.focus()
  }, [previewDoc])

  const handlePreview = async (doc: Pick<KnowledgeDocument, 'id'>) => {
    try {
      const res = await fetch(`/api/knowledge/documents/${doc.id}`)
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to load document preview')
      setPreviewDoc(data.document)
      setPreviewChunks(data.chunks || [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleToggleExclude = async (doc: KnowledgeDocument) => {
    try {
      const res = await fetch(`/api/knowledge/documents/${doc.id}/exclude`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ excluded: !doc.excluded }),
      })
      if (!res.ok) throw new Error('Failed to update exclusion')
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleDeleteDoc = async (docId: number) => {
    try {
      const res = await fetch(`/api/knowledge/documents/${docId}`, { method: 'DELETE' })
      if (!res.ok) throw new Error('Failed to delete document')
      if (previewDoc?.id === docId) {
        setPreviewDoc(null)
        setPreviewChunks([])
      }
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleRagQuery = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!ragQuery.trim()) return
    setQuerying(true)
    setErr(null)
    try {
      const res = await fetch('/api/knowledge/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: ragQuery.trim(), limit: 5, synthesize_with_hermes: false }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Query failed')
      setRagResult(data)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setQuerying(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Knowledge Base"
        subtitle="Local indexing with SQLite full-text search and hashed subword matching, with source citations."
        actions={
          stats ? (
            <div className="flex items-center gap-2 text-xs font-mono text-[var(--text-secondary)]">
              <StatusBadge tone="accent">{stats.documents} docs</StatusBadge>
              <StatusBadge tone="neutral">{stats.chunks} chunks</StatusBadge>
              <StatusBadge tone="neutral">FTS5 + hashed matching</StatusBadge>
            </div>
          ) : null
        }
      />

      {err && <Banner tone="error">{err}</Banner>}
      {notice && <Banner tone="success">{notice}</Banner>}

      {/* Grounded RAG Search */}
      <Panel>
        <PanelHeader
          title="Grounded Knowledge Query"
          subtitle="Hybrid FTS5 BM25 + dense vector search with bounded context and source citations"
          icon={<Sparkles className="w-4 h-4 text-[var(--accent-cyan)]" />}
        />
        <form onSubmit={handleRagQuery} className="p-4 flex gap-2">
          <input
            className={inputClass + ' flex-1'}
            value={ragQuery}
            onChange={(e) => setRagQuery(e.target.value)}
            placeholder="Ask a question grounded in your indexed documents and verified memory..."
          />
          <Button type="submit" disabled={querying || !ragQuery.trim()}>
            <Search className="w-3.5 h-3.5 mr-1.5" />
            {querying ? 'Searching...' : 'Query KB'}
          </Button>
        </form>

        {ragResult && (
          <div className="px-4 pb-4 space-y-3 border-t border-[var(--border-subtle)] pt-3">
            <div className="flex items-center justify-between text-xs text-[var(--text-muted)] font-mono">
              <span>
                {ragResult.insufficient_evidence ? 'ABSTAINED (INSUFFICIENT EVIDENCE)' : 'GROUNDED RESULT'}
                {ragResult.intent ? ` • ${ragResult.intent}` : ''}
                {ragResult.retried ? ' • RETRIED' : ''}
                {ragResult.claim_verification ? ` • CITATIONS ${ragResult.claim_verification.verified_claims}/${ragResult.claim_verification.claims_with_citations}` : ''}
                {ragResult.privacy_blocked ? ' • CLOUD BLOCKED (LOCAL ONLY)' : ''}
              </span>
              <span>{ragResult.latency_ms} ms</span>
            </div>
            {ragResult.contradictions && ragResult.contradictions.length > 0 && (
              <Banner tone="warn">{ragResult.contradictions.join(' ')}</Banner>
            )}
            <div className="text-sm text-[var(--text-primary)] whitespace-pre-wrap leading-relaxed bg-[var(--surface-base)] p-3 border border-[var(--border-subtle)] rounded">
              {ragResult.answer}
            </div>
            {ragResult.citations.length > 0 && (
              <div className="space-y-2">
                <div className="text-xs font-mono uppercase tracking-wider text-[var(--text-muted)]">
                  Source Citations ({ragResult.citations.length})
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {ragResult.citations.map((c) => (
                    <div
                      key={`${c.doc_id}-${c.chunk_id}`}
                      className="p-2.5 border border-[var(--border-subtle)] rounded bg-[var(--surface-elevated)] text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[var(--accent-cyan)] truncate">
                          [Source {c.ref}] {c.title}
                        </span>
                        <span className="font-mono text-[var(--text-muted)] shrink-0">
                          chunk #{c.chunk_index} • {c.score.toFixed(4)}
                        </span>
                      </div>
                      <div className="text-[11px] font-mono text-[var(--text-muted)] truncate">{c.file_path}</div>
                      <div className="text-[var(--text-secondary)] line-clamp-3">{c.snippet}</div>
                      <button type="button" onClick={() => void handlePreview({ id: c.doc_id })} className="text-[var(--accent-cyan)] hover:underline">Inspect source</button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Authorized Sources */}
        <Panel className="lg:col-span-1">
          <PanelHeader
            title="Authorized Folders"
            subtitle="Only explicitly added directories are indexed"
            icon={<Database className="w-4 h-4 text-[var(--accent-cyan)]" />}
          />
          <form onSubmit={handleAddSource} className="p-4 space-y-2.5 border-b border-[var(--border-subtle)]">
            <input
              className={inputClass + ' w-full'}
              value={folderPath}
              onChange={(e) => setFolderPath(e.target.value)}
              placeholder="C:\Users\...\Documents\Notes"
            />
            <div className="flex gap-2">
              <input
                className={inputClass + ' flex-1 min-w-0'}
                value={folderLabel}
                onChange={(e) => setFolderLabel(e.target.value)}
                placeholder="Label (optional)"
              />
              <select
                className="rounded-md border border-[var(--border-subtle)] bg-[var(--surface-base)] px-2.5 py-2 text-xs text-[var(--text-primary)] shrink-0"
                value={folderSensitivity}
                onChange={(e) => setFolderSensitivity(e.target.value as 'private' | 'public' | 'restricted')}
              >
                <option value="private">private</option>
                <option value="public">public</option>
                <option value="restricted">restricted</option>
              </select>
            </div>
            <Button type="submit" disabled={indexing || !folderPath.trim()} className="w-full justify-center">
              <FolderPlus className="w-3.5 h-3.5 mr-1.5" />
              {indexing ? 'Indexing...' : 'Authorize & Index Folder'}
            </Button>
          </form>

          <div className="divide-y divide-[var(--border-subtle)]">
            {sources.length === 0 ? (
              <div className="p-4">
                <EmptyState
                  title="No authorized folders"
                  description="Add a local folder path above to index PDF, Markdown, TXT, DOCX, CSV, or code files."
                />
              </div>
            ) : (
              sources.map((src) => (
                <div key={src.id} className="p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-[var(--text-primary)] truncate">{src.label}</span>
                    <StatusBadge
                      tone={src.status === 'indexed' ? 'ok' : src.status === 'error' ? 'danger' : 'neutral'}
                    >
                      {src.doc_count} docs
                    </StatusBadge>
                  </div>
                  <div className="text-[11px] font-mono text-[var(--text-muted)] truncate">{src.path}</div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-[11px] font-mono text-[var(--text-secondary)]">{src.sensitivity}</span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleReindex(src.id)}
                        className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-cyan)]"
                        title="Reindex folder"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRemoveSource(src.id)}
                        className="p-1 text-[var(--text-secondary)] hover:text-[var(--status-critical)]"
                        title="Remove authorized folder"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </Panel>

        {/* Indexed Documents & Preview */}
        <Panel className="lg:col-span-2">
          <PanelHeader
            title="Indexed Documents"
            subtitle="Incremental SHA-256 tracking with exclusion & deletion propagation"
            icon={<FileText className="w-4 h-4 text-[var(--accent-cyan)]" />}
            actions={
              <input
                className={inputClass + ' w-56'}
                value={docSearch}
                onChange={(e) => setDocSearch(e.target.value)}
                placeholder="Filter documents..."
              />
            }
          />

          {loading ? (
            <div className="p-6 text-sm text-[var(--text-muted)] font-mono">Loading knowledge index...</div>
          ) : docs.length === 0 ? (
            <div className="p-6">
              <EmptyState
                title="No indexed documents"
                description="Authorize a folder on the left to build your local knowledge index."
              />
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-subtle)] max-h-[420px] overflow-y-auto">
              {docs.map((doc) => (
                <div
                  key={doc.id}
                  className={`p-3 flex items-center justify-between gap-3 hover:bg-[var(--surface-elevated)] ${
                    doc.excluded ? 'opacity-50' : ''
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-[var(--text-primary)] truncate">{doc.title}</span>
                      <StatusBadge tone="neutral">{doc.file_type}</StatusBadge>
                      <span className="text-[11px] font-mono text-[var(--text-muted)]">
                        {doc.chunk_count} chunks
                      </span>
                    </div>
                    <div className="text-[11px] font-mono text-[var(--text-muted)] truncate">{doc.file_path}</div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handlePreview(doc)}
                      className="px-2 py-1 text-xs border border-[var(--border-subtle)] rounded text-[var(--text-secondary)] hover:text-[var(--accent-cyan)]"
                      title="Inspect chunks"
                    >
                      Preview
                    </button>
                    <button
                      type="button"
                      onClick={() => handleToggleExclude(doc)}
                      className="p-1.5 text-[var(--text-secondary)] hover:text-[var(--accent-cyan)]"
                      title={doc.excluded ? 'Include in index' : 'Exclude from index'}
                    >
                      {doc.excluded ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteDoc(doc.id)}
                      className="p-1.5 text-[var(--text-secondary)] hover:text-[var(--status-critical)]"
                      title="Delete document from index"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {previewDoc && (
            <div ref={previewRef} tabIndex={-1} aria-label="Knowledge document preview" className="border-t border-[var(--border-subtle)] p-4 bg-[var(--surface-base)] space-y-2">
              <div className="flex items-center justify-between">
                <div className="text-xs font-mono text-[var(--accent-cyan)]">
                  PREVIEW: {previewDoc.title} ({previewChunks.length} chunks)
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setPreviewDoc(null)
                    setPreviewChunks([])
                  }}
                  className="text-xs text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                >
                  Close
                </button>
              </div>
              <div className="space-y-2 max-h-60 overflow-y-auto">
                {previewChunks.map((ch) => (
                  <div key={ch.id} className="p-2.5 border border-[var(--border-subtle)] rounded text-xs space-y-1">
                    <div className="font-mono text-[11px] text-[var(--text-muted)]">
                      Chunk #{ch.chunk_index} {ch.heading ? `• ${ch.heading}` : ''} ({ch.char_count} chars)
                    </div>
                    <div className="text-[var(--text-secondary)] whitespace-pre-wrap">{ch.content}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>
      </div>

      {vaultAudit && (
        <div className="p-3 rounded border border-[var(--border-subtle)] bg-[var(--surface-base)] flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-[var(--text-secondary)]">
          <span>
            AEVRIT VAULT: DPAPI={String(vaultAudit.dpapi_available)} • Cloud Processing={String(vaultAudit.allow_cloud_processing)}
          </span>
          <span className="text-[var(--text-muted)]">
            Protected pipelines: {(vaultAudit.pipelines_enforced || []).length}
          </span>
        </div>
      )}
    </div>
  )
}
