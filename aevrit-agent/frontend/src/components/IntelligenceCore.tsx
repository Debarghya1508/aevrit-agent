import { useEffect, useRef, useState } from 'react'
import { type CoreState } from '../lib/uiStore'

const STATE_META: Record<
  CoreState,
  { label: string; rgb: string; hex: string; speed: number; pulse: number }
> = {
  standby: { label: 'STANDBY', rgb: '113, 223, 255', hex: '#71DFFF', speed: 0.16, pulse: 0.12 },
  processing: { label: 'PROCESSING', rgb: '0, 191, 255', hex: '#00BFFF', speed: 0.72, pulse: 0.35 },
  tool_execution: {
    label: 'TOOL EXECUTION',
    rgb: '156, 184, 255',
    hex: '#9CB8FF',
    speed: 0.9,
    pulse: 0.4,
  },
  awaiting_approval: {
    label: 'AWAITING APPROVAL',
    rgb: '242, 188, 104',
    hex: '#F2BC68',
    speed: 0.28,
    pulse: 0.25,
  },
  completed: { label: 'COMPLETED', rgb: '84, 214, 160', hex: '#54D6A0', speed: 0.22, pulse: 0.2 },
  error: { label: 'ERROR', rgb: '255, 100, 110', hex: '#FF646E', speed: 0.12, pulse: 0.3 },
  offline: { label: 'OFFLINE', rgb: '100, 113, 130', hex: '#647182', speed: 0.0, pulse: 0.05 },
}

/** Compact geometric emblem used for AEVRIT identity, agent turns, and loading states. */
export function IntelligenceCoreEmblem({
  size = 20,
  state = 'standby',
}: {
  size?: number
  state?: CoreState
}) {
  const stroke = STATE_META[state].hex
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <polygon
        points="12,2.5 20.2,7.25 20.2,16.75 12,21.5 3.8,16.75 3.8,7.25"
        stroke="rgba(240, 244, 248, 0.32)"
        strokeWidth="1.1"
      />
      <polygon
        points="12,6.2 17,12 12,17.8 7,12"
        stroke={stroke}
        strokeWidth="1.15"
        fill="none"
      />
      <circle cx="12" cy="12" r="1.6" fill={stroke} />
    </svg>
  )
}

/**
 * AEVRIT Intelligence Core — Precision-engineered geometric instrument.
 * Uses lightweight 2D Canvas with DPR cap (<=2), hidden-tab pause, and reduced-motion / low-power fallback.
 */
