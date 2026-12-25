/** A local transcription gate, not a trained wake-word detector or identity check. */
export function afterWakePhrase(text: string): string | null {
  const match = /^\s*hey[\s,]+aevrit(?:\b|$)[\s,.:!?-]*(.*)$/i.exec(text.trim())
  return match ? match[1].trim() : null
}
