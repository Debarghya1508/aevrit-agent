import test from 'node:test'
import assert from 'node:assert/strict'
import { voiceNavigation, voiceStopCommand } from '../src/lib/voiceNavigation.ts'

test('recognizes only complete local stop commands', () => {
  assert.equal(voiceStopCommand('Stop listening.'), 'listening')
  assert.equal(voiceStopCommand('Please stop speaking!'), 'speaking')
  assert.equal(voiceStopCommand('Hey AEVRIT, stop listening'), 'listening')
  assert.equal(voiceStopCommand('Do not stop listening'), null)
  assert.equal(voiceStopCommand('Stop listening and delete my notes'), null)
  assert.equal(voiceStopCommand(''), null)
})

test('recognizes only complete safe workspace requests', () => {
  assert.equal(voiceNavigation('Open my calendar.'), 'calendar')
  assert.equal(voiceNavigation('Hey AEVRIT, open Calendar.'), 'calendar')
  assert.equal(voiceNavigation('Go to the knowledge!'), 'knowledge')
  assert.equal(voiceNavigation('show mission board'), 'missions')
  assert.equal(voiceNavigation('open calendar and create an event'), null)
  assert.equal(voiceNavigation('please open calendar'), null)
  assert.equal(voiceNavigation('open calculator'), null)
  assert.equal(voiceNavigation(''), null)
})
