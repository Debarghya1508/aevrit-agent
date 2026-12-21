export type DesktopVoiceAction = { action: 'linkedin' | 'calculator' | 'notepad' | 'select_file' | 'select_folder' | 'summarize_file'; query: '' } | { action: 'search' | 'pilot_search'; query: string }

/** Only a directly spoken, complete command may be offered to the desktop scope. */
export function desktopVoiceAction(text: string): DesktopVoiceAction | null {
  const command = text.trim().replace(/[.!?]+$/, '').replace(/^hey[, ]+aevrit[, ]+/i, '')
  if (/^open linkedin$/i.test(command)) return { action: 'linkedin', query: '' }
  // The local recognizer can transcribe "web" as "way". Keep the correction
  // limited to this complete, explicitly spoken research command.
  const pilot = /^(?:research|summarize) (?:the )?(?:web|way) for (.{1,120})$/i.exec(command)
  if (pilot && pilot[1].trim() && !/[\x00-\x1f]/.test(pilot[1])) return { action: 'pilot_search', query: pilot[1].trim() }
  if (/^(?:summarize|summarise) (?:a |the |my )?(?:file|document|notes)$/i.test(command)) return { action: 'summarize_file', query: '' }
  if (/^open (?:a |the )?file$/i.test(command)) return { action: 'select_file', query: '' }
  if (/^open (?:a |the )?folder$/i.test(command)) return { action: 'select_folder', query: '' }
  const app = /^open (?:the )?(calculator|notepad)$/i.exec(command)
  if (app) return { action: app[1].toLowerCase() as 'calculator' | 'notepad', query: '' }
  const match = /^(?:open (?:my )?browser and )?search (?:the web )?for (.{1,120})$/i.exec(command)
  if (!match || /[\x00-\x1f]/.test(match[1])) return null
  return { action: 'search', query: match[1].trim() }
}
