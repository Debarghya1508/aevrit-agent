import { useEffect, useState, type ReactNode } from 'react'
import { api, type FlowJob, type GmailStatus } from '../lib/api'
import { useUI } from '../lib/uiStore'
import { AevritMark } from './ui'
import { IntelligenceCoreEmblem } from './IntelligenceCore'
import {
  Bell,
  BookOpen,
  Brain,
  Briefcase,
  Calendar as CalendarIcon,
  Check,
  Clock,
  Cpu,
  Database,
  Globe,
  Inbox,
  Kanban,
  LayoutDashboard,
  ListChecks,
  Mail,
  Maximize2,
  Menu,
  MessageSquare,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings as SettingsIcon,
  Shield,
  Sliders,
  Users,
  Workflow,
  X,
  Zap,
} from 'lucide-react'

export const NAV_GROUPS = [
  {
    label: 'Command',
    items: [
      { id: 'overview', label: 'Command Centre', icon: LayoutDashboard },
      { id: 'chat', label: 'Agent Workspace', icon: MessageSquare },
    ],
  },
  {
    label: 'Intelligence',
    items: [
      { id: 'agents', label: 'Agents', icon: Cpu },
      { id: 'nexus', label: 'Nexus Tools', icon: Workflow },
      { id: 'sentinel', label: 'Sentinel', icon: Shield },
      { id: 'memory', label: 'Memory', icon: Brain },
      { id: 'knowledge', label: 'Knowledge', icon: Database },
      { id: 'skills', label: 'Skills', icon: BookOpen },
    ],
  },
  {
    label: 'Communications',
    items: [
      { id: 'inbox', label: 'Smart Inbox', icon: Inbox },
      { id: 'connect', label: 'Social Connections', icon: Users },
      { id: 'mail', label: 'Aevrit Mail', icon: Mail },
    ],
  },
  {
    label: 'Productivity',
    items: [
      { id: 'career', label: 'Career Intelligence', icon: Briefcase },
      { id: 'kanban', label: 'Application Pipeline', icon: Kanban },
      { id: 'calendar', label: 'Calendar', icon: CalendarIcon },
    ],
  },
  {
    label: 'Operations',
    items: [
      { id: 'missions', label: 'Mission Board', icon: ListChecks },
      { id: 'browser', label: 'Browser Intel', icon: Globe },
      { id: 'flow', label: 'Automation', icon: Workflow },
      { id: 'approvals', label: 'Approvals', icon: Shield },
    ],
  },
  {
    label: 'System',
    items: [
      { id: 'models', label: 'Model Routing', icon: Sliders },
      { id: 'settings', label: 'Settings', icon: SettingsIcon },
    ],
  },
] as const

export type PageId = (typeof NAV_GROUPS)[number]['items'][number]['id']

interface HealthStatus {
  ok: boolean
  app: string
  version: string
}

