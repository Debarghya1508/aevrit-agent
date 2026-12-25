import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { Button, PageHeader, Panel, StatusBadge, inputClass } from '../components/ui'

type Tool = { id: string; name: string; description: string; version: string; provider: string; sensitivity: string; side_effect: string; availability: string; enabled: boolean; approval_required: boolean; permissions: string[]; timeout_seconds: number; input_schema: Record<string, unknown> }
type Activity = { id: number; created_at: string; detail: { tool_id?: string; server_id?: string; status?: string; duration_ms?: number; enabled?: boolean } }

export default function Nexus() {
  const [tools, setTools] = useState<Tool[]>([])
  const [activity, setActivity] = useState<Activity[]>([])
  const [expression, setExpression] = useState('2 + 2')
  const [result, setResult] = useState('')
  const [busy, setBusy] = useState(false)
  const [command, setCommand] = useState('Calculate 125 multiplied by 24')
  const [echo, setEcho] = useState('')
  const [knowledgeQuery, setKnowledgeQuery] = useState('')

  const loadActivity = () => api.get<{ activity: Activity[] }>('/nexus/activity').then((r) => setActivity(r.activity))
  const loadTools = () => api.get<{ tools: Tool[] }>('/nexus/tools').then((r) => setTools(r.tools))
  useEffect(() => {
    void loadTools().catch(() => setResult('Tool catalog unavailable'))
    void loadActivity().catch(() => setResult('Activity history unavailable'))
  }, [])
  const run = async (id: string) => {
    setBusy(true)
    try {
      const args = id === 'builtin.calculator' ? { expression } : id === 'mcp.reference.echo' ? { text: echo } : id === 'knowledge.search' ? { query: knowledgeQuery, limit: 3 } : id === 'career.opportunities' ? { limit: 5 } : { zone: 'local' }
      const path = id === 'knowledge.search' ? '/nexus/knowledge/search' : `/nexus/tools/${id}/test`
      const response = await api.post<{ output?: Record<string, unknown>; results?: unknown[]; source_notice?: string }>(path, { arguments: args })
      setResult(JSON.stringify(id === 'knowledge.search' ? response : response.output, null, 2))
      await loadActivity()
    } catch (error) { setResult(error instanceof Error ? error.message : 'Tool test failed') }
    finally { setBusy(false) }
  }
  const registerReference = async () => {
    setBusy(true)
    try {
      const response = await api.post('/nexus/servers/bundled-reference/register')
      setResult(JSON.stringify(response, null, 2))
      await Promise.all([loadTools(), loadActivity()])
    } catch (error) { setResult(error instanceof Error ? error.message : 'MCP probe failed') }
    finally { setBusy(false) }
  }
  const toggle = async (tool: Tool) => {
    setBusy(true)
    try {
      await api.post(`/nexus/tools/${tool.id}/state`, { enabled: !tool.enabled })
      await Promise.all([loadTools(), loadActivity()])
    } catch (error) { setResult(error instanceof Error ? error.message : 'Unable to change tool state') }
    finally { setBusy(false) }
  }
  const runRoutine = async () => {
    setBusy(true)
    try {
      const response = await api.post('/nexus/prime/routine', { command })
      setResult(JSON.stringify(response, null, 2))
      await loadActivity()
    } catch (error) { setResult(error instanceof Error ? error.message : 'PRIME routine failed') }
    finally { setBusy(false) }
  }
  return <div className="space-y-5">
    <PageHeader title="Nexus Tools" subtitle="Review fixed tools, search local Knowledge, and test the bundled MCP reference server." />
    <Panel className="space-y-2 p-5"><h2 className="text-sm font-semibold text-slate-100">Bundled MCP reference</h2><p className="text-xs text-slate-400">One-shot local stdio connection; closes after each probe or test. Only the bundled reviewed server can be registered.</p><Button variant="secondary" size="sm" disabled={busy} onClick={() => void registerReference()}>Probe and register reference server</Button></Panel>
    <div className="grid gap-4 lg:grid-cols-2">{tools.map((tool) => <Panel key={tool.id} className="space-y-3 p-5 min-w-0 break-words">
      <div className="flex items-center justify-between gap-2"><h2 className="text-sm font-semibold text-slate-100">{tool.name}</h2><StatusBadge tone={tool.enabled ? 'ok' : 'neutral'}>{tool.enabled ? tool.availability : 'disabled'}</StatusBadge></div>
      <p className="text-xs text-slate-400">{tool.description}</p>
      <p className="text-xs text-slate-400">{tool.id} · {tool.provider} · v{tool.version} · {tool.side_effect} · {tool.sensitivity}</p>
      <p className="text-xs text-slate-400">Permissions: {tool.permissions.length ? tool.permissions.join(', ') : 'none'} · Approval: {tool.approval_required ? 'required' : 'not required'}</p>
      {tool.id === 'builtin.calculator' && <input aria-label="Arithmetic expression" className={inputClass} value={expression} onChange={(e) => setExpression(e.target.value)} />}
      {tool.id === 'mcp.reference.echo' && <input aria-label="Public echo text" className={inputClass} value={echo} onChange={(e) => setEcho(e.target.value)} maxLength={500} placeholder="Enter public text" />}
      {tool.id === 'knowledge.search' && <input aria-label="Knowledge search query" className={inputClass} value={knowledgeQuery} onChange={(e) => setKnowledgeQuery(e.target.value)} maxLength={200} placeholder="Search local Knowledge" />}
      <details className="text-xs text-slate-400"><summary className="cursor-pointer">Input schema</summary><pre className="overflow-auto whitespace-pre-wrap">{JSON.stringify(tool.input_schema, null, 2)}</pre></details>
      <div className="flex flex-wrap gap-2"><Button variant="secondary" size="sm" disabled={busy || !tool.enabled || (tool.id === 'mcp.reference.echo' && !echo.trim())} onClick={() => void run(tool.id)}>Test {tool.name}</Button>
      <Button variant="ghost" size="sm" disabled={busy} onClick={() => void toggle(tool)}>{tool.enabled ? 'Disable' : 'Enable'} {tool.name}</Button></div>
    </Panel>)}</div>
    <Panel className="space-y-3 p-5 min-w-0 break-words"><h2 className="text-sm font-semibold text-slate-100">PRIME deterministic routine</h2><p className="text-xs text-slate-400">Supports “search knowledge for …”, multiplication, current time, or “echo public …”.</p><input aria-label="PRIME tool request" className={inputClass} value={command} onChange={(e) => setCommand(e.target.value)} /><Button variant="secondary" size="sm" disabled={busy} onClick={() => void runRoutine()}>Run PRIME routine</Button></Panel>
    <Panel className="space-y-2 p-5"><h2 className="text-sm font-semibold text-slate-100">Result</h2><pre className="whitespace-pre-wrap text-xs text-slate-300" aria-live="polite">{result || 'No test run yet.'}</pre></Panel>
    <Panel className="space-y-2 p-5"><h2 className="text-sm font-semibold text-slate-100">Recent tool activity</h2>{activity.length === 0 ? <p className="text-xs text-slate-400">No recorded activity.</p> : activity.map((row) => <p key={row.id} className="text-xs text-slate-400">{row.detail.tool_id ?? row.detail.server_id} · {row.detail.status ?? (row.detail.enabled ? 'enabled' : 'disabled')}{row.detail.duration_ms != null ? ` · ${row.detail.duration_ms} ms` : ''}</p>)}</Panel>
  </div>
}
