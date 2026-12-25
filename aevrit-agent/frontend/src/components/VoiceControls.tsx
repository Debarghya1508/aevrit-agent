import { useEffect, useRef, useState } from 'react'
import { Button } from './ui'
import { IntelligenceCore } from './IntelligenceCore'
import { useUI } from '../lib/uiStore'
import { AudioLines, X } from 'lucide-react'
import { voiceNavigation, voiceStopCommand } from '../lib/voiceNavigation'
import { shouldStopAfterSilence, type VoiceActivity } from '../lib/voiceActivity'
import { desktopVoiceAction } from '../lib/desktopVoice'

type PilotResult = { status: string; reason?: string; summary?: string; source?: string }
type DesktopAPI = { start_assistance: () => Promise<{ active: boolean }>; stop_assistance: () => Promise<unknown>; assistance_status: () => Promise<{ active: boolean; activity: { action: string; status: string }[]; pilot_progress?: string }>; assistance_action: (action: string, query: string) => Promise<PilotResult>; pilot_search: (query: string) => Promise<PilotResult> }
const desktopAPI = () => (window as unknown as { pywebview?: { api?: DesktopAPI } }).pywebview?.api

type Phase = 'idle' | 'requesting' | 'recording' | 'transcribing' | 'ready' | 'error'
const MAX_SECONDS = 30

function wavFromSamples(samples: Float32Array, sourceRate: number): string {
  const length = Math.floor(samples.length * 16000 / sourceRate)
  const bytes = new ArrayBuffer(44 + length * 2)
  const view = new DataView(bytes)
  const write = (at: number, value: string) => { for (let i = 0; i < value.length; i++) view.setUint8(at + i, value.charCodeAt(i)) }
  write(0, 'RIFF'); view.setUint32(4, 36 + length * 2, true); write(8, 'WAVE'); write(12, 'fmt ')
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true)
  view.setUint32(24, 16000, true); view.setUint32(28, 32000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true)
  write(36, 'data'); view.setUint32(40, length * 2, true)
  for (let i = 0; i < length; i++) {
    const sample = Math.max(-1, Math.min(1, samples[Math.floor(i * sourceRate / 16000)] || 0))
    view.setInt16(44 + i * 2, sample < 0 ? sample * 32768 : sample * 32767, true)
  }
  const u8 = new Uint8Array(bytes)
  let binary = ''
  for (let i = 0; i < u8.length; i += 8192) binary += String.fromCharCode(...u8.subarray(i, i + 8192))
  return btoa(binary)
}

