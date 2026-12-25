/** JARVIS Hands-Free Voice Bar — MediaRecorder -> /api/voice/command -> Neural TTS / speechSynthesis fallback. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type VoiceCommandResponse, type VoiceStatus } from '../lib/api'
import { Button, StatusBadge } from './ui'
import { JarvisOrb } from './motion'
import { Mic, MicOff, ShieldAlert, Sparkles, Square, Volume2, VolumeX } from 'lucide-react'

type VoiceHudState = 'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking'

const STATE_TONE: Record<VoiceHudState, 'neutral' | 'warn' | 'accent' | 'ok'> = {
  idle: 'neutral',
  listening: 'warn',
  transcribing: 'accent',
  thinking: 'accent',
  speaking: 'ok',
}

const STATE_LABEL: Record<VoiceHudState, string> = {
  idle: 'Idle',
  listening: 'Listening',
  transcribing: 'Transcribing',
  thinking: 'Thinking',
  speaking: 'Speaking',
}

export default function JarvisVoiceBar({
  onNavigate,
  disabled = false,
}: {
  onNavigate?: (page: string) => void
  disabled?: boolean
}) {
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [hudState, setHudState] = useState<VoiceHudState>('idle')
  const [autoSpeak, setAutoSpeak] = useState(true)
  const [lastResult, setLastResult] = useState<VoiceCommandResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [activeStream, setActiveStream] = useState<MediaStream | null>(null)

  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const audioRef = useRef<{ el: HTMLAudioElement; url: string } | null>(null)

  useEffect(() => {
    void api
      .get<VoiceStatus>('/voice/status')
      .then((res) => setStatus(res))
      .catch(() => setStatus(null))
    return () => {
      recorderRef.current?.stop()
      streamRef.current?.getTracks().forEach((t) => t.stop())
      if (audioRef.current) {
        audioRef.current.el.pause()
        URL.revokeObjectURL(audioRef.current.url)
      }
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel()
      }
    }
  }, [])

  const stopSpeaking = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.el.pause()
      URL.revokeObjectURL(audioRef.current.url)
      audioRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    setHudState((prev) => (prev === 'speaking' ? 'idle' : prev))
  }, [])

  const speakWithBrowserFallback = useCallback((text: string) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setHudState('idle')
      return
    }
    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(text.slice(0, 1500))
    utter.onend = () => setHudState('idle')
    utter.onerror = () => setHudState('idle')
    setHudState('speaking')
    window.speechSynthesis.speak(utter)
  }, [])

  const speakReply = useCallback(
    async (text: string, backendTtsAvailable: boolean) => {
      if (!text.trim()) {
        setHudState('idle')
        return
      }
      if (!backendTtsAvailable) {
        speakWithBrowserFallback(text)
        return
      }
      try {
        setHudState('speaking')
        const resp = await fetch('/api/voice/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: text.slice(0, 1500) }),
        })
        if (!resp.ok) {
          speakWithBrowserFallback(text)
          return
        }
        const blob = await resp.blob()
        const url = URL.createObjectURL(blob)
        const el = new Audio(url)
        audioRef.current = { el, url }
        el.onended = () => {
          URL.revokeObjectURL(url)
          if (audioRef.current?.el === el) audioRef.current = null
          setHudState('idle')
        }
        el.onerror = () => {
          URL.revokeObjectURL(url)
          if (audioRef.current?.el === el) audioRef.current = null
          speakWithBrowserFallback(text)
        }
        await el.play()
      } catch {
        speakWithBrowserFallback(text)
      }
    },
    [speakWithBrowserFallback]
  )

  const handleCommandResponse = useCallback(
    async (res: VoiceCommandResponse) => {
      setLastResult(res)
      if (autoSpeak && res.reply_text) {
        await speakReply(res.reply_text, res.tts_available)
      } else {
        setHudState('idle')
      }
    },
    [autoSpeak, speakReply]
  )

  const runTranscriptCommand = useCallback(
    async (transcript: string) => {
      setError(null)
      setHudState('thinking')
      try {
        const res = await api.post<VoiceCommandResponse>('/voice/command', { transcript })
        await handleCommandResponse(res)
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e))
        setHudState('idle')
      }
    },
    [handleCommandResponse]
  )

  const uploadAudioBlob = useCallback(
    async (blob: Blob) => {
      setError(null)
      setHudState('transcribing')
      const form = new FormData()
      form.append('file', blob, 'jarvis_command.webm')
      try {
        const resp = await fetch('/api/voice/command', {
          method: 'POST',
          body: form,
        })
        const data = await resp.json()
        if (!resp.ok) {
          throw new Error(typeof data?.detail === 'string' ? data.detail : `Voice error (${resp.status})`)
        }
        await handleCommandResponse(data as VoiceCommandResponse)
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e))
        setHudState('idle')
      }
    },
    [handleCommandResponse]
  )

  const toggleRecording = useCallback(async () => {
    if (hudState === 'listening') {
      recorderRef.current?.stop()
      return
    }
    if (hudState === 'speaking') {
      stopSpeaking()
    }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('Microphone recording (MediaRecorder) is unavailable in this browser.')
      return
    }
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      setActiveStream(stream)
      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : MediaRecorder.isTypeSupported('audio/webm')
          ? 'audio/webm'
          : ''
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      recorderRef.current = recorder
      chunksRef.current = []
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data)
      }
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        streamRef.current = null
        setActiveStream(null)
        recorderRef.current = null
        const blob = new Blob(chunksRef.current, { type: mimeType || 'audio/webm' })
        chunksRef.current = []
        if (blob.size === 0) {
          setHudState('idle')
          setError('No audio captured. Please try speaking again.')
          return
        }
        void uploadAudioBlob(blob)
      }
      recorder.start()
      setHudState('listening')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Microphone permission denied.')
      setHudState('idle')
    }
  }, [hudState, stopSpeaking, uploadAudioBlob])

  const voiceDisabled = disabled || status?.voice_enabled === false

  return (
    <div
      data-testid="jarvis-voice-bar"
      className={`mb-3 rounded-xl border obs-voice-studio px-3.5 py-2.5 ${
        hudState === 'listening'
          ? 'border-[var(--obs-warn)]/45'
          : hudState === 'speaking'
            ? 'border-[var(--obs-ok)]/40'
            : hudState === 'thinking' || hudState === 'transcribing'
              ? 'border-[var(--obs-cyan)]/45'
              : 'border-[var(--obs-line)]'
      }`}
      data-state={hudState === 'thinking' || hudState === 'transcribing' ? 'processing' : hudState}
    >
      <div className="flex flex-wrap items-center gap-3">
        <JarvisOrb state={hudState} stream={activeStream} size={42} />
        <div className="flex flex-wrap items-center gap-2">
          <span className="aevrit-label text-[var(--obs-cyan)]">JARVIS Voice</span>
          <StatusBadge tone={STATE_TONE[hudState]} dot={hudState !== 'idle'}>
            {STATE_LABEL[hudState]}
          </StatusBadge>
          {status?.voice_enabled === false && (
            <StatusBadge tone="warn">Disabled in Settings</StatusBadge>
          )}
        </div>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button
            variant={hudState === 'listening' ? 'danger' : 'secondary'}
            size="sm"
            disabled={voiceDisabled || hudState === 'transcribing' || hudState === 'thinking'}
            onClick={() => void toggleRecording()}
          >
            {hudState === 'listening' ? <MicOff size={13} /> : <Mic size={13} />}
            {hudState === 'listening' ? 'Stop Mic' : 'Talk to JARVIS'}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={voiceDisabled || hudState === 'listening' || hudState === 'transcribing' || hudState === 'thinking'}
            onClick={() => void runTranscriptCommand('Give me my morning briefing')}
          >
            <Sparkles size={13} /> Play Morning Briefing
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              const next = !autoSpeak
              setAutoSpeak(next)
              if (!next) stopSpeaking()
            }}
            title="Toggle automatic spoken replies"
          >
            {autoSpeak ? <Volume2 size={13} /> : <VolumeX size={13} />}
            {autoSpeak ? 'Auto-Speak ON' : 'Auto-Speak OFF'}
          </Button>
          {hudState === 'speaking' && (
            <Button variant="ghost" size="sm" onClick={stopSpeaking}>
              <Square size={12} /> Stop Speaking
            </Button>
          )}
        </div>
      </div>

      {error && (
        <p className="mt-2 text-xs text-[var(--obs-critical)]">{error}</p>
      )}

      {lastResult && (
        <div className="mt-2 space-y-1.5 border-t border-[var(--obs-line-subtle)] pt-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={lastResult.safety_blocked ? 'danger' : 'cool'}>
              {lastResult.intent}
            </StatusBadge>
            <span className="text-[var(--obs-text-muted)]">
              “{lastResult.transcript}”
            </span>
          </div>

          {lastResult.safety_blocked && (
            <div className="flex items-start gap-2 rounded border border-[var(--obs-critical)]/30 bg-[var(--obs-critical-soft)] px-2.5 py-1.5 text-[var(--obs-critical)]">
              <ShieldAlert size={13} className="mt-0.5 shrink-0" />
              <span>{lastResult.reply_text}</span>
            </div>
          )}

          {!lastResult.safety_blocked && (
            <p className="text-[var(--obs-text-secondary)]">{lastResult.reply_text}</p>
          )}

          {lastResult.pending_approval_ids.length > 0 && (
            <button
              type="button"
              onClick={() => onNavigate?.('approvals')}
              className="text-xs font-medium text-[var(--obs-cyan)] hover:underline cursor-pointer"
            >
              Open Approval Centre ({lastResult.pending_approval_ids.length} pending) →
            </button>
          )}

          {lastResult.citations.length > 0 && (
            <div className="flex flex-wrap gap-2 pt-1 text-[10px] font-mono-tech text-[var(--obs-text-muted)]">
              {lastResult.citations.slice(0, 3).map((c, idx) => (
                <span key={`${c.arxiv_id}-${idx}`} className="rounded border border-[var(--obs-line-subtle)] px-1.5 py-0.5">
                  {c.arxiv_id} p.{c.page_number}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
