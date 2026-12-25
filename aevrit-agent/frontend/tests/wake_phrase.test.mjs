import test from 'node:test'
import assert from 'node:assert/strict'
import { afterWakePhrase } from '../src/lib/wakePhrase.ts'

test('wake phrase is required at the beginning of a transcription', () => {
  assert.equal(afterWakePhrase('Hey AEVRIT, open Calendar.'), 'open Calendar.')
  assert.equal(afterWakePhrase('hey aevrit'), '')
  assert.equal(afterWakePhrase('They said hey aevrit open Calendar'), null)
  assert.equal(afterWakePhrase('Hey AEVRITsomething'), null)
  assert.equal(afterWakePhrase(''), null)
})
