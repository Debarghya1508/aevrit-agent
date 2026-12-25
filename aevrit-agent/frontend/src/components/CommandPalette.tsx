import { useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { api, type FlowJob, type ScoredOpportunity } from '../lib/api'
import { NAV_GROUPS, type PageId } from './Layout'
import { useUI } from '../lib/uiStore'
import {
  ArrowRight,
  BookOpen,
  Briefcase,
  MessageSquare,
  Search,
  Sparkles,
  Workflow,
  X,
} from 'lucide-react'

interface PaletteItem {
  id: string
  category: 'Workspace' | 'Action' | 'Skill' | 'Opportunity' | 'Automation'
  title: string
  subtitle?: string
  keywords?: string
  run: () => void
}

interface SkillSummary {
  id: number
  name: string
  description: string | null
  status: string
}

const RECENT_KEY = 'aevrit.recentCommands'

function loadRecent(): string[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY)
    return raw ? (JSON.parse(raw) as string[]) : []
  } catch {
    return []
  }
}

function saveRecent(id: string) {
  try {
    const list = [id, ...loadRecent().filter((x) => x !== id)].slice(0, 5)
    localStorage.setItem(RECENT_KEY, JSON.stringify(list))
  } catch {
    /* ignore */
  }
}

function HighlightMatch({ text, query }: { text: string; query: string }) {
  if (!query.trim()) return <>{text}</>
  const idx = text.toLowerCase().indexOf(query.trim().toLowerCase())
  if (idx === -1) return <>{text}</>
  const q = query.trim()
  return (
    <>
      {text.slice(0, idx)}
      <mark className="bg-sky-400/20 text-sky-200 rounded-xs">{text.slice(idx, idx + q.length)}</mark>
      {text.slice(idx + q.length)}
    </>
  )
}

