import { motion, useReducedMotion } from 'framer-motion'

/** Animated SVG circular arc gauge (0-100) for job fit & arXiv relevance scores. */
export function RadialScoreGauge({
  score,
  size = 46,
  strokeWidth = 4,
  label,
  className = '',
}: {
  score: number
  size?: number
  strokeWidth?: number
  label?: string
  className?: string
}) {
  const prefersReduced = useReducedMotion()
  const clamped = Math.max(0, Math.min(100, Math.round(score)))
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const dashOffset = circumference - (clamped / 100) * circumference

  const strokeColor =
    clamped >= 80
      ? 'var(--obs-ok)'
      : clamped >= 65
        ? 'var(--obs-cyan)'
        : clamped >= 45
          ? 'var(--obs-warn)'
          : 'var(--obs-critical)'

  const glowFilter =
    clamped >= 80
      ? 'drop-shadow(0 0 6px rgba(16, 185, 129, 0.45))'
      : clamped >= 65
        ? 'drop-shadow(0 0 6px rgba(56, 189, 248, 0.42))'
        : undefined

  return (
    <div
      className={`relative inline-flex items-center justify-center shrink-0 select-none ${className}`}
      style={{ width: size, height: size }}
      aria-label={label ? `${label}: ${clamped} out of 100` : `Score ${clamped} out of 100`}
      title={label ? `${label}: ${clamped}/100` : `${clamped}/100`}
    >
      <svg width={size} height={size} className="-rotate-90" aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="rgba(255, 255, 255, 0.09)"
          strokeWidth={strokeWidth}
        />
        <motion.circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          initial={prefersReduced ? { strokeDashoffset: dashOffset } : { strokeDashoffset: circumference }}
          animate={{ strokeDashoffset: dashOffset }}
          transition={{ duration: prefersReduced ? 0 : 0.7, ease: [0.22, 1, 0.36, 1] }}
          style={{ filter: glowFilter }}
        />
      </svg>
      <span
        className="absolute font-mono-tech font-semibold tabular-nums text-[var(--obs-text)]"
        style={{ fontSize: Math.max(10, Math.round(size * 0.27)) }}
      >
        {clamped}
      </span>
    </div>
  )
}
