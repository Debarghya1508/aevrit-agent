import { useEffect, useState } from 'react'
import { api, type GmailStatus } from '../lib/api'
import { Mail, Shield, Brain, Briefcase, Users, Workflow, RefreshCw, MessageSquare, Inbox, Kanban, BookOpen, Calendar as CalendarIcon, Settings as SettingsIcon } from 'lucide-react'

const NAV = [
  { id: 'overview', label: 'Overview', icon: Brain },
  { id: 'chat', label: 'Agent Chat', icon: MessageSquare },
  { id: 'inbox', label: 'Smart Inbox', icon: Inbox },
  { id: 'mail', label: 'Aevrit Mail', icon: Mail },
  { id: 'career', label: 'Career', icon: Briefcase },
  { id: 'kanban', label: 'Pipeline', icon: Kanban },
  { id: 'calendar', label: 'Calendar', icon: CalendarIcon },
  { id: 'skills', label: 'Skills', icon: BookOpen },
  { id: 'settings', label: 'Settings', icon: SettingsIcon },
  { id: 'approvals', label: 'Approvals', icon: Shield },
  { id: 'memory', label: 'Memory', icon: Brain },
  { id: 'flow', label: 'Flow', icon: Workflow },
  { id: 'connect', label: 'Connect', icon: Users },
] as const

export type PageId = (typeof NAV)[number]['id']

export default function Layout({ page, setPage, children }: {
  page: PageId
  setPage: (p: PageId) => void
  children: React.ReactNode
}) {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)

  useEffect(() => {
    api.get<GmailStatus>('/gmail/auth/status').then(setGmail).catch(() => setGmail({ connected: false }))
  }, [])

  return (
    <div className="flex h-full">
      <aside className="w-60 shrink-0 border-r border-white/10 bg-[#0d1220] p-4 flex flex-col">
        <div className="mb-8">
          <h1 className="text-xl font-bold tracking-tight text-indigo-400">AEVRIT</h1>
          <p className="text-[11px] text-slate-500 mt-0.5">Intelligence That Evolves.</p>
        </div>
        <nav className="flex flex-col gap-1">
          {NAV.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setPage(id)}
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors ${
                page === id
                  ? 'bg-indigo-500/15 text-indigo-300 font-medium'
                  : 'text-slate-400 hover:bg-white/5 hover:text-slate-200'
              }`}
            >
              <Icon size={16} />
              {label}
            </button>
          ))}
        </nav>
        <div className="mt-auto pt-4 border-t border-white/10 text-xs">
          <div className="flex items-center gap-2 text-slate-400">
            <span className={`h-2 w-2 rounded-full ${gmail?.connected ? 'bg-emerald-400' : 'bg-red-400'}`} />
            Gmail: {gmail?.connected ? gmail.email : 'not connected'}
          </div>
        </div>
      </aside>
      <main className="flex-1 overflow-y-auto p-8">
        <button
          onClick={() => window.location.reload()}
          className="absolute top-4 right-6 text-slate-500 hover:text-slate-300"
          title="Refresh"
        >
          <RefreshCw size={16} />
        </button>
        {children}
      </main>
    </div>
  )
}