export default function CommandPalette({
  onNavigate,
  onNewChat,
}: {
  onNavigate: (page: PageId) => void
  onNewChat: () => void
}) {
  const { paletteOpen, setPaletteOpen } = useUI()
  const [query, setQuery] = useState('')
  const [selectedIdx, setSelectedIdx] = useState(0)
  const [skills, setSkills] = useState<SkillSummary[]>([])
  const [opps, setOpps] = useState<ScoredOpportunity[]>([])
  const [jobs, setJobs] = useState<FlowJob[]>([])
  const [recentIds, setRecentIds] = useState<string[]>([])
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!paletteOpen) return
    setQuery('')
    setSelectedIdx(0)
    setRecentIds(loadRecent())
    setTimeout(() => inputRef.current?.focus(), 20)

    Promise.allSettled([
      api.get<{ skills: SkillSummary[] }>('/skills'),
      api.get<{ opportunities: ScoredOpportunity[] }>('/career/opportunities?limit=20'),
      api.get<{ jobs: FlowJob[] }>('/flow/jobs'),
    ]).then(([skRes, opRes, jRes]) => {
      if (skRes.status === 'fulfilled') setSkills(skRes.value.skills || [])
      if (opRes.status === 'fulfilled') setOpps(opRes.value.opportunities || [])
      if (jRes.status === 'fulfilled') setJobs(jRes.value.jobs || [])
    })
  }, [paletteOpen])

  const allItems = useMemo<PaletteItem[]>(() => {
    const navItems: PaletteItem[] = NAV_GROUPS.flatMap((g) =>
      g.items.map((item) => ({
        id: `nav:${item.id}`,
        category: 'Workspace' as const,
        title: item.label,
        subtitle: `${g.label} workspace`,
        keywords: `${item.id} ${g.label}`,
        run: () => onNavigate(item.id),
      }))
    )

    const actions: PaletteItem[] = [
      {
        id: 'act:new-chat',
        category: 'Action',
        title: 'Start New Agent Conversation',
        subtitle: 'Open Agent Workspace with a fresh Hermes session',
        keywords: 'chat ask hermes prompt',
        run: onNewChat,
      },
      {
        id: 'act:smart-inbox',
        category: 'Action',
        title: 'Open Smart Inbox',
        subtitle: 'Search Gmail messages, deadlines & local drafts',
        keywords: 'email gmail inbox drafts',
        run: () => onNavigate('inbox'),
      },
      {
        id: 'act:approvals',
        category: 'Action',
        title: 'Review Approval Centre',
        subtitle: 'Inspect pending external actions',
        keywords: 'approve send gate',
        run: () => onNavigate('approvals'),
      },
      {
        id: 'act:radar',
        category: 'Action',
        title: 'Open Research Radar (arXiv)',
        subtitle: 'Daily preprints, FTS5 RAG Q&A & 48h outreach',
        keywords: 'arxiv paper radar briefing rag',
        run: () => onNavigate('radar'),
      },
      {
        id: 'act:dossiers',
        category: 'Action',
        title: 'Open Prep Dossiers',
        subtitle: 'Interview & lab-meeting study packets',
        keywords: 'interview lab meeting dossier calendar',
        run: () => onNavigate('dossiers'),
      },
      {
        id: 'act:settings-sandbox',
        category: 'Action',
        title: 'Settings, DRY_RUN & Sandbox Mode',
        subtitle: 'Safety shield, Playwright sandbox & SKILL evolution',
        keywords: 'dry_run live sandbox docker skill evolution profile',
        run: () => onNavigate('settings'),
      },
    ]

    const skillItems: PaletteItem[] = skills.map((s) => ({
      id: `skill:${s.id}`,
      category: 'Skill',
      title: s.name,
      subtitle: s.description || `Skill (${s.status})`,
      keywords: `skill ${s.status}`,
      run: () => onNavigate('skills'),
    }))

    const oppItems: PaletteItem[] = opps.slice(0, 10).map((o) => ({
      id: `opp:${o.id}`,
      category: 'Opportunity',
      title: o.title.replace(/[\u034F\u200B-\u200D\uFEFF]/g, '').trim(),
      subtitle: `${o.company || o.source} · Score ${Math.round(o.score.total * 100)}%`,
      keywords: `career job internship ${o.company || ''}`,
      run: () => onNavigate('career'),
    }))

    const jobItems: PaletteItem[] = jobs.map((j) => ({
      id: `job:${j.id}`,
      category: 'Automation',
      title: j.name,
      subtitle: `${j.schedule} · ${j.enabled ? j.last_status || 'active' : 'paused'}`,
      keywords: `flow automation schedule ${j.workflow}`,
      run: () => onNavigate('flow'),
    }))

    return [...actions, ...navItems, ...skillItems, ...oppItems, ...jobItems]
  }, [jobs, onNavigate, onNewChat, opps, skills])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) {
      const recentSet = new Set(recentIds)
      const recents = recentIds
        .map((id) => allItems.find((i) => i.id === id))
        .filter((x): x is PaletteItem => !!x)
      const rest = allItems.filter((i) => !recentSet.has(i.id)).slice(0, 12)
      return [...recents, ...rest]
    }
    return allItems
      .filter(
        (i) =>
          i.title.toLowerCase().includes(q) ||
          (i.subtitle || '').toLowerCase().includes(q) ||
          (i.keywords || '').toLowerCase().includes(q) ||
          i.category.toLowerCase().includes(q)
      )
      .slice(0, 14)
  }, [allItems, query, recentIds])

  useEffect(() => {
    setSelectedIdx(0)
  }, [query])

  const execute = (item: PaletteItem) => {
    saveRecent(item.id)
    setPaletteOpen(false)
    item.run()
  }

  const iconFor = (cat: PaletteItem['category']) => {
    switch (cat) {
      case 'Action':
        return <Sparkles size={14} className="text-[var(--obs-cyan)]" />
      case 'Skill':
        return <BookOpen size={14} className="text-[var(--obs-text-muted)]" />
      case 'Opportunity':
        return <Briefcase size={14} className="text-[var(--obs-text-muted)]" />
      case 'Automation':
        return <Workflow size={14} className="text-[var(--obs-text-muted)]" />
      default:
        return <MessageSquare size={14} className="text-[var(--obs-text-muted)]" />
    }
  }

  return (
    <AnimatePresence>
      {paletteOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.16 }}
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 pt-[11vh] px-4 backdrop-blur-sm"
          onClick={() => setPaletteOpen(false)}
          role="dialog"
          aria-modal="true"
          aria-label="Global Command Palette"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: -10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: -6 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="w-full max-w-xl overflow-hidden rounded-xl obs-glass-modal"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault()
                setPaletteOpen(false)
              } else if (e.key === 'ArrowDown') {
                e.preventDefault()
                setSelectedIdx((i) => Math.min(filtered.length - 1, i + 1))
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                setSelectedIdx((i) => Math.max(0, i - 1))
              } else if (e.key === 'Enter' && filtered[selectedIdx]) {
                e.preventDefault()
                execute(filtered[selectedIdx])
              }
            }}
          >
            <div className="flex items-center gap-3 border-b border-[var(--obs-line)] px-4 py-3">
              <Search size={16} className="text-[var(--obs-cyan)] shrink-0" />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search workspaces, skills, opportunities, or actions…"
                aria-label="Command palette search"
                className="w-full bg-transparent text-sm text-[var(--obs-text)] placeholder:text-[var(--obs-text-muted)] outline-none"
              />
              <button
                type="button"
                onClick={() => setPaletteOpen(false)}
                className="rounded p-1 text-[var(--obs-text-muted)] hover:text-[var(--obs-text)] cursor-pointer"
                aria-label="Close command palette"
              >
                <X size={15} />
              </button>
            </div>

            <ul className="max-h-[55vh] divide-y divide-[var(--obs-line-subtle)] overflow-y-auto py-1">
              {filtered.length === 0 ? (
                <li className="px-4 py-8 text-center text-xs text-[var(--obs-text-muted)]">
                  No matching commands or records.
                </li>
              ) : (
                filtered.map((item, idx) => {
                  const active = idx === selectedIdx
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        onMouseEnter={() => setSelectedIdx(idx)}
                        onClick={() => execute(item)}
                        className={`flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors cursor-pointer ${
                          active ? 'bg-[var(--obs-interactive)] text-[var(--obs-text)]' : 'text-[var(--obs-text-secondary)] hover:bg-[var(--obs-elevated)]/60'
                        }`}
                      >
                        <div className="flex min-w-0 items-center gap-3">
                          <span className="shrink-0">{iconFor(item.category)}</span>
                          <div className="min-w-0">
                            <div className="truncate text-sm">
                              <HighlightMatch text={item.title} query={query} />
                            </div>
                            {item.subtitle && (
                              <div className="truncate text-xs text-[var(--obs-text-muted)]">{item.subtitle}</div>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="font-mono-tech text-[10px] uppercase tracking-wider text-[var(--obs-text-muted)]">
                            {recentIds.includes(item.id) && !query ? 'Recent' : item.category}
                          </span>
                          {active && <ArrowRight size={13} className="text-[var(--obs-cyan)]" />}
                        </div>
                      </button>
                    </li>
                  )
                })
              )}
            </ul>

            <div className="flex items-center justify-between border-t border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)]/90 px-4 py-2 text-[11px] font-mono-tech text-[var(--obs-text-muted)]">
              <span>↑↓ Navigate · Enter Execute</span>
              <span>Esc Close</span>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
