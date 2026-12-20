import { useEffect, useRef, useState } from 'react'
import { Button } from './ui'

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

export default function VoiceControls({ onTranscript, response, processing }: { onTranscript: (text: string) => void; response: string; processing: boolean }) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [notice, setNotice] = useState('Voice is off. Audio stays on this device and is discarded after transcription.')
  const [speaking, setSpeaking] = useState(false)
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
  useEffect(() => () => { generation.current += 1; abort.current?.abort(); release(); speechAbort.current?.abort(); if (playback.current) { playback.current.audio.pause(); URL.revokeObjectURL(playback.current.url) } }, [])

  const finish = async () => {
    const current = release()
    if (!current) return
    const id = generation.current
    if (!current.count) { setPhase('error'); setNotice('No audio captured. Check the microphone and try again.'); return }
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
      if (!body.text?.trim()) { setPhase('error'); setNotice('No speech recognized. Try again.'); return }
      onTranscript(body.text.trim()); setPhase('ready'); setNotice('Transcript added below. Review and edit it before sending.')
    } catch (error) {
      if (id === generation.current) { setPhase('error'); setNotice(error instanceof Error ? error.message : 'Local transcription failed') }
    } finally { if (abort.current === controller) abort.current = null }
  }

  const start = async () => {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) { setPhase('error'); setNotice('Microphone access is unavailable in this desktop view.'); return }
    const id = ++generation.current
    let acquired: MediaStream | null = null
    setPhase('requesting'); setNotice('Waiting for microphone permission…')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      acquired = stream
      if (id !== generation.current) { stream.getTracks().forEach((track) => track.stop()); return }
      const context = new AudioContext()
      const source = context.createMediaStreamSource(stream)
      const processor = context.createScriptProcessor(4096, 1, 1)
      const chunks: Float32Array[] = []
      const current = { stream, context, source, processor, chunks, count: 0, timer: 0 }
      processor.onaudioprocess = (event) => {
        const limit = Math.floor(context.sampleRate * MAX_SECONDS)
        const remaining = limit - current.count
        if (remaining <= 0) return
        const part = event.inputBuffer.getChannelData(0).slice(0, remaining)
        current.chunks.push(part); current.count += part.length
      }
      source.connect(processor); processor.connect(context.destination)
      audio.current = current
      acquired = null
      current.timer = window.setTimeout(() => { void finish() }, MAX_SECONDS * 1000)
      setPhase('recording'); setNotice('Recording locally. Stop when finished; maximum 30 seconds.')
    } catch (error) { acquired?.getTracks().forEach((track) => track.stop()); if (id === generation.current) { release(); setPhase('error'); setNotice(error instanceof Error ? `Microphone unavailable: ${error.name}` : 'Microphone unavailable.') } }
  }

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
      player.onended = () => { stopSpeaking(); setNotice('Local speech finished.') }
      player.onerror = () => { stopSpeaking(); setNotice('Local speech playback failed.') }
      await player.play()
      setNotice(response.length > 1500 ? 'Speaking the first 1,500 characters locally.' : 'Speaking locally.')
    } catch (error) { if (!controller.signal.aborted) { stopSpeaking(); setNotice(error instanceof Error ? error.message : 'Local speech playback failed.') } }
    finally { if (speechAbort.current === controller) speechAbort.current = null }
  }

  return <div className="mx-auto mb-2 max-w-3xl space-y-1">
    <div className="flex flex-wrap items-center gap-2">
      {phase === 'recording' ? <Button size="sm" variant="secondary" onClick={() => void finish()}>Stop recording</Button> : <Button size="sm" variant="secondary" onClick={() => void start()} disabled={phase === 'requesting' || phase === 'transcribing' || processing}>Start microphone</Button>}
      {(phase === 'requesting' || phase === 'recording' || phase === 'transcribing') && <Button size="sm" variant="ghost" onClick={cancel}>Cancel voice</Button>}
      <Button size="sm" variant="ghost" onClick={() => void speak()} disabled={!response || speaking}>Speak last response</Button>
      {speaking && <Button size="sm" variant="ghost" onClick={stopSpeaking}>Stop speaking</Button>}
      <span className="text-xs text-[var(--obs-text-muted)]">{processing ? 'Agent processing' : speaking ? 'Speaking' : phase}</span>
    </div>
    <p role="status" className="text-xs text-[var(--obs-text-muted)]">{notice} Sending uses the selected agent mode and saves chat history.</p>
  </div>
}
