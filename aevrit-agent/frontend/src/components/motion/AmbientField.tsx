import { useEffect, useRef } from 'react'

interface Mote {
  x: number
  y: number
  vx: number
  vy: number
  r: number
  alpha: number
  hue: 'cyan' | 'indigo' | 'emerald'
}

/**
 * Ambient micro-mote field rendered on a fixed pointer-events-none canvas.
 * Pauses automatically when lowPower, prefers-reduced-motion, or tab is hidden.
 */
export function AmbientField({ disabled = false }: { disabled?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  useEffect(() => {
    if (disabled) return
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduced) return

    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    let width = window.innerWidth
    let height = window.innerHeight
    const resize = () => {
      width = window.innerWidth
      height = window.innerHeight
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5)
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(height * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    window.addEventListener('resize', resize)

    const MOTE_COUNT = 26
    const motes: Mote[] = Array.from({ length: MOTE_COUNT }, (_, i) => ({
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * 0.14,
      vy: -0.04 - Math.random() * 0.12,
      r: 0.7 + Math.random() * 1.4,
      alpha: 0.12 + Math.random() * 0.24,
      hue: i % 5 === 0 ? 'emerald' : i % 2 === 0 ? 'cyan' : 'indigo',
    }))

    const colorMap: Record<Mote['hue'], string> = {
      cyan: '56, 189, 248',
      indigo: '129, 140, 248',
      emerald: '52, 211, 153',
    }

    let rafId = 0
    let disposed = false

    const tick = () => {
      if (disposed || document.hidden) {
        rafId = 0
        return
      }
      ctx.clearRect(0, 0, width, height)
      for (let i = 0; i < motes.length; i++) {
        const m = motes[i]
        m.x += m.vx
        m.y += m.vy
        if (m.y < -8) {
          m.y = height + 8
          m.x = Math.random() * width
        }
        if (m.x < -8) m.x = width + 8
        if (m.x > width + 8) m.x = -8
        ctx.fillStyle = `rgba(${colorMap[m.hue]}, ${m.alpha})`
        ctx.beginPath()
        ctx.arc(m.x, m.y, m.r, 0, Math.PI * 2)
        ctx.fill()
      }
      rafId = requestAnimationFrame(tick)
    }

    const onVisibility = () => {
      if (document.hidden) {
        if (rafId) {
          cancelAnimationFrame(rafId)
          rafId = 0
        }
      } else if (!disposed && !rafId) {
        rafId = requestAnimationFrame(tick)
      }
    }
    document.addEventListener('visibilitychange', onVisibility)
    rafId = requestAnimationFrame(tick)

    return () => {
      disposed = true
      window.removeEventListener('resize', resize)
      document.removeEventListener('visibilitychange', onVisibility)
      if (rafId) cancelAnimationFrame(rafId)
    }
  }, [disabled])

  if (disabled) return null
  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 -z-[1] opacity-65"
    />
  )
}
