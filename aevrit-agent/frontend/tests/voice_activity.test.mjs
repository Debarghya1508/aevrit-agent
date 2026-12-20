import test from 'node:test'
import assert from 'node:assert/strict'
import { shouldStopAfterSilence } from '../src/lib/voiceActivity.ts'

test('stops after speech followed by a pause, not silence alone', () => {
  const state = { lastSpeechMs: null }
  assert.equal(shouldStopAfterSilence(state, 0, 10000), false)
  assert.equal(shouldStopAfterSilence(state, 0.03, 11000), false)
  assert.equal(shouldStopAfterSilence(state, 0, 12399), false)
  assert.equal(shouldStopAfterSilence(state, 0, 12400), true)
})
