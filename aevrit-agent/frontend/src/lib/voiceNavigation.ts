/** Exact, read-only workspace shortcuts. Everything else uses the agent route. */
export function voiceNavigation(text: string): string | null {
  const normalized = text.toLowerCase().trim().replace(/[.!?]+$/, '').replace(/\s+/g, ' ')
  const match = /^(?:open|show|go to) (?:my |the )?(command centre|command center|agent workspace|calendar|knowledge|inbox|career|mission board|sentinel|nexus|approvals|settings)$/.exec(normalized)
  if (!match) return null
  const destinations: Record<string, string> = {
    'command centre': 'overview', 'command center': 'overview', 'agent workspace': 'chat',
    calendar: 'calendar', knowledge: 'knowledge', inbox: 'inbox', career: 'career',
    'mission board': 'missions', sentinel: 'sentinel', nexus: 'nexus', approvals: 'approvals', settings: 'settings',
  }
  return destinations[match[1]] || null
}
