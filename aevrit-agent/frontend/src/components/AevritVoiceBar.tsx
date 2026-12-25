/** AEVRIT Hands-Free Voice Bar — MediaRecorder -> /api/voice/command -> Web Audio FFT TTS / speechSynthesis fallback. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type VoiceCommandResponse, type VoiceStatus } from '../lib/api'
import { useUI } from '../lib/uiStore'
import { Button, StatusBadge } from './ui'
import { AevritSphere, type AevritSphereState, BorderBeam } from './motion'
import {
  ChevronDown,
  ChevronUp,
  Mic,
  MicOff,
  ShieldAlert,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
} from 'lucide-react'

type VoiceHudState = 'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking' | 'alert'

const STATE_TONE: Record<VoiceHudState, 'neutral' | 'accent' | 'ok' | 'danger' | 'cool'> = {
  idle: 'neutral',
  listening: 'ok',
  transcribing: 'cool',
  thinking: 'cool',
  speaking: 'accent',
  alert: 'danger',
}

const STATE_LABEL: Record<VoiceHudState, string> = {
  idle: 'Standby',
  listening: 'Listening',
  transcribing: 'Transcribing',
  thinking: 'Thinking',
  speaking: 'Speaking',
  alert: 'Blocked',
}

function getAudioContextCtor(): typeof AudioContext | null {
  if (typeof window === 'undefined') return null
  return (
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext ||
    null
  )
}

export default function AevritVoiceBar({
  onNavigate,
  disabled = false,
  conversationEmpty = false,
  defaultExpanded,
}: {
  onNavigate?: (page: string) => void
  disabled?: boolean
  conversationEmpty?: boolean
  defaultExpanded?: boolean
}) {
  const { lowPowerCore } = useUI()
  const [status, setStatus] = useState<VoiceStatus | null>(null)
  const [hudState, setHudState] = useState<VoiceHudState>('idle')
  const [autoSpeak, setAutoSpeak] = useState(true)
  const [stageOverride, setStageOverride] = useState<boolean | null>(defaultExpanded ?? null)
  const [lastResult, setLastResult] = useState<VoiceCommandResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [activeStream, setActiveStream] = useState<MediaStream | null>(null)

  const mountedRef = useRef(true)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Blob[]>([])

  // Zero-rerender Web Audio output refs read directly by AevritSphere
  const ttsCtxRef = useRef<AudioContext | null>(null)
  const ttsSourceRef = useRef<AudioBufferSourceNode | null>(null)
  const outputAnalyserRef = useRef<AnalyserNode | null>(null)
  const speechPulseRef = useRef<number>(0)

  const cleanupTtsAudio = useCallback(() => {
    if (ttsSourceRef.current) {
      try {
        ttsSourceRef.current.onended = null
        ttsSourceRef.current.stop()
        ttsSourceRef.current.disconnect()
      } catch {
        // already stopped
      }
      ttsSourceRef.current = null
    }
    outputAnalyserRef.current = null
    if (ttsCtxRef.current) {
      void ttsCtxRef.current.close().catch(() => {})
      ttsCtxRef.current = null
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    speechPulseRef.current = 0
  }, [])

  useEffect(() => {
    mountedRef.current = true
    void api
      .get<VoiceStatus>('/voice/status')
      .then((res) => {
        if (mountedRef.current) setStatus(res)
      })
      .catch(() => {
        if (mountedRef.current) setStatus(null)
      })
    return () => {
      mountedRef.current = false
      const rec = recorderRef.current
      if (rec) {
        rec.ondataavailable = null
        rec.onstop = null
        if (rec.state !== 'inactive') {
          try {
            rec.stop()
          } catch {
            // already stopped
          }
        }
        recorderRef.current = null
      }
      streamRef.current?.getTracks().forEach((t) => t.stop())
      streamRef.current = null
      cleanupTtsAudio()
    }
  }, [cleanupTtsAudio])

  const stopSpeaking = useCallback(() => {
    cleanupTtsAudio()
    setHudState((prev) => (prev === 'speaking' ? 'idle' : prev))
  }, [cleanupTtsAudio])

  const speakWithBrowserFallback = useCallback((text: string) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setHudState('idle')
      return
    }
    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(text.slice(0, 1500))
    utter.onstart = () => {
      speechPulseRef.current = 0.8
    }
    utter.onboundary = () => {
      speechPulseRef.current = 0.95
    }
    utter.onend = () => {
      speechPulseRef.current = 0
      setHudState('idle')
    }
    utter.onerror = () => {
      speechPulseRef.current = 0
      setHudState('idle')
    }
    setHudState('speaking')
    window.speechSynthesis.speak(utter)
  }, [])

  const speakReply = useCallback(
    async (text: string, backendTtsAvailable: boolean) => {
      if (!text.trim()) {
        setHudState('idle')
        return
      }
      cleanupTtsAudio()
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
        const arrayBuf = await resp.arrayBuffer()
        const AudioCtor = getAudioContextCtor()
        if (!AudioCtor) {
          speakWithBrowserFallback(text)
          return
        }
        const ctx = new AudioCtor()
        ttsCtxRef.current = ctx
        if (ctx.state === 'suspended') {
          await ctx.resume()
        }
        const decoded = await ctx.decodeAudioData(arrayBuf.slice(0))
        const analyser = ctx.createAnalyser()
        analyser.fftSize = 256
        analyser.smoothingTimeConstant = 0.72
        outputAnalyserRef.current = analyser

        const source = ctx.createBufferSource()
        source.buffer = decoded
        source.connect(analyser)
        analyser.connect(ctx.destination)
        ttsSourceRef.current = source

        source.onended = () => {
          if (ttsSourceRef.current === source) {
            cleanupTtsAudio()
            setHudState('idle')
          }
        }
        source.start(0)
      } catch {
        cleanupTtsAudio()
        speakWithBrowserFallback(text)
      }
    },
    [cleanupTtsAudio, speakWithBrowserFallback]
  )

  const handleCommandResponse = useCallback(
    async (res: VoiceCommandResponse) => {
      setLastResult(res)
      if (res.safety_blocked) {
        setHudState('alert')
        if (autoSpeak && res.reply_text) {
          await speakReply(res.reply_text, res.tts_available)
        }
        return
      }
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
      cleanupTtsAudio()
      setHudState('thinking')
      try {
        const res = await api.post<VoiceCommandResponse>('/voice/command', { transcript })
        await handleCommandResponse(res)
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e))
        setHudState('idle')
      }
    },
    [cleanupTtsAudio, handleCommandResponse]
  )

  const uploadAudioBlob = useCallback(
    async (blob: Blob) => {
      setError(null)
      setHudState('transcribing')
      const form = new FormData()
      form.append('file', blob, 'aevrit_command.webm')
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
    cleanupTtsAudio()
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
  }, [cleanupTtsAudio, hudState, uploadAudioBlob])

  const voiceDisabled = disabled || status?.voice_enabled === false
  const isActive =
    hudState === 'listening' ||
    hudState === 'transcribing' ||
    hudState === 'thinking' ||
    hudState === 'speaking'
  const showStage = isActive || (stageOverride !== null ? stageOverride : conversationEmpty)
  const beamTone =
    hudState === 'alert'
      ? 'crimson'
      : hudState === 'listening'
        ? 'emerald'
        : hudState === 'thinking' || hudState === 'transcribing'
          ? 'indigo'
          : 'cyan'

  return (
    <BorderBeam active={isActive || hudState === 'alert'} tone={beamTone} className="mb-3">
      <div
        data-testid="aevrit-voice-bar"
        className="obs-voice-studio rounded-[15px] px-4 py-3"
        data-state={hudState === 'thinking' || hudState === 'transcribing' ? 'processing' : hudState}
      >
        {showStage ? (
          <div className="flex flex-col items-center gap-3 py-1">
            <div className="flex w-full items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="aevrit-label text-[var(--obs-cyan)]">AEVRIT Voice Stage</span>
                <StatusBadge tone={STATE_TONE[hudState]} dot={hudState !== 'idle'}>
                  {STATE_LABEL[hudState]}
                </StatusBadge>
                {status?.voice_enabled === false && (
                  <StatusBadge tone="warn">Disabled in Settings</StatusBadge>
                )}
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setStageOverride(false)}
                disabled={isActive}
                title="Dock voice bar"
              >
                <ChevronUp size={13} /> Dock
              </Button>
            </div>

            <AevritSphere
              state={hudState as AevritSphereState}
              stream={activeStream}
              outputAnalyserRef={outputAnalyserRef}
              speechPulseRef={speechPulseRef}
              size={148}
              lowPower={lowPowerCore}
              onClick={
                voiceDisabled || hudState === 'transcribing' || hudState === 'thinking'
                  ? undefined
                  : () => void toggleRecording()
              }
            />

            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button
                variant={hudState === 'listening' ? 'danger' : 'primary'}
                size="sm"
                disabled={voiceDisabled || hudState === 'transcribing' || hudState === 'thinking'}
                onClick={() => void toggleRecording()}
              >
                {hudState === 'listening' ? <MicOff size={13} /> : <Mic size={13} />}
                {hudState === 'listening' ? 'Stop Listening' : 'Talk to AEVRIT'}
              </Button>
              <Button
                variant="secondary"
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
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <AevritSphere
              state={hudState as AevritSphereState}
              stream={activeStream}
              outputAnalyserRef={outputAnalyserRef}
              speechPulseRef={speechPulseRef}
              size={56}
              lowPower={lowPowerCore}
              onClick={voiceDisabled ? undefined : () => void toggleRecording()}
            />
            <div className="flex flex-wrap items-center gap-2">
              <span className="aevrit-label text-[var(--obs-cyan)]">AEVRIT Voice</span>
              <StatusBadge tone={STATE_TONE[hudState]} dot={hudState !== 'idle'}>
                {STATE_LABEL[hudState]}
              </StatusBadge>
              {status?.voice_enabled === false && (
                <StatusBadge tone="warn">Disabled in Settings</StatusBadge>
              )}
            </div>

            <div className="ml-auto flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={voiceDisabled}
                onClick={() => void toggleRecording()}
              >
                <Mic size={13} />
                Talk to AEVRIT
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={voiceDisabled}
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
              <Button variant="ghost" size="sm" onClick={() => setStageOverride(true)} title="Expand Voice Stage">
                <ChevronDown size={13} /> Stage
              </Button>
            </div>
          </div>
        )}

        {error && <p className="mt-2 text-xs text-[var(--obs-critical)]">{error}</p>}

        {lastResult && (
          <div className="mt-2 space-y-1.5 border-t border-[var(--obs-line-subtle)] pt-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge tone={lastResult.safety_blocked ? 'danger' : 'cool'}>
                {lastResult.intent}
              </StatusBadge>
              <span className="text-[var(--obs-text-muted)]">“{lastResult.transcript}”</span>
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
                className="cursor-pointer text-xs font-medium text-[var(--obs-cyan)] hover:underline"
              >
                Open Approval Centre ({lastResult.pending_approval_ids.length} pending) →
              </button>
            )}

            {lastResult.citations.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1 font-mono-tech text-[10px] text-[var(--obs-text-muted)]">
                {lastResult.citations.slice(0, 3).map((c, idx) => (
                  <span
                    key={`${c.arxiv_id}-${idx}`}
                    className="rounded border border-[var(--obs-line-subtle)] px-1.5 py-0.5"
                  >
                    {c.arxiv_id} p.{c.page_number}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </BorderBeam>
  )
}
