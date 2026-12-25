import test from 'node:test'
import assert from 'node:assert/strict'
import { desktopVoiceAction } from '../src/lib/desktopVoice.ts'

test('accepts only bounded complete browser commands', () => {
  assert.deepEqual(desktopVoiceAction('Open my browser and search for Python internships.'), { action: 'search', query: 'Python internships' })
  assert.deepEqual(desktopVoiceAction('Hey AEVRIT, open LinkedIn'), { action: 'linkedin', query: '' })
  assert.deepEqual(desktopVoiceAction('Open calculator'), { action: 'calculator', query: '' })
  assert.deepEqual(desktopVoiceAction('Open the notepad'), { action: 'notepad', query: '' })
  assert.deepEqual(desktopVoiceAction('Open a file'), { action: 'select_file', query: '' })
  assert.deepEqual(desktopVoiceAction('Open folder'), { action: 'select_folder', query: '' })
  assert.deepEqual(desktopVoiceAction('Summarize my notes'), { action: 'summarize_file', query: '' })
  assert.deepEqual(desktopVoiceAction('Research the web for Python'), { action: 'pilot_search', query: 'Python' })
  assert.deepEqual(desktopVoiceAction('Research the way for Python programming language.'), { action: 'pilot_search', query: 'Python programming language' })
  assert.deepEqual(desktopVoiceAction('Research the way for C++ language'), { action: 'pilot_search', query: 'C++ language' })
  assert.equal(desktopVoiceAction('Research the way for    '), null)
  assert.equal(desktopVoiceAction('Tell me the way for Python'), null)
  assert.equal(desktopVoiceAction('Summarize file C:\\secrets.txt'), null)
  assert.equal(desktopVoiceAction('Open file C:\\secrets.txt'), null)
  assert.equal(desktopVoiceAction('Open calculator and delete files'), null)
  assert.equal(desktopVoiceAction('Open LinkedIn and publish a post'), null)
  assert.equal(desktopVoiceAction('Search for ' + 'x'.repeat(121)), null)
  assert.equal(desktopVoiceAction('Read this page and search for jobs'), null)
})