export function IntelligenceCore({
  state,
  detail,
  lowPower = false,
  size = 240,
}: {
  state: CoreState
  detail?: string | null
  lowPower?: boolean
  size?: number
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [reducedMotion, setReducedMotion] = useState(false)

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    setReducedMotion(mq.matches)
    const handler = (e: MediaQueryListEvent) => setReducedMotion(e.matches)
    mq.addEventListener('change', handler)
    return () => mq.removeEventListener('change', handler)
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = size * dpr
    canvas.height = size * dpr
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const meta = STATE_META[state]
    const cx = size / 2
    const cy = size / 2
    const rOuter = size * 0.44
    const rMid = size * 0.33
    const rInner = size * 0.22
    const rNucleus = size * 0.115

    let rafId = 0
    let lastTime = performance.now()
    let angle = 0.4

    const drawFrame = (t: number) => {
      const dt = Math.min(0.05, (t - lastTime) / 1000)
      lastTime = t
      if (!lowPower && !reducedMotion && state !== 'offline') {
        angle += dt * meta.speed
      }

      ctx.clearRect(0, 0, size, size)

      // Subtle localized radial field (restrained, never overpowering)
      const grad = ctx.createRadialGradient(cx, cy, rNucleus * 0.2, cx, cy, rOuter * 1.05)
      grad.addColorStop(0, `rgba(${meta.rgb}, ${0.14 + (lowPower || reducedMotion ? 0 : Math.sin(t * 0.002) * 0.03)})`)
      grad.addColorStop(0.55, `rgba(${meta.rgb}, 0.04)`)
      grad.addColorStop(1, 'rgba(5, 6, 9, 0)')
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(cx, cy, rOuter * 1.05, 0, Math.PI * 2)
      ctx.fill()

      // Outer calibration ticks (60 architectural ticks)
      ctx.save()
      ctx.translate(cx, cy)
      for (let i = 0; i < 60; i++) {
        const a = (i / 60) * Math.PI * 2
        const major = i % 5 === 0
        const r1 = rOuter - (major ? 7 : 3.5)
        const r2 = rOuter
        ctx.strokeStyle = major ? 'rgba(240, 244, 248, 0.26)' : 'rgba(240, 244, 248, 0.10)'
        ctx.lineWidth = major ? 1.2 : 0.8
        ctx.beginPath()
        ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1)
        ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2)
        ctx.stroke()
      }
      ctx.restore()

      // Segmented graphite ring (counter-rotating)
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(-angle * 0.55)
      ctx.lineWidth = 1.5
      for (let s = 0; s < 4; s++) {
        const start = (s * Math.PI) / 2 + 0.16
        const end = start + Math.PI / 2 - 0.32
        ctx.strokeStyle = s % 2 === 0 ? `rgba(${meta.rgb}, 0.55)` : 'rgba(240, 244, 248, 0.16)'
        ctx.beginPath()
        ctx.arc(0, 0, rMid, start, end)
        ctx.stroke()
      }
      ctx.restore()

      // Inner precision ring + orbital nodes
      ctx.save()
      ctx.translate(cx, cy)
      ctx.rotate(angle * 0.9)
      ctx.strokeStyle = 'rgba(240, 244, 248, 0.14)'
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.arc(0, 0, rInner, 0, Math.PI * 2)
      ctx.stroke()

      // 3 orbital computational nodes
      for (let n = 0; n < 3; n++) {
        const na = (n * Math.PI * 2) / 3
        const nx = Math.cos(na) * rInner
        const ny = Math.sin(na) * rInner
        ctx.fillStyle = n === 0 ? meta.hex : 'rgba(240, 244, 248, 0.65)'
        ctx.beginPath()
        ctx.arc(nx, ny, n === 0 ? 2.4 : 1.7, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.restore()

      // Polyhedral faceted nucleus (icosahedral projection)
      ctx.save()
      ctx.translate(cx, cy)
      const sides = 6
      const rot = angle * 0.4
      const pts: Array<[number, number]> = []
      for (let i = 0; i < sides; i++) {
        const a = rot + (i * Math.PI * 2) / sides
        pts.push([Math.cos(a) * rNucleus, Math.sin(a) * rNucleus])
      }
      ctx.strokeStyle = 'rgba(240, 244, 248, 0.55)'
      ctx.lineWidth = 1.15
      ctx.beginPath()
      pts.forEach(([x, y], idx) => (idx === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)))
      ctx.closePath()
      ctx.stroke()

      // Internal facet lines
      ctx.strokeStyle = `rgba(${meta.rgb}, 0.55)`
      ctx.lineWidth = 0.9
      for (let i = 0; i < sides; i += 2) {
        const [x1, y1] = pts[i]
        const [x2, y2] = pts[(i + 2) % sides]
        ctx.beginPath()
        ctx.moveTo(x1, y1)
        ctx.lineTo(x2, y2)
        ctx.stroke()
      }

      // Center core point
      ctx.fillStyle = meta.hex
      ctx.beginPath()
      ctx.arc(0, 0, 2.2, 0, Math.PI * 2)
      ctx.fill()
      ctx.restore()

      if (!lowPower && !reducedMotion && state !== 'offline' && !document.hidden) {
        rafId = requestAnimationFrame(drawFrame)
      }
    }

    drawFrame(performance.now())

    const onVisibility = () => {
      if (!document.hidden && !lowPower && !reducedMotion && state !== 'offline') {
        lastTime = performance.now()
        rafId = requestAnimationFrame(drawFrame)
      } else if (rafId) {
        cancelAnimationFrame(rafId)
      }
    }
    document.addEventListener('visibilitychange', onVisibility)

    return () => {
      if (rafId) cancelAnimationFrame(rafId)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [state, lowPower, reducedMotion, size])

  const meta = STATE_META[state]

  return (
    <div className="relative flex flex-col items-center select-none">
      <canvas
        ref={canvasRef}
        style={{ width: size, height: size }}
        aria-label={`AEVRIT Intelligence Core status: ${meta.label}`}
        role="img"
      />
      <div className="mt-1 flex items-center gap-2 text-[11px]">
        <span
          className="h-1.5 w-1.5 rounded-full"
          style={{ backgroundColor: meta.hex }}
          aria-hidden="true"
        />
        <span className="font-mono-tech tracking-[0.14em] text-slate-200">{meta.label}</span>
        {(lowPower || reducedMotion) && (
          <span className="font-mono-tech text-[10px] text-slate-500">· STATIC</span>
        )}
      </div>
      {detail && <div className="mt-0.5 text-xs text-slate-400 text-center max-w-xs">{detail}</div>}
    </div>
  )
}
