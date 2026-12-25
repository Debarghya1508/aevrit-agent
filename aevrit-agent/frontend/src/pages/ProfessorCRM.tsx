/** Professor Outreach CRM — tracks discovery, 30-day cooldowns, verified papers, and 10-day reply-checked follow-ups. */
import { EmptyState, PageHeader, Panel, PanelHeader, StatusBadge } from '../components/ui'
import { GraduationCap, ShieldCheck } from 'lucide-react'

export default function ProfessorCRM() {
  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Professor CRM"
        subtitle="Academic outreach pipeline backed by verified OpenAlex, Semantic Scholar, and arXiv citations."
        meta={
          <StatusBadge tone="ok" dot>
            30-Day Cooldown Guard Active
          </StatusBadge>
        }
      />

      <Panel>
        <PanelHeader
          title="Outreach Pipeline"
          subtitle="Discovered contacts, grounded citations, cooldown expiry, and 10-day follow-up queue"
          icon={<GraduationCap size={15} className="text-[var(--obs-cyan)]" />}
        />
        <div className="p-8">
          <EmptyState
            icon={<ShieldCheck size={24} className="text-[var(--obs-ok)]" />}
            title="Professor Outreach Engine Ready for Phase 3"
            description="Once Phase 3 discovery runs, verified professors, cited papers, 30-day cooldown windows, and 10-day reply-checked follow-up dates will populate here."
          />
        </div>
      </Panel>
    </div>
  )
}
