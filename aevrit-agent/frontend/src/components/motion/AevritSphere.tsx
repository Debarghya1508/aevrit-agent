import { type MutableRefObject, useEffect, useRef } from 'react'

export type AevritSphereState =
  | 'idle'
  | 'listening'
  | 'transcribing'
  | 'thinking'
  | 'speaking'
  | 'alert'

interface SpherePalette {
  primary: [number, number, number]
  secondary: [number, number, number]
  accent: [number, number, number]
  coreHex: string
  ringSpeed: number
  spinSpeed: number
}

// Strict semantic color discipline: Amber is reserved for DRY_RUN / handoff warnings.
const PALETTES: Record<AevritSphereState, SpherePalette> = {
  idle: {
    primary: [56, 189, 248], // Holographic Cyan #38BDF8
    secondary: [99, 102, 241], // Electric Indigo #6366F1
    accent: [125, 211, 252],
    coreHex: '#38BDF8',
    ringSpeed: 0.45,
    spinSpeed: 0.22,
  },
  listening: {
    primary: [34, 211, 238], // Luminous Aqua #22D3EE
    secondary: [52, 211, 153], // Signal Emerald #34D399
    accent: [103, 232, 249],
    coreHex: '#22D3EE',
    ringSpeed: 0.85,
    spinSpeed: 0.38,
  },
  transcribing: {
    primary: [129, 140, 248], // Indigo #818CF8
    secondary: [168, 85, 247], // Violet #A855F7
    accent: [192, 132, 252],
    coreHex: '#818CF8',
    ringSpeed: 1.45,
    spinSpeed: 0.72,
  },
  thinking: {
    primary: [129, 140, 248], // Indigo #818CF8
    secondary: [168, 85, 247], // Violet #A855F7
    accent: [167, 139, 250],
    coreHex: '#A855F7',
    ringSpeed: 1.65,
    spinSpeed: 0.82,
  },
  speaking: {
    primary: [56, 189, 248], // Radiant Cyan #38BDF8
    secondary: [96, 165, 250], // Blue #60A5FA
    accent: [129, 140, 248], // Indigo #818CF8
    coreHex: '#60A5FA',
    ringSpeed: 1.15,
    spinSpeed: 0.48,
  },
  alert: {
    primary: [244, 63, 94], // Precision Crimson #F43F5E
    secondary: [251, 113, 133],
    accent: [244, 63, 94],
    coreHex: '#F43F5E',
    ringSpeed: 0.65,
    spinSpeed: 0.28,
  },
}

interface FibNode {
  x: number
  y: number
  z: number
  lat: number
  lon: number
  neighbors: number[]
}

const NODE_COUNT = 320
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5))

// Precompute Fibonacci unit sphere + 2 nearest neighbors ONCE at module load (no O(N^2) per frame).
const SPHERE_NODES: FibNode[] = (() => {
  const nodes: FibNode[] = []
  for (let i = 0; i < NODE_COUNT; i++) {
    const y = 1 - (i / (NODE_COUNT - 1)) * 2
    const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y))
    const theta = GOLDEN_ANGLE * i
    const x = Math.cos(theta) * radiusAtY
    const z = Math.sin(theta) * radiusAtY
    nodes.push({
      x,
      y,
      z,
      lat: Math.asin(Math.max(-1, Math.min(1, y))),
      lon: theta,
      neighbors: [],
    })
  }
  for (let i = 0; i < NODE_COUNT; i++) {
    const a = nodes[i]
    let d1 = Infinity
    let d2 = Infinity
    let n1 = -1
    let n2 = -1
    for (let j = i + 1; j < NODE_COUNT; j++) {
      const b = nodes[j]
      const dx = a.x - b.x
      const dy = a.y - b.y
      const dz = a.z - b.z
      const dist = dx * dx + dy * dy + dz * dz
      if (dist < d1) {
        d2 = d1
        n2 = n1
        d1 = dist
        n1 = j
      } else if (dist < d2) {
        d2 = dist
        n2 = j
      }
    }
    if (n1 !== -1) a.neighbors.push(n1)
    if (n2 !== -1) a.neighbors.push(n2)
  }
  return nodes
})()

interface OrbitalRing {
  tiltX: number
  tiltZ: number
  radiusMul: number
  speed: number
  phase: number
  useSecondary: boolean
}

