/** Exact, read-only shortcuts while the microphone is already explicitly active. */
function normalizeVoiceCommand(text: string): string {
  return text.toLowerCase().trim().replace(/[.!?]+$/, '').replace(/\s+/g, ' ')
    .replace(/^hey[, ]+aevrit[, ]+/, '')
}

export function voiceStopCommand(text: string): 'listening' | 'speaking' | null {
  const normalized = normalizeVoiceCommand(text)
  const match = /^(?:please )?stop (listening|speaking)$/.exec(normalized)
  return match ? match[1] as 'listening' | 'speaking' : null
}

export function voiceNavigation(text: string): string | null {
  const normalized = normalizeVoiceCommand(text)
  const match = /^(?:open|show|go to) (?:my |the )?(command centre|command center|agent workspace|calendar|knowledge|inbox|career|mission board|sentinel|nexus|approvals|settings)$/.exec(normalized)
  if (!match) return null
  const destinations: Record<string, string> = {
    'command centre': 'overview', 'command center': 'overview', 'agent workspace': 'chat',
    calendar: 'calendar', knowledge: 'knowledge', inbox: 'inbox', career: 'career',
    'mission board': 'missions', sentinel: 'sentinel', nexus: 'nexus', approvals: 'approvals', settings: 'settings',
  }
  return destinations[match[1]] || null
}
