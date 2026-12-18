import { useEffect, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Info, Loader2, X } from 'lucide-react'

/** Compact original geometric mark for AEVRIT. */
export function AevritMark({ size = 22 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect
        x="1"
        y="1"
        width="22"
        height="22"
        rx="4"
        fill="#050609"
        stroke="rgba(113, 223, 255, 0.28)"
        strokeWidth="1"
      />
      <polygon
        points="12,5 18.2,8.6 18.2,15.4 12,19 5.8,15.4 5.8,8.6"
        stroke="#F0F4F8"
        strokeOpacity="0.85"
        strokeWidth="1.15"
      />
      <circle cx="12" cy="12" r="1.7" fill="#71DFFF" />
    </svg>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
  meta,
}: {
  title: string
  subtitle?: string
  actions?: ReactNode
  meta?: ReactNode
}) {
  return (
    <header className="mb-6 flex flex-col gap-3 border-b border-slate-200/8 pb-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="font-display text-2xl font-medium tracking-tight text-slate-100 sm:text-[26px]">
            {title}
          </h1>
          {meta}
        </div>
        {subtitle && (
          <p className="mt-1 max-w-3xl text-sm text-[#A0AAB8] leading-relaxed">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </header>
  )
}

export function Panel({
  children,
  className = '',
  elevated = false,
}: {
  children: ReactNode
  className?: string
  elevated?: boolean
}) {
  return (
    <section className={`${elevated ? 'aevrit-panel-elevated' : 'aevrit-panel'} ${className}`}>
      {children}
    </section>
  )
}

export function PanelHeader({
  title,
  subtitle,
  icon,
  actions,
}: {
  title: string
  subtitle?: string
  icon?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-slate-200/8 px-4 py-3">
      <div className="min-w-0">
        <h2 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-200">
          {icon}
          <span className="truncate">{title}</span>
        </h2>
        {subtitle && <p className="mt-0.5 text-xs text-[#A0AAB8]">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </div>
  )
}

export type BadgeTone = 'ok' | 'warn' | 'danger' | 'accent' | 'indigo' | 'neutral'

const TONE_CLASSES: Record<BadgeTone, string> = {
  ok: 'text-[#54D6A0] border-[#54D6A0]/25 bg-[#54D6A0]/5',
  warn: 'text-[#F2BC68] border-[#F2BC68]/25 bg-[#F2BC68]/5',
  danger: 'text-[#FF646E] border-[#FF646E]/25 bg-[#FF646E]/5',
  accent: 'text-[#71DFFF] border-[#71DFFF]/25 bg-[#71DFFF]/5',
  indigo: 'text-[#9CB8FF] border-[#9CB8FF]/25 bg-[#9CB8FF]/5',
  neutral: 'text-[#A0AAB8] border-slate-200/12 bg-transparent',
}

const DOT_CLASSES: Record<BadgeTone, string> = {
  ok: 'bg-[#54D6A0]',
  warn: 'bg-[#F2BC68]',
  danger: 'bg-[#FF646E]',
  accent: 'bg-[#71DFFF]',
  indigo: 'bg-[#9CB8FF]',
  neutral: 'bg-[#647182]',
}

export function StatusBadge({
  tone = 'neutral',
  dot = false,
  children,
  className = '',
}: {
  tone?: BadgeTone
  dot?: boolean
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium leading-tight ${TONE_CLASSES[tone]} ${className}`}
    >
      {dot && <span className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone]}`} aria-hidden="true" />}
      {children}
    </span>
  )
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'success'
type ButtonSize = 'sm' | 'md'

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    'bg-[#71DFFF] text-[#050609] font-medium hover:bg-[#00BFFF] border border-[#71DFFF]/40 disabled:bg-[#151D27] disabled:text-[#647182] disabled:border-slate-200/10',
  secondary:
    'bg-[#10151D] text-[#F0F4F8] hover:bg-[#151D27] border border-slate-200/12 disabled:opacity-40',
  ghost:
    'bg-transparent text-[#A0AAB8] hover:bg-[#10151D] hover:text-[#F0F4F8] border border-transparent disabled:opacity-40',
  danger:
    'bg-[#FF646E]/10 text-[#FF646E] hover:bg-[#FF646E]/20 border border-[#FF646E]/25 disabled:opacity-40',
  success:
    'bg-[#54D6A0]/10 text-[#54D6A0] hover:bg-[#54D6A0]/20 border border-[#54D6A0]/25 disabled:opacity-40',
}

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: 'px-2.5 py-1.5 text-xs gap-1.5',
  md: 'px-3.5 py-2 text-sm gap-2',
}

export function Button({
  variant = 'secondary',
  size = 'md',
  loading = false,
  disabled,
  className = '',
  children,
  type = 'button',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center whitespace-nowrap rounded transition-colors duration-150 disabled:cursor-not-allowed cursor-pointer ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...rest}
    >
      {loading && <Loader2 size={size === 'sm' ? 12 : 14} className="animate-spin shrink-0" />}
      {children}
    </button>
  )
}

export const inputClass =
  'w-full rounded bg-[#050609] border border-slate-200/12 px-3 py-2 text-sm text-[#F0F4F8] placeholder:text-[#647182] outline-none transition-colors focus:border-[#00BFFF] disabled:opacity-50'

export function Banner({
  tone,
  children,
  onDismiss,
  className = '',
}: {
  tone: 'error' | 'success' | 'info' | 'warn'
  children: ReactNode
  onDismiss?: () => void
  className?: string
}) {
  const styles = {
    error: 'bg-[#FF646E]/8 border-[#FF646E]/25 text-[#FF646E]',
    success: 'bg-[#54D6A0]/8 border-[#54D6A0]/25 text-[#54D6A0]',
    info: 'bg-[#080B10] border-slate-200/12 text-[#A0AAB8]',
    warn: 'bg-[#F2BC68]/8 border-[#F2BC68]/25 text-[#F2BC68]',
  }[tone]

  const Icon = tone === 'error' ? AlertCircle : tone === 'success' ? CheckCircle2 : Info

  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-start justify-between gap-3 rounded border px-3.5 py-2.5 text-sm ${styles} ${className}`}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <Icon size={15} className="mt-0.5 shrink-0" />
        <div className="min-w-0 break-words">{children}</div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss message"
          className="shrink-0 rounded p-0.5 opacity-70 hover:opacity-100"
        >
          <X size={14} />
        </button>
      )}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded border border-dashed border-slate-200/12 bg-[#080B10]/60 px-6 py-9 text-center">
      {icon && <div className="mb-2.5 text-[#647182]">{icon}</div>}
      <p className="text-sm font-medium text-[#F0F4F8]">{title}</p>
      {description && (
        <p className="mt-1 max-w-md text-xs text-[#A0AAB8] leading-relaxed">{description}</p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2.5 py-10 text-sm text-[#A0AAB8]">
      <Loader2 size={15} className="animate-spin text-[#71DFFF]" />
      <span>{label}</span>
    </div>
  )
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  variant = 'danger',
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  description: string
  confirmLabel?: string
  cancelLabel?: string
  variant?: 'danger' | 'primary'
  onConfirm: () => void
  onCancel: () => void
}) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onCancel])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      onClick={onCancel}
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
    >
      <div
        className="w-full max-w-md rounded-md border border-slate-200/15 bg-[#090D13] p-6 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id="confirm-dialog-title" className="font-display text-base font-medium text-[#F0F4F8]">
          {title}
        </h3>
        <p className="mt-2 text-sm text-[#A0AAB8] leading-relaxed">{description}</p>
        <div className="mt-5 flex items-center justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button variant={variant} size="sm" onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  )
}