const ORBITAL_RINGS: OrbitalRing[] = [
  { tiltX: 1.15, tiltZ: 0.35, radiusMul: 1.24, speed: 1.0, phase: 0, useSecondary: false },
  { tiltX: 0.85, tiltZ: -0.9, radiusMul: 1.34, speed: -0.78, phase: 2.1, useSecondary: true },
  { tiltX: 1.48, tiltZ: 1.15, radiusMul: 1.42, speed: 0.62, phase: 4.2, useSecondary: false },
]

function rgbStr(rgb: [number, number, number], alpha: number): string {
  return `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${Math.max(0, Math.min(1, alpha)).toFixed(3)})`
}

/**
 * Pure-math high-DPI 3D Holographic Sphere for AEVRIT.
 * - Precomputed 320-node Fibonacci lattice + neighbor edges
 * - 3 tilted additive orbital rings with luminous beads
 * - Volumetric multi-stop plasma core
 * - Zero-rerender dual-direction Web Audio FFT sync (input MediaStream + output AnalyserNode ref)
 */
export function AevritSphere({
  state,
  stream = null,
  outputAnalyserRef,
  speechPulseRef,
  size = 184,
  lowPower = false,
  modeRing,
  onClick,
  className = '',
}: {
  state: AevritSphereState
  stream?: MediaStream | null
  outputAnalyserRef?: MutableRefObject<AnalyserNode | null>
  speechPulseRef?: MutableRefObject<number>
  size?: number
  lowPower?: boolean
  modeRing?: 'dry_run' | 'live'
  onClick?: () => void
  className?: string
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const pointerRef = useRef({ tx: 0, ty: 0, x: 0, y: 0 })

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.round(size * dpr)
    canvas.height = Math.round(size * dpr)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

    let rafId = 0
    let disposed = false
    let localAudioCtx: AudioContext | null = null
    let micAnalyser: AnalyserNode | null = null
    let micData: Uint8Array<ArrayBuffer> | null = null
    let outData: Uint8Array<ArrayBuffer> | null = null

    if (stream && state === 'listening' && typeof window !== 'undefined') {
      const AudioCtor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (AudioCtor) {
        try {
          localAudioCtx = new AudioCtor()
          if (localAudioCtx.state === 'suspended') {
            void localAudioCtx.resume().catch(() => {})
          }
          const src = localAudioCtx.createMediaStreamSource(stream)
          micAnalyser = localAudioCtx.createAnalyser()
          micAnalyser.fftSize = 256
          micAnalyser.smoothingTimeConstant = 0.72
          src.connect(micAnalyser)
          micData = new Uint8Array(new ArrayBuffer(micAnalyser.frequencyBinCount))
        } catch {
          micAnalyser = null
          micData = null
        }
      }
    }

    const palette = PALETTES[state]
    const cx = size / 2
    const cy = size / 2
    const baseR = size * 0.258
    const fov = size * 1.95

    let bass = 0
    let mid = 0
    let treble = 0
    let rotY = 0
    let rotX = 0.22
    let lastTs = performance.now()

    const px = new Float32Array(NODE_COUNT)
    const py = new Float32Array(NODE_COUNT)
    const pz = new Float32Array(NODE_COUNT)
    const pScale = new Float32Array(NODE_COUNT)
    const sortedIdx = new Uint16Array(NODE_COUNT)
    for (let i = 0; i < NODE_COUNT; i++) sortedIdx[i] = i

    const readBands = (t: number) => {
      let rawBass = 0
      let rawMid = 0
      let rawTreble = 0

      let activeAnalyser: AnalyserNode | null = null
      let buf: Uint8Array<ArrayBuffer> | null = null

      if (state === 'listening' && micAnalyser && micData) {
        activeAnalyser = micAnalyser
        buf = micData
      } else if (state === 'speaking' && outputAnalyserRef?.current) {
        activeAnalyser = outputAnalyserRef.current
        if (!outData || outData.length !== activeAnalyser.frequencyBinCount) {
          outData = new Uint8Array(new ArrayBuffer(activeAnalyser.frequencyBinCount))
        }
        buf = outData
      }

      if (activeAnalyser && buf) {
        activeAnalyser.getByteFrequencyData(buf)
        const n = buf.length
        const bEnd = Math.max(1, Math.floor(n * 0.25))
        const mEnd = Math.max(bEnd + 1, Math.floor(n * 0.65))
        let sb = 0
        let sm = 0
        let st = 0
        for (let i = 0; i < bEnd; i++) sb += buf[i]
        for (let i = bEnd; i < mEnd; i++) sm += buf[i]
        for (let i = mEnd; i < n; i++) st += buf[i]
        rawBass = sb / (bEnd * 255)
        rawMid = sm / (Math.max(1, mEnd - bEnd) * 255)
        rawTreble = st / (Math.max(1, n - mEnd) * 255)
      } else if (!reducedMotion && !lowPower) {
        const pulse = speechPulseRef?.current ?? 0
        if (pulse > 0.01) {
          speechPulseRef!.current = pulse * 0.9
        }
        if (state === 'speaking') {
          rawBass = 0.22 + pulse * 0.55 + Math.abs(Math.sin(t * 0.0085)) * 0.14
          rawMid = 0.26 + pulse * 0.62 + Math.abs(Math.sin(t * 0.014)) * 0.18
          rawTreble = 0.16 + pulse * 0.45 + Math.abs(Math.cos(t * 0.02)) * 0.12
        } else if (state === 'thinking' || state === 'transcribing') {
          rawBass = 0.12 + 0.07 * Math.sin(t * 0.006)
          rawMid = 0.2 + 0.1 * Math.sin(t * 0.009)
          rawTreble = 0.22 + 0.12 * Math.cos(t * 0.012)
        } else if (state === 'listening') {
          rawBass = 0.18 + 0.08 * Math.sin(t * 0.007)
          rawMid = 0.22 + 0.1 * Math.cos(t * 0.011)
          rawTreble = 0.14 + 0.08 * Math.sin(t * 0.015)
        } else if (state === 'alert') {
          const throb = Math.pow(Math.sin(t * 0.0075) * 0.5 + 0.5, 2)
          rawBass = 0.15 + throb * 0.35
          rawMid = 0.12 + throb * 0.24
          rawTreble = 0.1 + throb * 0.2
        } else {
          rawBass = 0.04 + 0.03 * Math.sin(t * 0.0018)
          rawMid = 0.03 + 0.02 * Math.sin(t * 0.0024)
          rawTreble = 0.02 + 0.02 * Math.cos(t * 0.003)
        }
      }

      // Silky exponential lerp smoothing
      bass += (rawBass - bass) * 0.22
      mid += (rawMid - mid) * 0.25
      treble += (rawTreble - treble) * 0.2
    }

    const renderFrame = (ts: number) => {
      if (disposed) return
      const dt = Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000))
      lastTs = ts

      readBands(ts)

      // Smooth pointer tilt
      const p = pointerRef.current
      p.x += (p.tx - p.x) * 0.08
      p.y += (p.ty - p.y) * 0.08

      if (!reducedMotion && !lowPower) {
        rotY += dt * (palette.spinSpeed + treble * 0.55)
        rotX = 0.22 + Math.sin(ts * 0.00045) * 0.1 + p.y * 0.35
      }
      const effRotY = rotY + p.x * 0.35
      const cosY = Math.cos(effRotY)
      const sinY = Math.sin(effRotY)
      const cosX = Math.cos(rotX)
      const sinX = Math.sin(rotX)

      ctx.clearRect(0, 0, size, size)

      // Optional subtle DRY_RUN / LIVE perimeter ring for Overview Neural Core
      if (modeRing) {
        const ringColor = modeRing === 'dry_run' ? '245, 158, 11' : '16, 185, 129'
        ctx.save()
        ctx.beginPath()
        ctx.arc(cx, cy, size * 0.475, 0, Math.PI * 2)
        ctx.strokeStyle = `rgba(${ringColor}, ${0.32 + bass * 0.28})`
        ctx.lineWidth = 1.15
        ctx.setLineDash(modeRing === 'dry_run' ? [4, 5] : [])
        ctx.stroke()
        ctx.restore()
      }

      // Outer ambient volumetric corona
      const radius = baseR * (1 + bass * 0.19)
      const coronaR = radius * (1.82 + treble * 0.28)
      const corona = ctx.createRadialGradient(cx, cy, radius * 0.1, cx, cy, coronaR)
      corona.addColorStop(0, rgbStr(palette.primary, 0.36 + bass * 0.3))
      corona.addColorStop(0.38, rgbStr(palette.secondary, 0.15 + mid * 0.16))
      corona.addColorStop(0.75, rgbStr(palette.primary, 0.04))
      corona.addColorStop(1, 'rgba(5, 7, 12, 0)')
      ctx.fillStyle = corona
      ctx.beginPath()
      ctx.arc(cx, cy, coronaR, 0, Math.PI * 2)
      ctx.fill()

      // Volumetric plasma core
      const coreR = radius * (0.56 + bass * 0.14)
      const coreGrad = ctx.createRadialGradient(
        cx - coreR * 0.22,
        cy - coreR * 0.22,
        coreR * 0.06,
        cx,
        cy,
        coreR
      )
      coreGrad.addColorStop(0, 'rgba(255, 255, 255, 0.85)')
      coreGrad.addColorStop(0.28, rgbStr(palette.accent, 0.72))
      coreGrad.addColorStop(0.68, rgbStr(palette.secondary, 0.28))
      coreGrad.addColorStop(1, rgbStr(palette.primary, 0))
      ctx.fillStyle = coreGrad
      ctx.beginPath()
      ctx.arc(cx, cy, coreR, 0, Math.PI * 2)
      ctx.fill()

      // Project Fibonacci lattice with 3D spherical harmonic ripples driven by Mid/Voice Formants
      const rippleAmp = mid * (state === 'idle' ? 0.04 : 0.18)
      const phaseT = ts * 0.0045
      for (let i = 0; i < NODE_COUNT; i++) {
        const node = SPHERE_NODES[i]
        const wave =
          rippleAmp > 0.002
            ? Math.sin(node.lat * 5 + phaseT) * Math.cos(node.lon * 3 - phaseT * 0.7) * rippleAmp
            : 0
        const r = radius * (1 + wave)
        const x0 = node.x * r
        const y0 = node.y * r
        const z0 = node.z * r

        // Rotate Y then X
        const x1 = x0 * cosY - z0 * sinY
        const z1 = x0 * sinY + z0 * cosY
        const y2 = y0 * cosX - z1 * sinX
        const z2 = y0 * sinX + z1 * cosX

        const scale = fov / (fov + z2 + radius)
        px[i] = cx + x1 * scale
        py[i] = cy + y2 * scale
        pz[i] = z2
        pScale[i] = scale
      }

      // Draw precomputed synaptic neighbor filaments on foreground nodes
      ctx.save()
      ctx.lineWidth = size > 100 ? 0.7 : 0.5
      ctx.beginPath()
      for (let i = 0; i < NODE_COUNT; i++) {
        if (pz[i] > radius * 0.18) continue
        const nb = SPHERE_NODES[i].neighbors
        for (let k = 0; k < nb.length; k++) {
          const j = nb[k]
          if (pz[j] > radius * 0.25) continue
          ctx.moveTo(px[i], py[i])
          ctx.lineTo(px[j], py[j])
        }
      }
      ctx.strokeStyle = rgbStr(palette.primary, 0.13 + mid * 0.16)
      ctx.stroke()
      ctx.restore()

      // Sort back-to-front by z (lightweight typed array sort)
      sortedIdx.sort((a, b) => pz[b] - pz[a])

      for (let s = 0; s < NODE_COUNT; s++) {
        const i = sortedIdx[s]
        const depth = (radius - pz[i]) / (radius * 2) // 0 = far, 1 = near
        const alpha = 0.14 + Math.max(0, Math.min(1, depth)) * (0.72 + treble * 0.14)
        const dotR = Math.max(0.55, (size / 140) * pScale[i] * (0.8 + depth * 0.95))
        const color = i % 3 === 0 ? palette.secondary : i % 7 === 0 ? palette.accent : palette.primary
        ctx.fillStyle = rgbStr(color, alpha)
        ctx.beginPath()
        ctx.arc(px[i], py[i], dotR, 0, Math.PI * 2)
        ctx.fill()
      }

      // 3 tilted 3D orbital energy rings with additive blending & light beads
      ctx.save()
      ctx.globalCompositeOperation = 'lighter'
      const ringTime = ts * 0.001 * (palette.ringSpeed + treble * 1.4)
      for (let rIdx = 0; rIdx < ORBITAL_RINGS.length; rIdx++) {
        const ring = ORBITAL_RINGS[rIdx]
        const rr = radius * ring.radiusMul
        const col = ring.useSecondary ? palette.secondary : palette.primary
        const cxR = Math.cos(ring.tiltX)
        const sxR = Math.sin(ring.tiltX)
        const czR = Math.cos(ring.tiltZ + ringTime * 0.14 * (rIdx % 2 === 0 ? 1 : -1))
        const szR = Math.sin(ring.tiltZ + ringTime * 0.14 * (rIdx % 2 === 0 ? 1 : -1))

        ctx.beginPath()
        const steps = 64
        let beadX = cx
        let beadY = cy
        let beadZ = 0
        const beadAngle = ringTime * ring.speed + ring.phase

        for (let k = 0; k <= steps; k++) {
          const a = (k / steps) * Math.PI * 2
          const lx = Math.cos(a) * rr
          const ly = Math.sin(a) * rr
          // Tilt X then Z
          const y1 = ly * cxR
          const z1 = ly * sxR
          const x2 = lx * czR - y1 * szR
          const y2 = lx * szR + y1 * czR
          const sc = fov / (fov + z1 + radius)
          const sx = cx + x2 * sc
          const sy = cy + y2 * sc
          if (k === 0) ctx.moveTo(sx, sy)
          else ctx.lineTo(sx, sy)
        }
        ctx.strokeStyle = rgbStr(col, 0.18 + treble * 0.22)
        ctx.lineWidth = size > 100 ? 1.15 : 0.85
        ctx.stroke()

        // Luminous traveling bead
        const blx = Math.cos(beadAngle) * rr
        const bly = Math.sin(beadAngle) * rr
        const by1 = bly * cxR
        const bz1 = bly * sxR
        const bx2 = blx * czR - by1 * szR
        const by2 = blx * szR + by1 * czR
        const bsc = fov / (fov + bz1 + radius)
        beadX = cx + bx2 * bsc
        beadY = cy + by2 * bsc
        beadZ = bz1

        const beadR = Math.max(1.5, (size / 70) * (1 + (beadZ < 0 ? 0.35 : -0.15)))
        const beadGlow = ctx.createRadialGradient(beadX, beadY, 0, beadX, beadY, beadR * 3.4)
        beadGlow.addColorStop(0, 'rgba(255,255,255,0.92)')
        beadGlow.addColorStop(0.3, rgbStr(col, 0.65))
        beadGlow.addColorStop(1, rgbStr(col, 0))
        ctx.fillStyle = beadGlow
        ctx.beginPath()
        ctx.arc(beadX, beadY, beadR * 3.4, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.restore()

      if (!reducedMotion && !lowPower && !document.hidden) {
        rafId = requestAnimationFrame(renderFrame)
      }
    }

    const onVisibility = () => {
      if (document.hidden) {
        if (rafId) {
          cancelAnimationFrame(rafId)
          rafId = 0
        }
      } else if (!reducedMotion && !lowPower && !disposed && !rafId) {
        lastTs = performance.now()
        rafId = requestAnimationFrame(renderFrame)
      }
    }
    document.addEventListener('visibilitychange', onVisibility)

    renderFrame(performance.now())

    return () => {
      disposed = true
      document.removeEventListener('visibilitychange', onVisibility)
      if (rafId) cancelAnimationFrame(rafId)
      if (localAudioCtx) {
        void localAudioCtx.close().catch(() => {})
      }
    }
  }, [state, stream, outputAnalyserRef, speechPulseRef, size, lowPower, modeRing])

  const handleMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    pointerRef.current.tx = ((e.clientX - rect.left) / rect.width - 0.5) * 2
    pointerRef.current.ty = ((e.clientY - rect.top) / rect.height - 0.5) * 2
  }

  const handleLeave = () => {
    pointerRef.current.tx = 0
    pointerRef.current.ty = 0
  }

  return (
    <canvas
      ref={canvasRef}
      style={{ width: size, height: size }}
      aria-label={`AEVRIT Neural Sphere: ${state}`}
      role={onClick ? 'button' : 'img'}
      tabIndex={onClick ? 0 : undefined}
      onPointerMove={handleMove}
      onPointerLeave={handleLeave}
      onClick={onClick}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                onClick()
              }
            }
          : undefined
      }
      className={`shrink-0 select-none ${onClick ? 'cursor-pointer transition-transform duration-200 hover:scale-[1.03]' : ''} ${className}`}
    />
  )
}
