export type DesktopVoiceAction = { action: 'linkedin' | 'calculator' | 'notepad' | 'select_file' | 'select_folder'; query: '' } | { action: 'search'; query: string }

/** Only a directly spoken, complete command may be offered to the desktop scope. */
export function desktopVoiceAction(text: string): DesktopVoiceAction | null {
  const command = text.trim().replace(/[.!?]+$/, '').replace(/^hey[, ]+aevrit[, ]+/i, '')
  if (/^open linkedin$/i.test(command)) return { action: 'linkedin', query: '' }
  if (/^open (?:a |the )?file$/i.test(command)) return { action: 'select_file', query: '' }
  if (/^open (?:a |the )?folder$/i.test(command)) return { action: 'select_folder', query: '' }
  const app = /^open (?:the )?(calculator|notepad)$/i.exec(command)
  if (app) return { action: app[1].toLowerCase() as 'calculator' | 'notepad', query: '' }
  const match = /^(?:open (?:my )?browser and )?search (?:the web )?for (.{1,120})$/i.exec(command)
  if (!match || /[\x00-\x1f]/.test(match[1])) return null
  return { action: 'search', query: match[1].trim() }
}
