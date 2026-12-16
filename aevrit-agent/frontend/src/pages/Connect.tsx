import { Mail, MessageCircle, Globe } from 'lucide-react'

const COMPANIONS = [
  {
    name: 'WhatsApp', icon: MessageCircle, status: 'companion',
    desc: 'Reply assistance and message drafting. Live messaging requires the WhatsApp Business API or an opted-in local bridge; AEVRIT prepares replies you send yourself.',
  },
  {
    name: 'LinkedIn', icon: Globe, status: 'companion',
    desc: 'Networking assistance: connection-note drafts, follow-up reminders, recruiter-message templates. LinkedIn restricts automated scraping/messaging — AEVRIT works as a drafting companion only.',
  },
  {
    name: 'Instagram', icon: Globe, status: 'companion',
    desc: 'Content scheduling notes and caption drafts via the official Instagram Graph API (for professional accounts). No DM automation.',
  },
  {
    name: 'Gmail', icon: Mail, status: 'live',
    desc: 'Fully live integration: OAuth 2.0 with restricted scopes, read/search/classify, drafts, and approval-gated sending.',
  },
]

export default function Connect() {
  return (
    <div>
      <h2 className="text-2xl font-semibold mb-1">Aevrit Connect</h2>
      <p className="text-sm text-slate-500 mb-6">
        Communication integrations. Live integrations use authorized platform APIs; companion workflows prepare drafts for you to act on manually — clearly distinguished below.
      </p>

      <div className="grid md:grid-cols-2 gap-4">
        {COMPANIONS.map(({ name, icon: Icon, status, desc }) => (
          <div key={name} className="rounded-xl border border-white/10 bg-[#111827] p-5">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2.5">
                <Icon size={18} className="text-indigo-400" />
                <span className="font-medium">{name}</span>
              </div>
              <span className={`text-xs rounded-full px-2.5 py-1 ${
                status === 'live'
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'bg-amber-500/10 text-amber-300 border border-amber-500/20'
              }`}>
                {status === 'live' ? '● LIVE' : '○ COMPANION'}
              </span>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">{desc}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 rounded-xl border border-white/10 bg-[#111827] p-5 text-sm text-slate-400">
        <h3 className="font-medium text-slate-200 mb-2">Why companion mode?</h3>
        <p>
          Platform policies (LinkedIn, Instagram DMs) and WhatsApp's end-to-end encryption prohibit third-party
          automation of personal accounts. AEVRIT respects these boundaries: it prepares drafts, reminders and
          templates locally, and you review and send them yourself. This is a deliberate privacy and
          compliance design choice, not a limitation.
        </p>
      </div>
    </div>
  )
}
