import { motion, type HTMLMotionProps } from 'framer-motion'
import { Loader2 } from 'lucide-react'
import { type ReactNode } from 'react'

/** Tactile primary CTA button with subtle tap physics and specular hover sheen. */
export function ShimmerButton({
  children,
  loading = false,
  disabled = false,
  tone = 'cyan',
  size = 'sm',
  className = '',
  type = 'button',
  ...rest
}: {
  children: ReactNode
  loading?: boolean
  disabled?: boolean
  tone?: 'cyan' | 'ok' | 'warn' | 'danger'
  size?: 'xs' | 'sm' | 'md'
  className?: string
  type?: 'button' | 'submit' | 'reset'
} & Omit<HTMLMotionProps<'button'>, 'children' | 'disabled' | 'type'>) {
  const toneClass = {
    cyan: 'bg-gradient-to-r from-[#38BDF8] to-[#6366F1] text-[#04070D] border border-[#7DD3FC]/35 shadow-[0_0_22px_-6px_rgba(56,189,248,0.55)]',
    ok: 'bg-[#10B981] text-[#04070D] border border-[#34D399]/40 shadow-[0_0_22px_-6px_rgba(16,185,129,0.5)]',
    warn: 'bg-[#F59E0B] text-[#04070D] border border-[#FCD34D]/40 shadow-[0_0_22px_-6px_rgba(245,158,11,0.5)]',
    danger: 'bg-[#F43F5E] text-white border border-[#FB7185]/40 shadow-[0_0_22px_-6px_rgba(244,63,94,0.5)]',
  }[tone]

  const sizeClass = {
    xs: 'px-2.5 py-1 text-[11px] gap-1.5',
    sm: 'px-3 py-1.5 text-xs gap-1.5',
    md: 'px-4 py-2 text-sm gap-2',
  }[size]

  return (
    <motion.button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      whileTap={disabled || loading ? undefined : { scale: 0.97 }}
      transition={{ duration: 0.12 }}
      className={`obs-shimmer-btn inline-flex items-center justify-center whitespace-nowrap rounded-md font-semibold cursor-pointer disabled:cursor-not-allowed disabled:opacity-45 ${toneClass} ${sizeClass} ${className}`}
      {...rest}
    >
      {loading && <Loader2 size={size === 'xs' ? 11 : size === 'sm' ? 13 : 15} className="animate-spin shrink-0" />}
      {children}
    </motion.button>
  )
}
