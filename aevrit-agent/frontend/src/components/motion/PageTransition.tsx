import { motion, AnimatePresence } from 'framer-motion'
import { type ReactNode } from 'react'

const EASE_OBS: [number, number, number, number] = [0.22, 1, 0.36, 1]

/** Smooth route cross-fade + micro-slide transition (GPU-only transform + opacity). */
export function PageTransition({
  routeKey,
  children,
  className = '',
}: {
  routeKey: string
  children: ReactNode
  className?: string
}) {
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.div
        key={routeKey}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -4 }}
        transition={{ duration: 0.21, ease: EASE_OBS }}
        className={className}
      >
        {children}
      </motion.div>
    </AnimatePresence>
  )
}

/** Staggered entrance grid for KPI tiles and card collections. */
export function StaggerGrid({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={{
        hidden: {},
        visible: { transition: { staggerChildren: 0.04 } },
      }}
      className={className}
    >
      {children}
    </motion.div>
  )
}

export function StaggerItem({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <motion.div
      variants={{
        hidden: { opacity: 0, y: 10 },
        visible: { opacity: 1, y: 0, transition: { duration: 0.26, ease: EASE_OBS } },
      }}
      className={className}
    >
      {children}
    </motion.div>
  )
}
