import { useEffect, useRef, useState } from 'react'
import { animate, useReducedMotion } from 'framer-motion'

/** Spring-interpolated numeric readout with tabular-nums to prevent jitter. */
export function AnimatedNumber({
  value,
  decimals = 0,
  prefix = '',
  suffix = '',
  className = '',
}: {
  value: number
  decimals?: number
  prefix?: string
  suffix?: string
  className?: string
}) {
  const prefersReduced = useReducedMotion()
  const prevRef = useRef<number>(value)
  const [display, setDisplay] = useState<number>(value)

  useEffect(() => {
    if (prefersReduced) {
      prevRef.current = value
      setDisplay(value)
      return
    }
    const controls = animate(prevRef.current, value, {
      duration: 0.55,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (latest) => setDisplay(latest),
      onComplete: () => {
        prevRef.current = value
      },
    })
    return () => controls.stop()
  }, [value, prefersReduced])

  const formatted = decimals > 0 ? display.toFixed(decimals) : Math.round(display).toLocaleString()

  return (
    <span className={`tabular-nums ${className}`}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  )
}