export default function Layout({
  page,
  setPage,
  children,
}: {
  page: PageId
  setPage: (p: PageId) => void
  children: ReactNode
}) {
  const {
    sidebarCollapsed,
    toggleSidebar,
    density,
    setDensity,
    focusMode,
    setFocusMode,
    lowPowerCore,
    setLowPowerCore,
    coreState,
    setCoreStatus,
    setPaletteOpen,
  } = useUI()

  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [notifOpen, setNotifOpen] = useState(false)
  const [notifications, setNotifications] = useState<
    {
      id: number
      event_type: string
      priority: string
      title: string
      body: string
      deep_link: string | null
      recommended_action: string | null
      is_read: boolean
    }[]
  >([])
  const [unreadCount, setUnreadCount] = useState(0)

  const refreshNotifications = async () => {
    try {
      const res = await fetch('/api/notifications')
      if (!res.ok) return
      const data = await res.json()
      setNotifications(data.notifications || [])
      setUnreadCount(data.unread_count || 0)
    } catch {
      // ignore offline
    }
  }

  useEffect(() => {
    void refreshNotifications()
  }, [])
  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [jobsSummary, setJobsSummary] = useState<{ active: number; total: number } | null>(null)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [clock, setClock] = useState(() =>
    new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  )

  useEffect(() => {
    const id = setInterval(() => {
      setClock(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }))
    }, 30000)
    return () => clearInterval(id)
  }, [])

  useEffect(() => {
    let active = true
    Promise.allSettled([
      api.get<HealthStatus>('/health'),
      api.get<GmailStatus>('/gmail/auth/status'),
      api.get<{ jobs: FlowJob[] }>('/flow/jobs'),
    ]).then(([hRes, gRes, jRes]) => {
      if (!active) return
      if (hRes.status === 'fulfilled') {
        setHealth(hRes.value)
        if (!hRes.value.ok) setCoreStatus('offline', 'Backend offline')
      } else {
        setHealth({ ok: false, app: 'AEVRIT', version: '' })
        setCoreStatus('offline', 'Backend unreachable')
      }
      if (gRes.status === 'fulfilled') setGmail(gRes.value)
      else setGmail({ connected: false })
      if (jRes.status === 'fulfilled') {
        const list = jRes.value.jobs || []
        setJobsSummary({ active: list.filter((j) => j.enabled).length, total: list.length })
      }
    })
    return () => {
      active = false
    }
  }, [page, setCoreStatus])

  useEffect(() => {
    if (!mobileOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [mobileOpen])

  const selectPage = (id: PageId) => {
    setPage(id)
    setMobileOpen(false)
  }

  const currentItem = NAV_GROUPS.flatMap((g) =>
    g.items.map((item) => ({ id: item.id, label: item.label }))
  ).find((i) => i.id === page)

  const renderSidebar = (collapsed: boolean) => (
    <div className="flex h-full flex-col bg-[#090D13] px-2.5 py-3.5">
      {/* Brand + Collapse Toggle */}
      <div className={`mb-5 flex items-center ${collapsed ? 'justify-center' : 'justify-between px-1.5'}`}>
        <button
          type="button"
          onClick={() => selectPage('overview')}
          className="flex items-center gap-2.5 text-left cursor-pointer"
          title="AEVRIT Command Centre"
        >
          <AevritMark size={24} />
          {!collapsed && (
            <div>
              <div className="font-display text-xs font-semibold tracking-[0.2em] text-[#F0F4F8]">
                AEVRIT
              </div>
              <div className="text-[10px] tracking-[0.06em] text-[#647182]">OBSIDIAN OS</div>
            </div>
          )}
        </button>
        {!collapsed && (
          <button
            type="button"
            onClick={toggleSidebar}
            className="hidden rounded p-1 text-[#647182] hover:bg-[#151D27] hover:text-[#F0F4F8] lg:inline-flex cursor-pointer"
            aria-label="Collapse sidebar"
            title="Collapse sidebar"
          >
            <PanelLeftClose size={14} />
          </button>
        )}
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded p-1 text-[#A0AAB8] hover:bg-[#151D27] hover:text-[#F0F4F8] lg:hidden"
          aria-label="Close navigation"
        >
          <X size={16} />
        </button>
      </div>

      {collapsed && (
        <button
          type="button"
          onClick={toggleSidebar}
          className="mb-3 hidden self-center rounded p-1.5 text-[#647182] hover:bg-[#151D27] hover:text-[#F0F4F8] lg:inline-flex cursor-pointer"
          aria-label="Expand sidebar"
          title="Expand sidebar"
        >
          <PanelLeftOpen size={14} />
        </button>
      )}

      {/* Workspace Navigation */}
      <nav aria-label="Primary navigation" className="flex-1 space-y-4 overflow-y-auto">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            {!collapsed && (
              <div className="mb-1 px-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-[#647182]">
                {group.label}
              </div>
            )}
            <div className="space-y-0.5">
              {group.items.map(({ id, label, icon: Icon }) => {
                const active = page === id
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => selectPage(id)}
                    aria-current={active ? 'page' : undefined}
                    title={collapsed ? label : undefined}
                    className={`relative flex w-full items-center ${
                      collapsed ? 'justify-center px-0 py-2' : 'gap-2.5 px-2.5 py-1.5'
                    } rounded text-xs transition-colors duration-150 cursor-pointer ${
                      active
                        ? 'bg-[#10151D] text-[#F0F4F8] font-medium'
                        : 'text-[#A0AAB8] hover:bg-[#10151D]/60 hover:text-[#F0F4F8]'
                    }`}
                  >
                    {active && (
                      <span
                        className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-r bg-[#00BFFF]"
                        aria-hidden="true"
                      />
                    )}
                    <Icon
                      size={15}
                      className={active ? 'text-[#71DFFF] shrink-0' : 'text-[#647182] shrink-0'}
                    />
                    {!collapsed && <span className="truncate">{label}</span>}
                  </button>
                )
              })}
            </div>
          </div>
        ))}
      </nav>
    </div>
  )

  return (
    <div
      className={`flex h-full w-full overflow-hidden bg-[#050609] text-[#F0F4F8] ${
        density === 'compact' ? 'density-compact' : ''
      }`}
    >
      {/* Desktop collapsible rail */}
      {!focusMode && (
        <aside
          className={`hidden shrink-0 border-r border-slate-200/8 transition-[width] duration-200 lg:block ${
            sidebarCollapsed ? 'w-14' : 'w-54'
          }`}
        >
          {renderSidebar(sidebarCollapsed)}
        </aside>
      )}

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-60 border-r border-slate-200/12 shadow-2xl">
            {renderSidebar(false)}
          </aside>
        </div>
      )}

      {/* Main Operating Environment */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Utility Bar */}
        <header className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-slate-200/8 bg-[#080B10]/90 px-4 sm:px-6">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="inline-flex items-center gap-1.5 rounded border border-slate-200/12 bg-[#10151D] px-2 py-1 text-xs text-[#F0F4F8] hover:bg-[#151D27] lg:hidden cursor-pointer"
              aria-label="Open navigation"
            >
              <Menu size={14} />
              <span>Menu</span>
            </button>
            <div className="flex items-center gap-2 text-xs min-w-0">
              <IntelligenceCoreEmblem size={16} state={coreState} />
              <span className="font-mono-tech uppercase tracking-[0.12em] text-[#647182] hidden sm:inline">
                AEVRIT
              </span>
              <span className="text-[#647182] hidden sm:inline">/</span>
              <span className="truncate font-medium text-[#F0F4F8]">
                {currentItem?.label || 'Studio'}
              </span>
            </div>
          </div>

          {/* Center Global Command Search */}
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="hidden sm:flex w-full max-w-xs items-center justify-between gap-2 rounded border border-slate-200/12 bg-[#050609] px-3 py-1 text-xs text-[#647182] hover:border-[#71DFFF]/40 hover:text-[#A0AAB8] transition-colors cursor-pointer"
            aria-label="Open command palette (Ctrl+K)"
          >
            <span className="flex items-center gap-2 truncate">
              <Search size={12} />
              <span>Search or invoke command…</span>
            </span>
            <kbd className="rounded border border-slate-200/12 bg-[#090D13] px-1.5 py-0.5 font-mono-tech text-[10px] text-[#A0AAB8]">
              Ctrl+K
            </kbd>
          </button>

          {/* Right Utility Controls */}
          <div className="relative flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => {
                const next = !notifOpen
                setNotifOpen(next)
                if (next) void refreshNotifications()
              }}
              title="Proactive Notifications"
              aria-label="Open notifications"
              className={`relative rounded border px-2 py-1 text-[11px] transition-colors cursor-pointer ${
                notifOpen
                  ? 'border-[#71DFFF]/40 bg-[#10151D] text-[#71DFFF]'
                  : 'border-slate-200/10 bg-transparent text-[#A0AAB8] hover:text-[#F0F4F8]'
              }`}
            >
              <Bell size={12} />
              {unreadCount > 0 && (
                <span className="ml-1 font-mono-tech text-[10px] text-[#71DFFF]">{unreadCount}</span>
              )}
            </button>

            {notifOpen && (
              <div className="absolute right-0 top-9 z-50 w-80 sm:w-96 rounded border border-slate-200/15 bg-[#090D13] shadow-2xl">
                <div className="flex items-center justify-between border-b border-slate-200/10 px-3 py-2">
                  <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[#F0F4F8]">
                    Notifications ({unreadCount} unread)
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        await fetch('/api/notifications/scan', { method: 'POST' })
                        await refreshNotifications()
                      }}
                      className="font-mono-tech text-[10px] text-[#71DFFF] hover:underline cursor-pointer"
                    >
                      Scan
                    </button>
                    <button
                      type="button"
                      onClick={() => setNotifOpen(false)}
                      className="text-[#647182] hover:text-[#F0F4F8] cursor-pointer"
                      aria-label="Close notifications"
                    >
                      <X size={13} />
                    </button>
                  </div>
                </div>
                <div className="max-h-80 overflow-y-auto divide-y divide-slate-200/8">
                  {notifications.length === 0 ? (
                    <div className="p-4 text-xs text-[#647182]">No active notifications.</div>
                  ) : (
                    notifications.map((n) => (
                      <div key={n.id} className={`p-3 space-y-1 ${n.is_read ? 'opacity-65' : ''}`}>
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-[#F0F4F8] truncate">{n.title}</span>
                          <span className="font-mono-tech text-[10px] uppercase text-[#71DFFF] shrink-0">
                            {n.priority}
                          </span>
                        </div>
                        <p className="text-[11px] text-[#A0AAB8] leading-snug">{n.body}</p>
                        <div className="flex items-center justify-between pt-1">
                          {n.deep_link ? (
                            <button
                              type="button"
                              onClick={() => {
                                setPage(n.deep_link as PageId)
                                setNotifOpen(false)
                              }}
                              className="font-mono-tech text-[10px] text-[#71DFFF] hover:underline cursor-pointer"
                            >
                              Open {n.deep_link}
                            </button>
                          ) : (
                            <span />
                          )}
                          <div className="flex items-center gap-2 text-[#647182]">
                            {!n.is_read && (
                              <button
                                type="button"
                                title="Mark read"
                                onClick={async () => {
                                  await fetch(`/api/notifications/${n.id}/read`, { method: 'POST' })
                                  await refreshNotifications()
                                }}
                                className="hover:text-[#71DFFF] cursor-pointer"
                              >
                                <Check size={12} />
                              </button>
                            )}
                            <button
                              type="button"
                              title="Snooze 1h"
                              onClick={async () => {
                                await fetch(`/api/notifications/${n.id}/snooze`, {
                                  method: 'POST',
                                  headers: { 'Content-Type': 'application/json' },
                                  body: JSON.stringify({ minutes: 60 }),
                                })
                                await refreshNotifications()
                              }}
                              className="hover:text-[#F2BC68] cursor-pointer"
                            >
                              <Clock size={12} />
                            </button>
                            <button
                              type="button"
                              title="Dismiss"
                              onClick={async () => {
                                await fetch(`/api/notifications/${n.id}/dismiss`, { method: 'POST' })
                                await refreshNotifications()
                              }}
                              className="hover:text-[#FF646E] cursor-pointer"
                            >
                              <X size={12} />
                            </button>
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="rounded border border-slate-200/12 bg-[#10151D] p-1.5 text-[#A0AAB8] hover:text-[#F0F4F8] sm:hidden cursor-pointer"
              aria-label="Open command palette"
            >
              <Search size={13} />
            </button>
            <button
              type="button"
              onClick={() => setLowPowerCore(!lowPowerCore)}
              title={lowPowerCore ? 'Low-power core: ON (static)' : 'Low-power core: OFF'}
              aria-label="Toggle low-power core mode"
              className={`rounded border px-2 py-1 text-[11px] transition-colors cursor-pointer ${
                lowPowerCore
                  ? 'border-[#71DFFF]/40 bg-[#10151D] text-[#71DFFF]'
                  : 'border-slate-200/10 bg-transparent text-[#647182] hover:text-[#A0AAB8]'
              }`}
            >
              <Zap size={12} />
            </button>
            <button
              type="button"
              onClick={() => setDensity(density === 'comfortable' ? 'compact' : 'comfortable')}
              title={`Density: ${density}`}
              aria-label="Toggle UI density"
              className="hidden sm:inline-flex rounded border border-slate-200/10 px-2 py-1 font-mono-tech text-[10px] uppercase text-[#A0AAB8] hover:border-slate-200/20 hover:text-[#F0F4F8] cursor-pointer"
            >
              {density === 'compact' ? 'CMP' : 'STD'}
            </button>
            <button
              type="button"
              onClick={() => setFocusMode(!focusMode)}
              title={focusMode ? 'Exit Focus Mode' : 'Focus Mode'}
              aria-label="Toggle focus mode"
              className={`hidden lg:inline-flex rounded border p-1.5 transition-colors cursor-pointer ${
                focusMode
                  ? 'border-[#71DFFF]/40 bg-[#10151D] text-[#71DFFF]'
                  : 'border-slate-200/10 text-[#647182] hover:text-[#A0AAB8]'
              }`}
            >
              {focusMode ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
            </button>
          </div>
        </header>

        {/* Scrollable Workspace Content */}
        <main data-page={page} className="obs-main flex-1 overflow-y-auto px-4 py-6 sm:px-7 lg:px-9 lg:py-7">
          <div className="mx-auto max-w-6xl">{children}</div>
        </main>

        {/* Bottom System Strip */}
        <footer className="flex h-7 shrink-0 items-center justify-between gap-4 border-t border-slate-200/8 bg-[#050609] px-4 text-[11px] text-[#647182] sm:px-6">
          <div className="flex items-center gap-4 min-w-0">
            <span className="flex items-center gap-1.5 shrink-0">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health?.ok ? 'bg-[#54D6A0]' : health ? 'bg-[#FF646E]' : 'bg-[#647182]'
                }`}
                aria-hidden="true"
              />
              <span className="font-mono-tech">
                {health?.ok ? `AEVRIT v${health.version}` : health ? 'OFFLINE' : 'CONNECTING'}
              </span>
            </span>
            <span className="hidden truncate sm:inline">
              Gmail: {gmail?.connected ? gmail.email || 'connected' : 'disconnected'}
            </span>
            {jobsSummary && (
              <span className="hidden font-mono-tech md:inline tabular-nums">
                Flow: {jobsSummary.active}/{jobsSummary.total}
              </span>
            )}
          </div>
          <div className="flex items-center gap-4 shrink-0 font-mono-tech">
            <span className="hidden sm:inline text-[#54D6A0]/80">PRIVACY: LOCAL · SENDS GATED</span>
            <span className="tabular-nums text-[#A0AAB8]">{clock}</span>
          </div>
        </footer>
      </div>
    </div>
  )
}
