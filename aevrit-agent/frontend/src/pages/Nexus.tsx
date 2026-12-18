import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { Button, PageHeader, Panel, StatusBadge, inputClass } from '../components/ui'

type Tool = { id: string; name: string; description: string; version: string; provider: string; sensitivity: string; side_effect: string; availability: string; approval_required: boolean; permissions: string[]; timeout_seconds: number }
type Activity = { id: number; created_at: string; detail: { tool_id: string; status: string; duration_ms: number } }

export default function Nexus() {
  const [tools, setTools] = useState<Tool[]>([])
  const [activity, setActivity] = useState<Activity[]>([])
  const [expression, setExpression] = useState('2 + 2')
  const [result, setResult] = useState('')
  const [busy, setBusy] = useState(false)

  const loadActivity = () => api.get<{ activity: Activity[] }>('/nexus/activity').then((r) => setActivity(r.activity))
  useEffect(() => {
    void api.get<{ tools: Tool[] }>('/nexus/tools').then((r) => setTools(r.tools)).catch(() => setResult('Tool catalog unavailable'))
    void loadActivity().catch(() => setResult('Activity history unavailable'))
  }, [])
  const run = async (id: string) => {
    setBusy(true)
    try {
      const response = await api.post<{ output: Record<string, unknown> }>(`/nexus/tools/${id}/test`, { arguments: id === 'builtin.calculator' ? { expression } : { zone: 'local' } })
      setResult(JSON.stringify(response.output, null, 2))
      await loadActivity()
    } catch (error) { setResult(error instanceof Error ? error.message : 'Tool test failed') }
    finally { setBusy(false) }
  }
  return <div className="space-y-5">
    <PageHeader title="Nexus Tools" subtitle="Review and test available read-only built-ins. MCP and plugin management are not yet available here." />
    <div className="grid gap-4 lg:grid-cols-2">{tools.map((tool) => <Panel key={tool.id} className="space-y-3 p-5">
      <div className="flex items-center justify-between gap-2"><h2 className="text-sm font-semibold text-slate-100">{tool.name}</h2><StatusBadge tone="ok">{tool.availability}</StatusBadge></div>
      <p className="text-xs text-slate-400">{tool.description}</p>
      <p className="text-xs text-slate-400">{tool.id} · {tool.provider} · v{tool.version} · {tool.side_effect} · {tool.sensitivity}</p>
      <p className="text-xs text-slate-400">Permissions: {tool.permissions.length ? tool.permissions.join(', ') : 'none'} · Approval: {tool.approval_required ? 'required' : 'not required'}</p>
      {tool.id === 'builtin.calculator' && <input aria-label="Arithmetic expression" className={inputClass} value={expression} onChange={(e) => setExpression(e.target.value)} />}
      <Button variant="secondary" size="sm" disabled={busy} onClick={() => void run(tool.id)}>Test {tool.name}</Button>
    </Panel>)}</div>
    <Panel className="space-y-2 p-5"><h2 className="text-sm font-semibold text-slate-100">Result</h2><pre className="whitespace-pre-wrap text-xs text-slate-300" aria-live="polite">{result || 'No test run yet.'}</pre></Panel>
    <Panel className="space-y-2 p-5"><h2 className="text-sm font-semibold text-slate-100">Recent tool tests</h2>{activity.length === 0 ? <p className="text-xs text-slate-400">No recorded tests.</p> : activity.map((row) => <p key={row.id} className="text-xs text-slate-400">{row.detail.tool_id} · {row.detail.status} · {row.detail.duration_ms} ms</p>)}</Panel>
  </div>
}
