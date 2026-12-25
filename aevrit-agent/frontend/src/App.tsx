import { useState } from 'react'
import { UIProvider } from './lib/uiStore'
import Layout, { type PageId } from './components/Layout'
import CommandPalette from './components/CommandPalette'
import Overview from './pages/Overview'
import AgentChat from './pages/AgentChat'
import SmartInbox from './pages/SmartInbox'
import Mail from './pages/Mail'
import Approvals from './pages/Approvals'
import Career from './pages/Career'
import CareerKanban from './pages/CareerKanban'
import ProfessorCRM from './pages/ProfessorCRM'
import ResearchRadar from './pages/ResearchRadar'
import PrepDossiers from './pages/PrepDossiers'
import Calendar from './pages/Calendar'
import SkillsLibrary from './pages/SkillsLibrary'
import Settings from './pages/Settings'
import Models from './pages/Models'
import Memory from './pages/Memory'
import Knowledge from './pages/Knowledge'
import Agents from './pages/Agents'
import MissionBoard from './pages/MissionBoard'
import BrowserIntel from './pages/BrowserIntel'
import Flow from './pages/Flow'
import Connect from './pages/Connect'
import Sentinel from './pages/Sentinel'
import Nexus from './pages/Nexus'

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
        {page === 'sentinel' && <Sentinel onAttach={(text) => { setSentinelDraft(text); setPage('chat') }} />}
        {page === 'missions' && <MissionBoard />}
        {page === 'browser' && <BrowserIntel />}
        {page === 'flow' && <Flow />}
        {page === 'connect' && <Connect />}
      </Layout>
      <CommandPalette onNavigate={setPage} onNewChat={startNewChat} />
    </>
  )
}

export default function App() {
  return (
    <UIProvider>
      <StudioShell />
    </UIProvider>
  )
}