export default function VoiceControls({ onTranscript, onAutoSubmit, onNavigate, response, responseId, sessionId, processing }: { onTranscript: (text: string) => void; onAutoSubmit: (text: string) => void; onNavigate?: (page: string) => void; response: string; responseId: number | null; sessionId: string | null; processing: boolean }) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [studioOpen, setStudioOpen] = useState(false)
  const { lowPowerCore } = useUI()
  const [notice, setNotice] = useState('Voice is off. Audio stays on this device and is discarded after transcription.')
  const [speaking, setSpeaking] = useState(false)
  const [autoSpeak, setAutoSpeak] = useState(true)
  const [autoSubmit, setAutoSubmit] = useState(true)
  const [autoStop, setAutoStop] = useState(true)
  const [conversation, setConversation] = useState(false)
  const [desktopActive, setDesktopActive] = useState(false)
  const [desktopBusy, setDesktopBusy] = useState(false)
  const [fileSummary, setFileSummary] = useState('')
  const [pilotQuery, setPilotQuery] = useState('')
  const [pilotResult, setPilotResult] = useState<PilotResult | null>(null)
  const [pilotProgress, setPilotProgress] = useState('idle')
  const desktopBusyRef = useRef(false)
  const [desktopActivity, setDesktopActivity] = useState<{ action: string; status: string }[]>([])
  const desktopActiveRef = useRef(false)
  const conversationRef = useRef(false)
  const restartTimer = useRef<number | null>(null)
  const startRef = useRef<() => Promise<void>>(async () => {})
  const autoStopRef = useRef(autoStop)
  const autoSubmitRef = useRef(autoSubmit)
  const submitRef = useRef(onAutoSubmit)
  const navigateRef = useRef(onNavigate)
  autoSubmitRef.current = autoSubmit
  autoStopRef.current = autoStop
  submitRef.current = onAutoSubmit
  navigateRef.current = onNavigate
  const [engine, setEngine] = useState<string | null>(null)
  const [engineError, setEngineError] = useState(false)
  const seenResponse = useRef<number | null>(responseId)
  const seenSession = useRef<string | null>(sessionId)
  const pendingReply = useRef(false)
  const speakRef = useRef<() => Promise<void>>(async () => {})
  const audio = useRef<{ stream: MediaStream; context: AudioContext; processor: ScriptProcessorNode; source: MediaStreamAudioSourceNode; chunks: Float32Array[]; count: number; timer: number } | null>(null)
  const abort = useRef<AbortController | null>(null)
  const speechAbort = useRef<AbortController | null>(null)
  const playback = useRef<{ audio: HTMLAudioElement; url: string } | null>(null)
  const generation = useRef(0)

  const release = () => {
    const current = audio.current
    audio.current = null
    if (!current) return null
    window.clearTimeout(current.timer)
    current.processor.onaudioprocess = null
    current.source.disconnect(); current.processor.disconnect()
    current.stream.getTracks().forEach((track) => track.stop())
    void current.context.close()
    return current
  }

  const cancel = () => {
    generation.current += 1
    abort.current?.abort(); abort.current = null
    release(); setPhase('idle'); setNotice('Voice input cancelled and temporary audio discarded.')
  }

  const stopSpeaking = () => {
    speechAbort.current?.abort(); speechAbort.current = null
    if (playback.current) { playback.current.audio.pause(); URL.revokeObjectURL(playback.current.url); playback.current = null }
    setSpeaking(false)
  }
  const stopConversation = () => {
    conversationRef.current = false
    pendingReply.current = false
    setConversation(false)
    if (restartTimer.current !== null) window.clearTimeout(restartTimer.current)
    restartTimer.current = null
    cancel()
    stopSpeaking()
    setNotice('Conversation stopped. Microphone is off. An already submitted request may still finish; use Stop generation to cancel it.')
  }
  const stopDesktop = () => {
    desktopActiveRef.current = false
    setDesktopActive(false)
    void desktopAPI()?.stop_assistance().catch(() => {})
  }
  const chooseDesktopItem = async (action: 'select_file' | 'select_folder' | 'summarize_file') => {
    const api = desktopAPI()
    if (!desktopActiveRef.current || !api || desktopBusyRef.current) return
    desktopBusyRef.current = true
    setDesktopBusy(true)
    setFileSummary('')
    setNotice('Choose an item in the Windows dialog, or cancel it.')
    try {
      const result = await api.assistance_action(action, '')
      if (result.status === 'completed' && result.summary) setFileSummary(result.summary)
      setNotice(result.status === 'opened' ? 'Selected item opened.' : result.status === 'completed' ? 'Local file summary ready.' : `Selection ${result.status}: ${result.reason || 'check your desktop.'}`)
      const status = await api.assistance_status()
      setDesktopActivity(status.activity)
    } catch { setNotice('The Windows selection dialog is unavailable.') }
    finally { desktopBusyRef.current = false; setDesktopBusy(false) }
  }
  const runPilot = async (query: string) => {
    const api = desktopAPI()
    if (!desktopActiveRef.current || !api || desktopBusyRef.current) { setNotice('Start desktop assistance first.'); return }
    desktopBusyRef.current = true; setDesktopBusy(true); setPilotResult(null); setPilotProgress('starting')
    try {
      const result = await api.pilot_search(query)
      setPilotResult(result); setPilotProgress(result.status)
      setNotice(result.status === 'completed' ? 'Browser research complete.' : `Browser research ${result.status}: ${result.reason || 'stopped.'}`)
      const status = await api.assistance_status(); setDesktopActivity(status.activity)
    } catch { setPilotProgress('unavailable'); setNotice('Browser Pilot is unavailable in this desktop app.') }
    finally { desktopBusyRef.current = false; setDesktopBusy(false) }
  }
  useEffect(() => {
    const onVisibility = () => { if (document.hidden) { if (conversationRef.current) stopConversation(); if (desktopActiveRef.current) stopDesktop() } }
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [])
  useEffect(() => () => { if (desktopActiveRef.current) void desktopAPI()?.stop_assistance().catch(() => {}); desktopActiveRef.current = false; conversationRef.current = false; if (restartTimer.current !== null) window.clearTimeout(restartTimer.current); generation.current += 1; abort.current?.abort(); release(); speechAbort.current?.abort(); if (playback.current) { playback.current.audio.pause(); URL.revokeObjectURL(playback.current.url) } }, [])
  useEffect(() => {
    if (!desktopActive) return
    const timer = window.setInterval(() => { void desktopAPI()?.assistance_status().then((status) => { setDesktopActivity(status.activity); if (status.pilot_progress) setPilotProgress(status.pilot_progress); if (!status.active) { desktopActiveRef.current = false; setDesktopActive(false); setNotice('Desktop assistance expired.') } }).catch(() => { desktopActiveRef.current = false; setDesktopActive(false); setNotice('Desktop assistance unavailable.') }) }, 3000)
    return () => window.clearInterval(timer)
  }, [desktopActive])

  useEffect(() => {
    let active = true
    fetch('/api/voice/status').then(async (result) => {
      if (!result.ok) throw new Error('Voice status unavailable')
      const status = await result.json() as { recognition_engine: string | null; recognition_status: string }
      if (active) setEngine(status.recognition_engine ? `${status.recognition_engine} · ${status.recognition_status}` : 'Local recognition unavailable')
    }).catch(() => { if (active) setEngineError(true) })
    return () => { active = false }
  }, [])

  const finish = async () => {
    const current = release()
    if (!current) return
    const id = generation.current
    if (!current.count) { conversationRef.current = false; setConversation(false); setPhase('error'); setNotice('No audio captured. Check the microphone and try again.'); return }
    const samples = new Float32Array(current.count)
    let offset = 0
    for (const chunk of current.chunks) { samples.set(chunk, offset); offset += chunk.length }
    const encoded = wavFromSamples(samples, current.context.sampleRate)
    current.chunks.length = 0
    const controller = new AbortController(); abort.current = controller
    setPhase('transcribing'); setNotice('Transcribing locally…')
    try {
      const result = await fetch('/api/voice/transcribe', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ audio_base64: encoded }), signal: controller.signal })
      const body = await result.json()
      if (!result.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Local transcription failed')
      if (id !== generation.current) return
      if (!body.text?.trim()) { conversationRef.current = false; setConversation(false); setPhase('error'); setNotice('No speech recognized. Try again.'); return }
      if (typeof body.engine === 'string') setEngine(`${body.engine} · verified`)
      const transcript = body.text.trim()
      const stopCommand = voiceStopCommand(transcript)
      if (stopCommand) {
        if (conversationRef.current || stopCommand === 'listening') stopConversation()
        else { stopSpeaking(); setPhase('ready'); setNotice('Speech stopped. Microphone is off.') }
        return
      }
      const desktopAction = desktopVoiceAction(transcript)
      if (autoSubmitRef.current && desktopAction) {
        setPhase('ready')
        if (!desktopActiveRef.current || !desktopAPI()) { setNotice('Start desktop assistance to use this browser command.'); return }
        if (desktopAction.action === 'pilot_search') { stopConversation(); void runPilot(desktopAction.query); return }
        const result = await desktopAPI()!.assistance_action(desktopAction.action, desktopAction.query)
        void desktopAPI()?.assistance_status().then((status) => setDesktopActivity(status.activity)).catch(() => {})
        if (id !== generation.current) return
        stopConversation()
        if (result.status === 'completed' && result.summary) setFileSummary(result.summary)
        setNotice(result.status === 'opened' ? 'Desktop request opened. Conversation is stopped; start it again when ready.' : result.status === 'completed' ? 'Local file summary ready.' : `Desktop request ${result.status}: ${result.reason || 'check your desktop.'}`)
        return
      }
      if (autoSubmitRef.current) {
        const page = voiceNavigation(transcript)
        setPhase('ready')
        if (page && navigateRef.current) { setNotice('Opening the requested workspace.'); navigateRef.current(page) }
        else { setNotice('Sending recognized speech to AEVRIT.'); submitRef.current(transcript) }
      } else {
        onTranscript(transcript); setPhase('ready'); setNotice('Transcript added below. Review and edit it before sending.')
      }
    } catch (error) {
      if (id === generation.current) { conversationRef.current = false; setConversation(false); setPhase('error'); setNotice(error instanceof Error ? error.message : 'Local transcription failed') }
    } finally { if (abort.current === controller) abort.current = null }
  }

  const start = async () => {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) { conversationRef.current = false; setConversation(false); setPhase('error'); setNotice('Microphone access is unavailable in this desktop view.'); return }
    if (speaking) stopSpeaking()
    const id = ++generation.current
    let acquired: MediaStream | null = null
    setPhase('requesting'); setNotice('Waiting for microphone permission…')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      acquired = stream
      if (id !== generation.current) { stream.getTracks().forEach((track) => track.stop()); return }
      stream.getAudioTracks().forEach((track) => track.addEventListener('ended', () => {
        if (id !== generation.current || audio.current?.stream !== stream) return
        if (conversationRef.current) stopConversation()
        else cancel()
        setPhase('error'); setNotice('Microphone disconnected. Reconnect it and start again.')
      }, { once: true }))
      const context = new AudioContext()
      const source = context.createMediaStreamSource(stream)
      const processor = context.createScriptProcessor(4096, 1, 1)
      const chunks: Float32Array[] = []
      const current = { stream, context, source, processor, chunks, count: 0, timer: 0 }
      const activity: VoiceActivity = { lastSpeechMs: null }
      processor.onaudioprocess = (event) => {
        const limit = Math.floor(context.sampleRate * MAX_SECONDS)
        const remaining = limit - current.count
        if (remaining <= 0) return
        const part = event.inputBuffer.getChannelData(0).slice(0, remaining)
        current.chunks.push(part); current.count += part.length
        let energy = 0
        for (const sample of part) energy += sample * sample
        const level = Math.sqrt(energy / Math.max(part.length, 1))
        if (autoStopRef.current && audio.current === current && shouldStopAfterSilence(activity, level, performance.now())) void finish()
      }
      source.connect(processor); processor.connect(context.destination)
      audio.current = current
      acquired = null
      current.timer = window.setTimeout(() => { void finish() }, MAX_SECONDS * 1000)
      setPhase('recording'); setNotice('Recording locally. Stops after a pause when enabled, or press Stop; maximum 30 seconds.')
    } catch (error) { acquired?.getTracks().forEach((track) => track.stop()); if (id === generation.current) { conversationRef.current = false; setConversation(false); release(); setPhase('error'); setNotice(error instanceof Error ? `Microphone unavailable: ${error.name}` : 'Microphone unavailable.') } }
  }
  startRef.current = start

  const speak = async () => {
    if (!response) return
    const controller = new AbortController(); speechAbort.current = controller
    setSpeaking(true); setNotice('Preparing local speech…')
    try {
      const result = await fetch('/api/voice/speak', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: response.slice(0, 1500) }), signal: controller.signal })
      if (!result.ok) throw new Error('Local speech output is unavailable.')
      const blob = await result.blob()
      if (controller.signal.aborted) return
      const url = URL.createObjectURL(blob); const player = new Audio(url)
      playback.current = { audio: player, url }
      player.onended = () => {
        stopSpeaking()
        if (conversationRef.current) {
          setNotice('Reply finished. Listening resumes shortly; stop the conversation at any time.')
          const turn = generation.current
          restartTimer.current = window.setTimeout(() => { restartTimer.current = null; if (conversationRef.current && generation.current === turn) void startRef.current() }, 1000)
        } else setNotice('Local speech finished.')
      }
      player.onerror = () => { conversationRef.current = false; setConversation(false); stopSpeaking(); setNotice('Local speech playback failed.') }
      await player.play()
      if (!controller.signal.aborted && playback.current?.audio === player) setNotice(response.length > 1500 ? 'Speaking the first 1,500 characters locally.' : 'Speaking locally.')
    } catch (error) { if (!controller.signal.aborted) { conversationRef.current = false; setConversation(false); stopSpeaking(); setNotice(error instanceof Error ? error.message : 'Local speech playback failed.') } }
    finally { if (speechAbort.current === controller) speechAbort.current = null }
  }

  speakRef.current = speak
  useEffect(() => {
    if (seenSession.current !== sessionId) {
      seenSession.current = sessionId
      seenResponse.current = responseId
      pendingReply.current = false
      return
    }
    if (!autoSpeak) return
    if (processing) { pendingReply.current = true; return }
    if (!pendingReply.current || responseId == null || responseId === seenResponse.current) return
    pendingReply.current = false
    seenResponse.current = responseId
    stopSpeaking()
    void speakRef.current()
  }, [autoSpeak, processing, responseId, sessionId])

  const voiceState = phase === 'requesting' ? 'Waiting for microphone permission' : phase === 'recording' ? 'Listening' : phase === 'transcribing' ? 'Transcribing locally' : speaking ? 'Speaking' : processing ? 'Working' : phase === 'error' ? 'Voice needs attention' : phase === 'ready' ? (autoSubmit ? 'Voice input complete' : 'Transcript ready for review') : 'Microphone off'
  const coreState = phase === 'error' ? 'error' : phase === 'recording' || phase === 'transcribing' || speaking || processing ? 'processing' : 'standby'
  const beginConversation = () => { conversationRef.current = true; setConversation(true); autoStopRef.current = true; autoSubmitRef.current = true; setAutoStop(true); setAutoSubmit(true); setAutoSpeak(true); void start() }

  return <div className="mx-auto mb-2 max-w-3xl space-y-2">
    <div className="flex items-center justify-between gap-3">
      <button type="button" onClick={() => setStudioOpen((open) => !open)} aria-expanded={studioOpen} aria-controls="aevrit-voice-studio" className="inline-flex items-center gap-2 rounded-md px-2 py-1 text-xs font-medium text-[var(--obs-cyan)] transition-colors hover:bg-[var(--obs-cyan)]/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--obs-cyan)]">
        {studioOpen ? <X size={14} /> : <AudioLines size={14} />} {studioOpen ? 'Close voice studio' : 'Open voice studio'}
      </button>
      <span className="text-xs text-[var(--obs-text-muted)]" aria-live="polite">{voiceState}</span>
    </div>
    {studioOpen && <section id="aevrit-voice-studio" aria-label="Voice studio" data-state={coreState} className="obs-voice-studio overflow-hidden rounded-xl border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-5 py-4 sm:px-7">
      <div className="flex flex-col items-center gap-3 sm:flex-row sm:gap-7">
        <div className="shrink-0" aria-hidden="true"><IntelligenceCore state={coreState} lowPower={lowPowerCore} size={196} /></div>
        <div className="min-w-0 text-center sm:text-left">
          <p className="aevrit-label text-[var(--obs-cyan)]">AEVRIT VOICE</p>
          <h2 className="mt-1 font-display text-lg text-[var(--obs-text)]">{voiceState}</h2>
          <p className="mt-1 max-w-md text-xs leading-relaxed text-[var(--obs-text-secondary)]">{autoSubmit ? 'Speak a request; recording can stop after a pause and send it. Turn off automatic sending to review first.' : 'Speak naturally, review your words, then send. Use the controls below to record or hear the latest response.'}</p>
          <p className="mt-2 text-xs text-[var(--obs-text-muted)]">{conversation ? 'Conversation active · microphone resumes after each spoken reply' : 'Push to talk · Local speech processing · No background listening'}</p>
          <p className="mt-1 text-xs text-[var(--obs-text-muted)]">Recognition: {engine || (engineError ? 'status unavailable' : 'checking…')} · Speech: Windows system voice (local)</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2 sm:justify-start">
            {conversation ? <Button size="sm" variant="danger" onClick={stopConversation}>Stop conversation</Button> : <Button size="sm" variant="secondary" disabled={phase === 'requesting' || phase === 'recording' || phase === 'transcribing' || processing} onClick={beginConversation}>Start conversation</Button>}
            {speaking && <Button size="sm" variant="ghost" onClick={() => { if (conversationRef.current) stopConversation(); else { stopSpeaking(); setNotice('Speech stopped.') } }}>Stop speaking</Button>}
          </div>
          <p className="mt-3 text-xs text-[var(--obs-text-muted)]">Try “Give me my brief”, “Open Calendar”, or “Search my notes for…”</p>
        </div>
      </div>
    </section>}
    <div className="flex flex-wrap items-center gap-2">
      {desktopActive ? <Button size="sm" variant="danger" onClick={stopDesktop}>Stop desktop assistance</Button> : <Button size="sm" variant="secondary" onClick={() => { const api = desktopAPI(); if (!api) { setNotice('Desktop assistance is available only in the AEVRIT desktop app.'); return }; void api.start_assistance().then((result) => { desktopActiveRef.current = result.active; setDesktopActive(result.active); setDesktopActivity([]); setNotice('Desktop assistance active for five minutes: open a selected file or folder, Calculator, Notepad, LinkedIn or search Google by voice. Search text is sent to Google.') }).catch(() => setNotice('Desktop assistance unavailable.')) }}>Start desktop assistance</Button>}
      {desktopActive && <><Button size="sm" variant="ghost" disabled={desktopBusy} onClick={() => void chooseDesktopItem('select_file')}>Choose file</Button><Button size="sm" variant="ghost" disabled={desktopBusy} onClick={() => void chooseDesktopItem('select_folder')}>Choose folder</Button><Button size="sm" variant="ghost" disabled={desktopBusy} onClick={() => void chooseDesktopItem('summarize_file')}>Summarize text file</Button></>}
      {!studioOpen && (conversation ? <Button size="sm" variant="danger" onClick={stopConversation}>Stop conversation</Button> : <Button size="sm" variant="secondary" disabled={phase === 'requesting' || phase === 'recording' || phase === 'transcribing' || processing} onClick={beginConversation}>Start conversation</Button>)}
      {phase === 'recording' ? <Button size="sm" variant="secondary" onClick={() => void finish()}>Stop recording</Button> : <Button size="sm" variant="secondary" onClick={() => void start()} disabled={conversation || speaking || phase === 'requesting' || phase === 'transcribing' || processing}>Start microphone</Button>}
      {(phase === 'requesting' || phase === 'recording' || phase === 'transcribing') && <Button size="sm" variant="ghost" onClick={() => conversationRef.current ? stopConversation() : cancel()}>Cancel voice</Button>}
      <Button size="sm" variant="ghost" onClick={() => void speak()} disabled={!response || speaking}>Speak last response</Button>
      {speaking && !studioOpen && <Button size="sm" variant="ghost" onClick={() => { if (conversationRef.current) stopConversation(); else { stopSpeaking(); setNotice('Speech stopped.') } }}>Stop speaking</Button>}
      <label className="inline-flex items-center gap-2 text-xs text-[var(--obs-text-secondary)]"><input type="checkbox" disabled={conversation} checked={autoStop} onChange={(event) => setAutoStop(event.target.checked)} /> Stop after silence</label>
      <label className="inline-flex items-center gap-2 text-xs text-[var(--obs-text-secondary)]"><input type="checkbox" disabled={conversation} checked={autoSubmit} onChange={(event) => setAutoSubmit(event.target.checked)} /> Send recognized speech automatically</label>
      <label className="inline-flex items-center gap-2 text-xs text-[var(--obs-text-secondary)]"><input type="checkbox" disabled={conversation} checked={autoSpeak} onChange={(event) => { pendingReply.current = false; seenResponse.current = responseId; setAutoSpeak(event.target.checked); if (!event.target.checked) stopSpeaking() }} /> Speak new replies</label>
    </div>
    {desktopActive ? <p role="status" className="text-xs text-[var(--obs-cyan)]">Desktop assistance active · selected files and folders, local text summaries, Calculator, Notepad, LinkedIn, Google search · expires after 5 minutes</p> : <p className="text-xs text-[var(--obs-text-muted)]">Desktop assistance permits opening a file or folder you select, local summaries of UTF-8 text and Markdown files up to 20 KB, Calculator, Notepad and LinkedIn, and Google searches for five minutes. Search words are sent to Google.</p>}
    {desktopActivity.length > 0 && <div aria-label="Recent desktop activity" className="text-xs text-[var(--obs-text-muted)]">Recent desktop activity {desktopActivity.map((item, index) => <span key={index}> · {item.action}: {item.status}</span>)}</div>}
    {desktopActive && <section aria-label="Browser Pilot" className="rounded-lg border border-[var(--obs-line)] p-3 text-xs text-[var(--obs-text-secondary)]"><strong>Browser Pilot · Bing search only</strong><p className="mt-1">Uses a separate temporary Edge profile, without your signed-in accounts. Search words are sent to Bing. Actions on other sites, submissions and account changes are blocked.</p><div className="mt-2 flex gap-2"><input aria-label="Browser Pilot search" className="min-w-0 flex-1 rounded border border-[var(--obs-line)] bg-transparent p-2" maxLength={120} value={pilotQuery} onChange={(event) => setPilotQuery(event.target.value)} placeholder="Search topic" /><Button size="sm" variant="secondary" disabled={desktopBusy || !pilotQuery.trim()} onClick={() => void runPilot(pilotQuery)}>Search and summarize</Button></div><p role="status" className="mt-2">Browser: {pilotProgress.replaceAll('_', ' ')}</p></section>}
    {pilotResult?.summary && <section aria-label="Browser Pilot result" className="rounded-lg border border-[var(--obs-line)] p-3 text-sm text-[var(--obs-text)]"><strong>Local summary of untrusted search results</strong><p className="mt-2 whitespace-pre-wrap">{pilotResult.summary}</p><p className="mt-2 text-xs">Search source: {pilotResult.source}</p><Button size="sm" variant="ghost" onClick={() => setPilotResult(null)}>Dismiss</Button></section>}
    {fileSummary && <section aria-label="Local file summary" className="rounded-lg border border-[var(--obs-line)] p-3 text-sm text-[var(--obs-text)]"><div className="flex items-center justify-between gap-2"><strong>Local file summary</strong><Button size="sm" variant="ghost" onClick={() => setFileSummary('')}>Dismiss</Button></div><p className="mt-2 whitespace-pre-wrap">{fileSummary}</p><p className="mt-2 text-xs text-[var(--obs-text-muted)]">Generated locally from your selected file; verify against the source. Not saved to chat or Knowledge.</p></section>}
    <p role="status" className="text-xs text-[var(--obs-text-muted)]">{notice} {autoSubmit ? 'Recognized speech sends automatically; external actions remain subject to existing restrictions. ' : ''}Sending uses the selected agent mode and saves chat history.</p>
  </div>
}
