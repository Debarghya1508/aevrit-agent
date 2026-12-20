/** Conservative end-of-utterance detection; never treats silence alone as speech. */
export interface VoiceActivity { lastSpeechMs: number | null }

export function shouldStopAfterSilence(state: VoiceActivity, level: number, nowMs: number): boolean {
  if (level >= 0.015) {
    state.lastSpeechMs = nowMs
    return false
  }
  return state.lastSpeechMs !== null && nowMs - state.lastSpeechMs >= 1400
}
