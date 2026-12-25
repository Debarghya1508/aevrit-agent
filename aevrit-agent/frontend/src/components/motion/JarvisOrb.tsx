import { useEffect, useRef } from 'react'

export type JarvisOrbState = 'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking'

const ORB_PALETTE: Record<JarvisOrbState, { hex: string; rgb: string }> = {
  idle: { hex: '#38BDF8', rgb: '56, 189, 248' },
  listening: { hex: '#F59E0B', rgb: '245, 158, 11' },
  transcribing: { hex: '#818CF8', rgb: '129, 140, 248' },
  thinking: { hex: '#38BDF8', rgb: '56, 189, 248' },
  speaking: { hex: '#10B981', rgb: '16, 185, 129' },
}

/**
 * Reactive audio orb driven by the caller's single MediaStream (never calls getUserMedia).
 * Gracefully falls back to smooth procedural sine-wave rings when AudioContext is unavailable.
 */
export function JarvisOrb({
  state,
  stream = null,
  size = 52,
}: {
  state: JarvisOrbState
  stream?: MediaStream | null
  size?: number
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = size * dpr
    canvas.height = size * dpr
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

    let rafId = 0
    let audioCtx: AudioContext | null = null
    let analyser: AnalyserNode | null = null
    let freqData: Uint8Array<ArrayBuffer> | null = null

    if (stream && state === 'listening' && typeof window !== 'undefined') {
      const AudioCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (AudioCtor) {
        try {
          audioCtx = new AudioCtor()
          const source = audioCtx.createMediaStreamSource(stream)
          analyser = audioCtx.createAnalyser()
          analyser.fftSize = 64
          source.connect(analyser)
          freqData = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount))
        } catch {
          analyser = null
          freqData = null
        }
      }
    }

    const palette = ORB_PALETTE[state]
    const cx = size / 2
    const cy = size / 2
    const baseR = size * 0.28

    const render = (t: number) => {
      ctx.clearRect(0, 0, size, size)

      let energy = 0
      if (analyser && freqData) {
        analyser.getByteFrequencyData(freqData)
        let sum = 0
        for (let i = 0; i < freqData.length; i++) sum += freqData[i]
        energy = sum / (freqData.length * 255)
      } else if (!reducedMotion) {
        energy =
          state === 'speaking'
            ? 0.28 + 0.16 * Math.sin(t * 0.012)
            : state === 'thinking' || state === 'transcribing'
              ? 0.18 + 0.08 * Math.sin(t * 0.008)
              : state === 'listening'
                ? 0.22 + 0.1 * Math.sin(t * 0.01)
                : 0.05 + 0.03 * Math.sin(t * 0.0028)
      }

      // Outer ambient halo
      const haloR = baseR * (1.85 + energy * 0.65)
      const grad = ctx.createRadialGradient(cx, cy, baseR * 0.15, cx, cy, haloR)
      grad.addColorStop(0, `rgba(${palette.rgb}, ${0.42 + energy * 0.35})`)
      grad.addColorStop(0.55, `rgba(${palette.rgb}, ${0.12 + energy * 0.15})`)
      grad.addColorStop(1, `rgba(${palette.rgb}, 0)`)
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(cx, cy, haloR, 0, Math.PI * 2)
      ctx.fill()

      // Waveform ring (audio bins or smooth sine fallback)
      const segments = 32
      ctx.beginPath()
      for (let i = 0; i <= segments; i++) {
        const angle = (i / segments) * Math.PI * 2
        let wobble = 0
        if (freqData && freqData.length > 0) {
          const bin = freqData[i % freqData.length] / 255
          wobble = bin * (size * 0.16)
        } else if (!reducedMotion) {
          const phase = t * (state === 'speaking' ? 0.009 : state === 'idle' ? 0.002 : 0.006)
          wobble = (Math.sin(angle * 4 + phase) * 0.5 + 0.5) * energy * (size * 0.14)
        }
        const r = baseR + 3 + wobble
        const x = cx + Math.cos(angle) * r
        const y = cy + Math.sin(angle) * r
        if (i === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
      }
      ctx.closePath()
      ctx.strokeStyle = `rgba(${palette.rgb}, ${0.55 + energy * 0.4})`
      ctx.lineWidth = 1.4
      ctx.stroke()

      // Crisp inner nucleus
      ctx.beginPath()
      ctx.arc(cx, cy, baseR * (0.62 + energy * 0.14), 0, Math.PI * 2)
      ctx.fillStyle = palette.hex
      ctx.fill()

      if (!reducedMotion && !document.hidden) {
        rafId = requestAnimationFrame(render)
      }
    }

    render(performance.now())

    return () => {
      if (rafId) cancelAnimationFrame(rafId)
      if (audioCtx) {
        void audioCtx.close().catch(() => {})
      }
    }
  }, [state, stream, size])

  return (
    <canvas
      ref={canvasRef}
      style={{ width: size, height: size }}
      aria-label={`JARVIS voice orb: ${state}`}
      role="img"
      className="shrink-0"
    />
  )
}
