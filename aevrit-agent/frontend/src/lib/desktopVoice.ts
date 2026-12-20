export type DesktopVoiceAction = { action: 'linkedin'; query: '' } | { action: 'search'; query: string }

/** Only a directly spoken, complete command may be offered to the desktop scope. */
export function desktopVoiceAction(text: string): DesktopVoiceAction | null {
  const command = text.trim().replace(/[.!?]+$/, '').replace(/^hey[, ]+aevrit[, ]+/i, '')
  if (/^open linkedin$/i.test(command)) return { action: 'linkedin', query: '' }
  const match = /^(?:open (?:my )?browser and )?search (?:the web )?for (.{1,120})$/i.exec(command)
  if (!match || /[\x00-\x1f]/.test(match[1])) return null
  return { action: 'search', query: match[1].trim() }
}
