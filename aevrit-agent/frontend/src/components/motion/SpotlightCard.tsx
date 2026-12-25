import { type HTMLMotionProps, motion } from 'framer-motion'
import { type MouseEvent, type ReactNode } from 'react'

/** Glassmorphic panel with zero-rerender mouse-tracking radial spotlight glow. */
export function SpotlightCard({
  children,
  className = '',
  elevated = false,
  padding = 'default',
  glowTone,
  onClick,
  ...rest
}: {
  children: ReactNode
  className?: string
  elevated?: boolean
  padding?: 'none' | 'sm' | 'default'
  glowTone?: 'cyan' | 'ok' | 'warn' | 'critical'
  onClick?: () => void
} & Omit<HTMLMotionProps<'div'>, 'onClick'>) {
  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    e.currentTarget.style.setProperty('--mouse-x', `${e.clientX - rect.left}px`)
    e.currentTarget.style.setProperty('--mouse-y', `${e.clientY - rect.top}px`)
  }

  const paddingClass = padding === 'none' ? '' : padding === 'sm' ? 'p-3.5' : 'p-5'
  const glowClass =
    glowTone === 'cyan'
      ? 'aevrit-panel-glow'
      : glowTone === 'ok'
        ? 'aevrit-panel-ok'
        : glowTone === 'warn'
          ? 'aevrit-panel-warn'
          : glowTone === 'critical'
            ? 'aevrit-panel-critical'
            : ''

  return (
    <motion.div
      onMouseMove={handleMouseMove}
      onClick={onClick}
      whileHover={onClick ? { y: -2, scale: 1.006 } : undefined}
      transition={{ type: 'spring', stiffness: 420, damping: 32 }}
      className={`obs-spotlight ${elevated ? 'aevrit-panel-elevated' : 'aevrit-panel'} ${glowClass} ${paddingClass} ${onClick ? 'cursor-pointer' : ''} ${className}`}
      {...rest}
    >
      {children}
    </motion.div>
  )
}
