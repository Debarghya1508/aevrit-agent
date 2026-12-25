import { useEffect, useState, type ReactNode } from 'react'
import { motion } from 'framer-motion'
import { api, type FlowJob, type GmailStatus } from '../lib/api'
import { useUI } from '../lib/uiStore'
import { AevritMark, Kbd, Tooltip } from './ui'
import { IntelligenceCoreEmblem } from './IntelligenceCore'
import { AmbientField } from './motion'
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
  FileText,
  Globe,
  GraduationCap,
  Inbox,
  Kanban,
  LayoutDashboard,
  ListChecks,
  Lock,
  Mail,
  Maximize2,
  Menu,
  MessageSquare,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Radar,
  Search,
  Settings as SettingsIcon,
  Shield,
  ShieldCheck,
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
      { id: 'professors', label: 'Professor CRM', icon: GraduationCap },
      { id: 'radar', label: 'Research Radar', icon: Radar },
      { id: 'dossiers', label: 'Prep Dossiers', icon: FileText },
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

export type PageId = (typeof NAV_GROUPS)[number]['items'][number]['id'] | 'nexus'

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
  const [dryRunMode, setDryRunMode] = useState<boolean | null>(null)
  const [approvalStatus, setApprovalStatus] = useState<
    { state: 'locked' } | { state: 'ok'; count: number } | { state: 'unknown' }
  >({ state: 'unknown' })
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

  // Lightweight Heartbeat Dock poll (25s) with graceful 401 handling
  useEffect(() => {
    let active = true
    const pollHeartbeat = async () => {
      try {
        const cfgRes = await fetch('/api/config/runtime')
        if (active && cfgRes.ok) {
          const cfg = await cfgRes.json()
          setDryRunMode(Boolean(cfg.dry_run))
        }
      } catch {
        // ignore offline
      }
      try {
        const appRes = await fetch('/api/approvals?status=pending')
        if (!active) return
        if (appRes.status === 401) {
          setApprovalStatus({ state: 'locked' })
        } else if (appRes.ok) {
          const data = await appRes.json()
          const list = Array.isArray(data?.approvals) ? data.approvals : []
          setApprovalStatus({ state: 'ok', count: list.length })
        }
      } catch {
        // ignore offline
      }
    }
    void pollHeartbeat()
    const id = window.setInterval(() => {
      if (!document.hidden) void pollHeartbeat()
    }, 25000)
    return () => {
      active = false
      window.clearInterval(id)
    }
  }, [page])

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
    <div className="flex h-full flex-col bg-[var(--obs-nav)] px-2.5 py-3.5">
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
              <div className="font-display text-xs font-semibold tracking-[0.2em] text-[var(--obs-text)]">
                AEVRIT
              </div>
              <div className="text-[10px] tracking-[0.06em] text-[var(--obs-text-muted)]">OBSIDIAN OS</div>
            </div>
          )}
        </button>
        {!collapsed && (
          <button
            type="button"
            onClick={toggleSidebar}
            className="hidden rounded p-1 text-[var(--obs-text-muted)] hover:bg-[var(--obs-interactive)] hover:text-[var(--obs-text)] lg:inline-flex cursor-pointer"
            aria-label="Collapse sidebar"
            title="Collapse sidebar"
          >
            <PanelLeftClose size={14} />
          </button>
        )}
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className={`rounded p-1 text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)] hover:text-[var(--obs-text)] ${focusMode ? '' : 'lg:hidden'}`}
          aria-label="Close navigation"
        >
          <X size={16} />
        </button>
      </div>

      {collapsed && (
        <button
          type="button"
          onClick={toggleSidebar}
          className="mb-3 hidden self-center rounded p-1.5 text-[var(--obs-text-muted)] hover:bg-[var(--obs-interactive)] hover:text-[var(--obs-text)] lg:inline-flex cursor-pointer"
          aria-label="Expand sidebar"
          title="Expand sidebar"
        >
          <PanelLeftOpen size={14} />
        </button>
      )}

      {/* Workspace Navigation */}
      <nav aria-label="Primary navigation" className="obs-primary-nav flex-1 space-y-3 overflow-y-auto">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            {!collapsed && (
              <div className="mb-1 px-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--obs-text-muted)]">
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
                    aria-label={label}
                    title={collapsed ? label : undefined}
                    className={`relative flex w-full items-center ${
                      collapsed ? 'justify-center px-0 py-2' : 'gap-2.5 px-2.5 py-1.5'
                    } rounded-lg text-xs transition-colors duration-150 cursor-pointer ${
                      active
                        ? 'text-[var(--obs-text)] font-medium'
                        : 'text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)]/50 hover:text-[var(--obs-text)]'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="sidebar-nav-pill"
                        transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                        className="absolute inset-0 rounded-lg border border-[var(--obs-cyan)]/22 bg-gradient-to-r from-[var(--obs-cyan-soft)] to-[var(--obs-cool-soft)] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                        aria-hidden="true"
                      />
                    )}
                    {active && (
                      <span
                        className="absolute left-0 top-1.5 bottom-1.5 z-10 w-[2px] rounded-r bg-[var(--obs-cyan)] shadow-[0_0_8px_var(--obs-cyan)]"
                        aria-hidden="true"
                      />
                    )}
                    <Icon
                      size={15}
                      className={`relative z-10 ${active ? 'text-[var(--obs-cyan)] shrink-0' : 'text-[var(--obs-text-muted)] shrink-0'}`}
                    />
                    {!collapsed && <span className="relative z-10 truncate">{label}</span>}
                  </button>
                )
              })}
            </div>
          </div>
        ))}
      </nav>

      {!collapsed && (
        <div className="mt-auto pt-4 border-t border-[var(--obs-line-subtle)]">
          <div className="flex items-center gap-2 text-[11px] text-[var(--obs-text-muted)]">
            <Kbd>Ctrl+K</Kbd>
            <span>Command Palette</span>
          </div>
          <div className="mt-2 flex items-center gap-2 text-[11px] text-[var(--obs-text-muted)]">
            <Kbd>Ctrl+/</Kbd>
            <span>Shortcuts</span>
          </div>
        </div>
      )}
    </div>
  )

  return (
    <div
      className={`flex h-full w-full overflow-hidden bg-transparent text-[var(--obs-text)] ${density === 'compact' ? 'density-compact' : ''}`}
    >
      {/* Animated Background Canvas */}
      <div className="bg-canvas fixed inset-0 -z-10" aria-hidden="true" />
      <AmbientField disabled={lowPowerCore} />
      {/* Desktop collapsible rail */}
      {!focusMode && (
        <aside
          className={`hidden shrink-0 border-r border-[var(--obs-line-subtle)] transition-[width] duration-200 lg:block ${sidebarCollapsed ? 'w-16' : 'w-60'}`}
        >
          {renderSidebar(sidebarCollapsed)}
        </aside>
      )}

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className={`fixed inset-0 z-50 flex ${focusMode ? '' : 'lg:hidden'}`}>
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-60 border-r border-[var(--obs-line)] shadow-[var(--obs-shadow-xl)]">
            {renderSidebar(false)}
          </aside>
        </div>
      )}

      {/* Main Operating Environment */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Utility Bar */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-[var(--obs-line-subtle)] bg-[var(--obs-canvas-2)]/90 px-4 sm:px-6 backdrop-blur-sm glass">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className={`inline-flex items-center gap-1.5 rounded border border-[var(--obs-line)] bg-[var(--obs-interactive)] px-2 py-1 text-xs text-[var(--obs-text)] hover:bg-[var(--obs-hover)] cursor-pointer ${focusMode ? '' : 'lg:hidden'}`}
              aria-label="Open navigation"
              aria-expanded={mobileOpen}
            >
              <Menu size={14} />
              <span>Menu</span>
            </button>
            <div className="flex items-center gap-2 text-xs min-w-0">
              <IntelligenceCoreEmblem size={16} state={coreState} />
              <span className="font-mono-tech uppercase tracking-[0.12em] text-[var(--obs-text-muted)] hidden sm:inline">
                AEVRIT
              </span>
              <span className="text-[var(--obs-text-muted)] hidden sm:inline">/</span>
              <span className="truncate font-medium text-[var(--obs-text)]">
                {currentItem?.label || 'Studio'}
              </span>
            </div>
          </div>

          {/* Center Global Command Search */}
          <Tooltip content="Open Command Palette" position="bottom">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="hidden sm:flex w-full max-w-xs items-center justify-between gap-2 rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-3 py-1 text-xs text-[var(--obs-text-muted)] hover:border-[var(--obs-cyan)]/40 hover:text-[var(--obs-text-secondary)] transition-colors cursor-pointer glow-border"
              aria-label="Open command palette (Ctrl+K)"
            >
              <span className="flex items-center gap-2 truncate">
                <Search size={12} />
                <span>Search or invoke command…</span>
              </span>
              <Kbd>Ctrl+K</Kbd>
            </button>
          </Tooltip>

          {/* Right Utility Controls */}
          <div className="relative flex items-center gap-1.5 shrink-0">
            <Tooltip content={notifOpen ? 'Close notifications' : 'Open notifications'} position="bottom">
              <button
                type="button"
                onClick={() => {
                  const next = !notifOpen
                  setNotifOpen(next)
                  if (next) void refreshNotifications()
                }}
                title="Proactive Notifications"
                aria-label="Open notifications"
                className={`relative rounded border px-2 py-1 text-[11px] transition-colors cursor-pointer glow-border ${
                  notifOpen
                    ? 'border-[var(--obs-cyan)]/40 bg-[var(--obs-interactive)] text-[var(--obs-cyan)]'
                    : 'border-[var(--obs-line)] bg-transparent text-[var(--obs-text-secondary)] hover:text-[var(--obs-text)]'
                }`}
              >
                <Bell size={12} />
                {unreadCount > 0 && (
                  <span className="ml-1 font-mono-tech text-[10px] text-[var(--obs-cyan)]">{unreadCount}</span>
                )}
              </button>
            </Tooltip>

            {notifOpen && (
              <div className="absolute right-0 top-9 z-50 w-80 sm:w-96 rounded-lg border border-[var(--obs-line)] bg-[var(--obs-nav)] shadow-[var(--obs-shadow-xl)] animate-fade-in glass">
                <div className="flex items-center justify-between border-b border-[var(--obs-line-subtle)] px-3 py-2">
                  <span className="font-mono-tech text-[11px] uppercase tracking-wider text-[var(--obs-text)]">
                    Notifications ({unreadCount} unread)
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        await fetch('/api/notifications/scan', { method: 'POST' })
                        await refreshNotifications()
                      }}
                      className="font-mono-tech text-[10px] text-[var(--obs-cyan)] hover:underline cursor-pointer"
                    >
                      Scan
                    </button>
                    <button
                      type="button"
                      onClick={() => setNotifOpen(false)}
                      className="text-[var(--obs-text-muted)] hover:text-[var(--obs-text)] cursor-pointer"
                      aria-label="Close notifications"
                    >
                      <X size={13} />
                    </button>
                  </div>
                </div>
                <div className="max-h-80 overflow-y-auto divide-y divide-[var(--obs-line-subtle)]">
                  {notifications.length === 0 ? (
                    <div className="p-4 text-xs text-[var(--obs-text-muted)]">No active notifications.</div>
                  ) : (
                    notifications.map((n) => (
                      <div key={n.id} className={`p-3 space-y-1 ${n.is_read ? 'opacity-65' : ''}`}>
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-[var(--obs-text)] truncate">{n.title}</span>
                          <span className="font-mono-tech text-[10px] uppercase text-[var(--obs-cyan)] shrink-0">
                            {n.priority}
                          </span>
                        </div>
                        <p className="text-[11px] text-[var(--obs-text-secondary)] leading-snug">{n.body}</p>
                        <div className="flex items-center justify-between pt-1">
                          {n.deep_link ? (
                            <button
                              type="button"
                              onClick={() => {
                                setPage(n.deep_link as PageId)
                                setNotifOpen(false)
                              }}
                              className="font-mono-tech text-[10px] text-[var(--obs-cyan)] hover:underline cursor-pointer"
                            >
                              Open {n.deep_link}
                            </button>
                          ) : (
                            <span />
                          )}
                          <div className="flex items-center gap-2 text-[var(--obs-text-muted)]">
                            {!n.is_read && (
                              <button
                                type="button"
                                title="Mark read"
                                onClick={async () => {
                                  await fetch(`/api/notifications/${n.id}/read`, { method: 'POST' })
                                  await refreshNotifications()
                                }}
                                className="hover:text-[var(--obs-cyan)] cursor-pointer"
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
                              className="hover:text-[var(--obs-warn)] cursor-pointer"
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
                              className="hover:text-[var(--obs-critical)] cursor-pointer"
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

            <Tooltip content="Open Command Palette" position="bottom">
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                className="rounded border border-[var(--obs-line)] bg-[var(--obs-interactive)] p-1.5 text-[var(--obs-text-secondary)] hover:text-[var(--obs-text)] sm:hidden cursor-pointer"
                aria-label="Open command palette"
              >
                <Search size={13} />
              </button>
            </Tooltip>

            <Tooltip content={lowPowerCore ? 'Low-power core: ON (static)' : 'Low-power core: OFF'} position="bottom">
              <button
                type="button"
                onClick={() => setLowPowerCore(!lowPowerCore)}
                title={lowPowerCore ? 'Low-power core: ON (static)' : 'Low-power core: OFF'}
                aria-label="Toggle low-power core mode"
                className={`rounded border px-2 py-1 text-[11px] transition-colors cursor-pointer glow-border ${
                  lowPowerCore
                    ? 'border-[var(--obs-cyan)]/40 bg-[var(--obs-interactive)] text-[var(--obs-cyan)]'
                    : 'border-[var(--obs-line)] bg-transparent text-[var(--obs-text-muted)] hover:text-[var(--obs-text-secondary)]'
                }`}
              >
                <Zap size={12} />
              </button>
            </Tooltip>

            <Tooltip content={`Density: ${density}`} position="bottom">
              <button
                type="button"
                onClick={() => setDensity(density === 'comfortable' ? 'compact' : 'comfortable')}
                title={`Density: ${density}`}
                aria-label="Toggle UI density"
                className="hidden sm:inline-flex rounded border border-[var(--obs-line)] px-2 py-1 font-mono-tech text-[10px] uppercase text-[var(--obs-text-secondary)] hover:border-[var(--obs-line-strong)] hover:text-[var(--obs-text)] cursor-pointer"
              >
                {density === 'compact' ? 'CMP' : 'STD'}
              </button>
            </Tooltip>

            <Tooltip content={focusMode ? 'Exit Focus Mode' : 'Focus Mode'} position="bottom">
              <button
                type="button"
                onClick={() => setFocusMode(!focusMode)}
                title={focusMode ? 'Exit Focus Mode' : 'Focus Mode'}
                aria-label="Toggle focus mode"
                className={`hidden lg:inline-flex rounded border p-1.5 transition-colors cursor-pointer glow-border ${
                  focusMode
                    ? 'border-[var(--obs-cyan)]/40 bg-[var(--obs-interactive)] text-[var(--obs-cyan)]'
                    : 'border-[var(--obs-line)] text-[var(--obs-text-muted)] hover:text-[var(--obs-text-secondary)]'
                }`}
              >
                {focusMode ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
              </button>
            </Tooltip>
          </div>
        </header>

        {/* Scrollable Workspace Content */}
        <main data-page={page} className="obs-main flex-1 overflow-y-auto px-4 py-6 sm:px-7 lg:px-9 lg:py-7">
          <div className="obs-workspace">{children}</div>
        </main>

        {/* Bottom System Heartbeat Dock */}
        <footer className="flex h-8 shrink-0 items-center justify-between gap-3 border-t border-[var(--obs-line)] glass px-4 text-[11px] text-[var(--obs-text-muted)] sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <span className="flex items-center gap-1.5 shrink-0">
              <span
                className={`h-1.5 w-1.5 rounded-full animate-pulse-soft ${
                  health?.ok ? 'bg-[var(--obs-ok)] shadow-[0_0_8px_var(--obs-ok)]' : health ? 'bg-[var(--obs-critical)]' : 'bg-[var(--obs-text-muted)]'
                }`}
                aria-hidden="true"
              />
              <span className="font-mono-tech text-[var(--obs-text-secondary)]">
                {health?.ok ? `AEVRIT v${health.version}` : health ? 'OFFLINE' : 'CONNECTING'}
              </span>
            </span>

            {dryRunMode !== null && (
              <button
                type="button"
                onClick={() => selectPage('settings')}
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono-tech text-[10px] font-semibold tracking-wider cursor-pointer transition-opacity hover:opacity-90 ${
                  dryRunMode
                    ? 'border-[var(--obs-warn)]/40 bg-[var(--obs-warn-soft)] text-[var(--obs-warn)]'
                    : 'border-[var(--obs-critical)]/45 bg-[var(--obs-critical-soft)] text-[var(--obs-critical)]'
                }`}
                title="Click to inspect safety settings"
              >
                <ShieldCheck size={10} />
                {dryRunMode ? 'DRY_RUN' : 'LIVE'}
              </button>
            )}

            {approvalStatus.state === 'locked' && (
              <button
                type="button"
                onClick={() => selectPage('approvals')}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--obs-warn)]/40 bg-[var(--obs-warn-soft)] px-2 py-0.5 font-mono-tech text-[10px] font-medium text-[var(--obs-warn)] hover:bg-[var(--obs-warn)]/20 cursor-pointer"
                title="Human review session is locked — click to unlock in Approval Centre"
              >
                <Lock size={10} />
                Session Locked
              </button>
            )}

            {approvalStatus.state === 'ok' && (
              <button
                type="button"
                onClick={() => selectPage('approvals')}
                className={`hidden sm:inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono-tech text-[10px] tabular-nums cursor-pointer ${
                  approvalStatus.count > 0
                    ? 'border-[var(--obs-cyan)]/35 bg-[var(--obs-cyan-soft)] text-[var(--obs-cyan)]'
                    : 'border-[var(--obs-line)] text-[var(--obs-text-muted)]'
                }`}
              >
                Approvals: {approvalStatus.count}
              </button>
            )}

            <span className="hidden truncate md:inline">
              Gmail: {gmail ? (gmail.connected ? gmail.email || 'connected' : 'disconnected') : 'unavailable'}
            </span>
            {jobsSummary && (
              <span className="hidden font-mono-tech lg:inline tabular-nums">
                Flow: {jobsSummary.active}/{jobsSummary.total}
              </span>
            )}
          </div>
          <div className="flex items-center gap-3 shrink-0 font-mono-tech">
            <span className="hidden sm:inline text-[var(--obs-ok)]/85">REVIEW EXTERNAL ACTIONS</span>
            <span className="tabular-nums text-[var(--obs-text-secondary)]">{clock}</span>
          </div>
        </footer>
      </div>
    </div>
  )
}
