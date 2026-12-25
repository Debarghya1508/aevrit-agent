import { Suspense, lazy, useState } from 'react'
import { MotionConfig } from 'framer-motion'
import { UIProvider } from './lib/uiStore'
import Layout, { type PageId } from './components/Layout'
import CommandPalette from './components/CommandPalette'
import { PageTransition, ToastProvider } from './components/motion'
import { Skeleton } from './components/ui'

// Lazy-loaded route chunks keep initial bundle fast and eliminate Vite >500kB warnings
const Overview = lazy(() => import('./pages/Overview'))
const AgentChat = lazy(() => import('./pages/AgentChat'))
const SmartInbox = lazy(() => import('./pages/SmartInbox'))
const Mail = lazy(() => import('./pages/Mail'))
const Approvals = lazy(() => import('./pages/Approvals'))
const Career = lazy(() => import('./pages/Career'))
const CareerKanban = lazy(() => import('./pages/CareerKanban'))
const ProfessorCRM = lazy(() => import('./pages/ProfessorCRM'))
const ResearchRadar = lazy(() => import('./pages/ResearchRadar'))
const PrepDossiers = lazy(() => import('./pages/PrepDossiers'))
const Calendar = lazy(() => import('./pages/Calendar'))
const SkillsLibrary = lazy(() => import('./pages/SkillsLibrary'))
const Settings = lazy(() => import('./pages/Settings'))
const Models = lazy(() => import('./pages/Models'))
const Memory = lazy(() => import('./pages/Memory'))
const Knowledge = lazy(() => import('./pages/Knowledge'))
const Agents = lazy(() => import('./pages/Agents'))
const MissionBoard = lazy(() => import('./pages/MissionBoard'))
const BrowserIntel = lazy(() => import('./pages/BrowserIntel'))
const Flow = lazy(() => import('./pages/Flow'))
const Connect = lazy(() => import('./pages/Connect'))
const Sentinel = lazy(() => import('./pages/Sentinel'))
const Nexus = lazy(() => import('./pages/Nexus'))

function RouteSkeleton() {
  return (
    <div className="space-y-4 py-2" aria-busy="true" aria-label="Loading workspace">
      <div className="flex items-center justify-between gap-4 border-b border-[var(--obs-line-subtle)] pb-4">
        <div className="space-y-2">
          <Skeleton variant="text" className="h-7 w-48" />
          <Skeleton variant="text" className="h-3.5 w-80 max-w-full" />
        </div>
        <Skeleton variant="rectangular" className="h-8 w-24" />
      </div>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Skeleton variant="rectangular" className="h-24 w-full" />
        <Skeleton variant="rectangular" className="h-24 w-full" />
        <Skeleton variant="rectangular" className="h-24 w-full" />
      </div>
      <Skeleton variant="rectangular" className="h-64 w-full" />
    </div>
  )
}

function StudioShell() {
  const [page, setPage] = useState<PageId>('overview')
  const [queuedPrompt, setQueuedPrompt] = useState<string | null>(null)
  const [sentinelDraft, setSentinelDraft] = useState<string | null>(null)
  const [startNewChatKey, setStartNewChatKey] = useState(0)

  const launchPrompt = (prompt: string) => {
    setQueuedPrompt(prompt)
    setPage('chat')
  }

  const startNewChat = () => {
    setQueuedPrompt(null)
    setStartNewChatKey((k) => k + 1)
    setPage('chat')
  }

  return (
    <>
      <Layout page={page} setPage={setPage}>
        <PageTransition routeKey={page}>
          <Suspense fallback={<RouteSkeleton />}>
            {page === 'overview' && <Overview onNavigate={setPage} onLaunchPrompt={launchPrompt} />}
            {page === 'chat' && (
              <AgentChat
                key={startNewChatKey}
                initialPrompt={queuedPrompt}
                onClearInitialPrompt={() => setQueuedPrompt(null)}
                initialDraft={sentinelDraft}
                onClearInitialDraft={() => setSentinelDraft(null)}
                onNavigate={(p) => setPage(p as PageId)}
              />
            )}
            {page === 'inbox' && <SmartInbox />}
            {page === 'mail' && <Mail />}
            {page === 'career' && <Career />}
            {page === 'kanban' && <CareerKanban />}
            {page === 'professors' && <ProfessorCRM />}
            {page === 'radar' && <ResearchRadar onOpenApprovals={() => setPage('approvals')} />}
            {page === 'dossiers' && <PrepDossiers onOpenApprovals={() => setPage('approvals')} />}
            {page === 'calendar' && <Calendar onOpenApprovals={() => setPage('approvals')} />}
            {page === 'skills' && <SkillsLibrary />}
            {page === 'models' && <Models />}
            {page === 'settings' && <Settings />}
            {page === 'approvals' && <Approvals />}
            {page === 'memory' && <Memory />}
            {page === 'knowledge' && <Knowledge />}
            {page === 'agents' && <Agents />}
            {page === 'nexus' && <Nexus />}
            {page === 'sentinel' && (
              <Sentinel onAttach={(text) => { setSentinelDraft(text); setPage('chat') }} />
            )}
            {page === 'missions' && <MissionBoard />}
            {page === 'browser' && <BrowserIntel />}
            {page === 'flow' && <Flow />}
            {page === 'connect' && <Connect />}
          </Suspense>
        </PageTransition>
      </Layout>
      <CommandPalette onNavigate={setPage} onNewChat={startNewChat} />
    </>
  )
}

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <UIProvider>
        <ToastProvider>
          <StudioShell />
        </ToastProvider>
      </UIProvider>
    </MotionConfig>
  )
}
