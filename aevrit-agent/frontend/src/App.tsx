import { useState } from 'react'
import Layout, { type PageId } from './components/Layout'
import Overview from './pages/Overview'
import AgentChat from './pages/AgentChat'
import SmartInbox from './pages/SmartInbox'
import Mail from './pages/Mail'
import Career from './pages/Career'
import CareerKanban from './pages/CareerKanban'
import Calendar from './pages/Calendar'
import SkillsLibrary from './pages/SkillsLibrary'
import Settings from './pages/Settings'
import Flow from './pages/Flow'
import Memory from './pages/Memory'
import Connect from './pages/Connect'

export default function App() {
  const [page, setPage] = useState<PageId>('overview')

  return (
    <Layout page={page} setPage={setPage}>
      {page === 'overview' && <Overview />}
      {page === 'chat' && <AgentChat />}
      {page === 'inbox' && <SmartInbox />}
      {page === 'mail' && <Mail />}
      {page === 'career' && <Career />}
      {page === 'kanban' && <CareerKanban />}
      {page === 'calendar' && <Calendar />}
      {page === 'skills' && <SkillsLibrary />}
      {page === 'settings' && <Settings />}
      {page === 'approvals' && <Mail />}
      {page === 'memory' && <Memory />}
      {page === 'flow' && <Flow />}
      {page === 'connect' && <Connect />}
    </Layout>
  )
}
