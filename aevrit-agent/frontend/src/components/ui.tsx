import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode, type InputHTMLAttributes, type TextareaHTMLAttributes, type SelectHTMLAttributes } from 'react'
import { motion } from 'framer-motion'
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
        fill="var(--obs-canvas)"
        stroke="rgba(113, 223, 255, 0.28)"
        strokeWidth="1"
      />
      <polygon
        points="12,5 18.2,8.6 18.2,15.4 12,19 5.8,15.4 5.8,8.6"
        stroke="var(--obs-text)"
        strokeOpacity="0.85"
        strokeWidth="1.15"
      />
      <circle cx="12" cy="12" r="1.7" fill="var(--obs-cyan)" />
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
    <header className="mb-6 flex flex-col gap-3 border-b border-[var(--obs-line-subtle)] pb-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="font-display text-2xl font-medium tracking-tight text-[var(--obs-text)] sm:text-[26px]">
            {title}
          </h1>
          {meta}
        </div>
        {subtitle && (
          <p className="mt-1 max-w-3xl text-sm text-[var(--obs-text-secondary)] leading-relaxed">{subtitle}</p>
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
  padding = 'default',
}: {
  children: ReactNode
  className?: string
  elevated?: boolean
  padding?: 'none' | 'default' | 'sm'
}) {
  const paddingClass = padding === 'none' ? '' : padding === 'sm' ? 'p-3' : 'p-5'
  return (
    <section className={`${elevated ? 'aevrit-panel-elevated' : 'aevrit-panel'} ${paddingClass} ${className}`}>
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
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-[var(--obs-line-subtle)] pb-3">
      <div className="min-w-0">
        <h2 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--obs-text-secondary)]">
          {icon}
          <span className="truncate">{title}</span>
        </h2>
        {subtitle && <p className="mt-0.5 text-xs text-[var(--obs-text-muted)]">{subtitle}</p>}
      </div>
      {actions && <div className="flex max-w-full flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export type BadgeTone = 'ok' | 'warn' | 'danger' | 'accent' | 'cool' | 'neutral'

const TONE_CLASSES: Record<BadgeTone, string> = {
  ok: 'text-[var(--obs-ok)] border-[var(--obs-ok)]/30 bg-[var(--obs-ok-soft)]',
  warn: 'text-[var(--obs-warn)] border-[var(--obs-warn)]/30 bg-[var(--obs-warn-soft)]',
  danger: 'text-[var(--obs-critical)] border-[var(--obs-critical)]/30 bg-[var(--obs-critical-soft)]',
  accent: 'text-[var(--obs-cyan)] border-[var(--obs-cyan)]/30 bg-[var(--obs-cyan-soft)]',
  cool: 'text-[var(--obs-cool)] border-[var(--obs-cool)]/30 bg-[var(--obs-cool-soft)]',
  neutral: 'text-[var(--obs-text-muted)] border-[var(--obs-line)] bg-transparent',
}

const DOT_CLASSES: Record<BadgeTone, string> = {
  ok: 'bg-[var(--obs-ok)]',
  warn: 'bg-[var(--obs-warn)]',
  danger: 'bg-[var(--obs-critical)]',
  accent: 'bg-[var(--obs-cyan)]',
  cool: 'bg-[var(--obs-cool)]',
  neutral: 'bg-[var(--obs-text-muted)]',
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
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-tight ${TONE_CLASSES[tone]} ${className}`}
    >
      {dot && <span className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone]}`} aria-hidden="true" />}
      {children}
    </span>
  )
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'success' | 'outline'
type ButtonSize = 'xs' | 'sm' | 'md' | 'lg'

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    'bg-[var(--obs-cyan)] text-[var(--obs-text-inverse)] font-medium border border-[var(--obs-cyan)]/40 hover:bg-[var(--obs-cyan-active)] hover:border-[var(--obs-cyan-active)] disabled:bg-[var(--obs-interactive)] disabled:text-[var(--obs-text-muted)] disabled:border-[var(--obs-line)]',
  secondary:
    'bg-[var(--obs-elevated)] text-[var(--obs-text)] hover:bg-[var(--obs-hover)] border border-[var(--obs-line)] disabled:opacity-40',
  ghost:
    'bg-transparent text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)] hover:text-[var(--obs-text)] border border-transparent disabled:opacity-40',
  danger:
    'bg-[var(--obs-critical-soft)] text-[var(--obs-critical)] hover:bg-[var(--obs-critical)]/20 border border-[var(--obs-critical)]/30 disabled:opacity-40',
  success:
    'bg-[var(--obs-ok-soft)] text-[var(--obs-ok)] hover:bg-[var(--obs-ok)]/20 border border-[var(--obs-ok)]/30 disabled:opacity-40',
  outline:
    'bg-transparent text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)] hover:text-[var(--obs-text)] border border-[var(--obs-line)] disabled:opacity-40',
}

const BUTTON_SIZES: Record<ButtonSize, string> = {
  xs: 'px-2 py-1 text-[11px] gap-1',
  sm: 'px-2.5 py-1.5 text-xs gap-1.5',
  md: 'px-3.5 py-2 text-sm gap-2',
  lg: 'px-5 py-2.5 text-base gap-2.5',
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
      aria-busy={loading || undefined}
      className={`inline-flex items-center justify-center whitespace-nowrap rounded transition-colors duration-150 disabled:cursor-not-allowed cursor-pointer ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...rest}
    >
      {loading && <Loader2 size={size === 'xs' ? 10 : size === 'sm' ? 12 : size === 'md' ? 14 : 16} className="animate-spin shrink-0" />}
      {children}
    </button>
  )
}

export const inputClass =
  'w-full rounded bg-[var(--obs-canvas)] border border-[var(--obs-line)] px-3 py-2 text-sm text-[var(--obs-text)] placeholder:text-[var(--obs-text-muted)] outline-none transition-colors focus:border-[var(--obs-cyan-active)] focus:ring-1 focus:ring-[var(--obs-cyan-active)] disabled:opacity-50'

export function Input({
  className = '',
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { className?: string }) {
  return <input className={`${inputClass} ${className}`} {...props} />
}

export function Textarea({
  className = '',
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { className?: string }) {
  return <textarea className={`${inputClass} ${className}`} {...props} />
}

export function Select({
  className = '',
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { className?: string }) {
  return <select className={`${inputClass} ${className} appearance-none bg-[url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%236E7A8C' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E")] bg-no-repeat bg-right-3 bg-center pr-8`} {...props} />
}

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
    error: 'bg-[var(--obs-critical-soft)] border-[var(--obs-critical)]/30 text-[var(--obs-critical)]',
    success: 'bg-[var(--obs-ok-soft)] border-[var(--obs-ok)]/30 text-[var(--obs-ok)]',
    info: 'bg-[var(--obs-canvas-2)] border-[var(--obs-line)] text-[var(--obs-text-secondary)]',
    warn: 'bg-[var(--obs-warn-soft)] border-[var(--obs-warn)]/30 text-[var(--obs-warn)]',
  }[tone]

  const Icon = tone === 'error' ? AlertCircle : tone === 'success' ? CheckCircle2 : Info

  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-start justify-between gap-3 rounded border px-3.5 py-2.5 text-sm ${styles} ${className} animate-slide-up`}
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
          className="shrink-0 rounded p-0.5 opacity-70 hover:opacity-100 transition-opacity"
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
    <div className="flex flex-col items-center justify-center rounded border border-dashed border-[var(--obs-line)] bg-[var(--obs-canvas-2)]/60 px-6 py-9 text-center">
      {icon && <div className="mb-2.5 text-[var(--obs-text-muted)]">{icon}</div>}
      <p className="text-sm font-medium text-[var(--obs-text)]">{title}</p>
      {description && (
        <p className="mt-1 max-w-md text-xs text-[var(--obs-text-secondary)] leading-relaxed">{description}</p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2.5 py-10 text-sm text-[var(--obs-text-secondary)]">
      <Loader2 size={15} className="animate-spin text-[var(--obs-cyan)]" />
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
  const dialogRef = useRef<HTMLDivElement>(null)
  const cancelRef = useRef(onCancel)
  const titleId = useId()
  const descriptionId = useId()
  useEffect(() => { cancelRef.current = onCancel }, [onCancel])
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const controls = () => Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), select:not([disabled])') || [])
    controls()[0]?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); cancelRef.current() }
      if (e.key === 'Tab') {
        const items = controls()
        if (!items.length) { e.preventDefault(); return }
        const first = items[0], last = items[items.length - 1]
        if (e.shiftKey && (document.activeElement === first || !dialogRef.current?.contains(document.activeElement))) { e.preventDefault(); last.focus() }
        if (!e.shiftKey && (document.activeElement === last || !dialogRef.current?.contains(document.activeElement))) { e.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => { window.removeEventListener('keydown', onKey); previous?.focus() }
  }, [open])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      onClick={onCancel}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      ref={dialogRef}
    >
      <div
        className="w-full max-w-md rounded-lg border border-[var(--obs-line)] bg-[var(--obs-nav)] p-6 shadow-[var(--obs-shadow-xl)] animate-fade-in"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id={titleId} className="font-display text-base font-medium text-[var(--obs-text)]">
          {title}
        </h3>
        <p id={descriptionId} className="mt-2 text-sm text-[var(--obs-text-secondary)] leading-relaxed">{description}</p>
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

export function Tooltip({
  content,
  children,
  position = 'top',
}: {
  content: ReactNode
  children: ReactNode
  position?: 'top' | 'bottom' | 'left' | 'right'
}) {
  const [visible, setVisible] = useState(false)
  const triggerRef = useRef<HTMLDivElement>(null)
  const tooltipRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!visible || !triggerRef.current || !tooltipRef.current) return

    const trigger = triggerRef.current.getBoundingClientRect()
    const tooltip = tooltipRef.current.getBoundingClientRect()
    const gap = 8

    let top = 0, left = 0

    switch (position) {
      case 'top':
        top = trigger.top - tooltip.height - gap
        left = trigger.left + trigger.width / 2 - tooltip.width / 2
        break
      case 'bottom':
        top = trigger.bottom + gap
        left = trigger.left + trigger.width / 2 - tooltip.width / 2
        break
      case 'left':
        top = trigger.top + trigger.height / 2 - tooltip.height / 2
        left = trigger.left - tooltip.width - gap
        break
      case 'right':
        top = trigger.top + trigger.height / 2 - tooltip.height / 2
        left = trigger.right + gap
        break
    }

    tooltipRef.current.style.top = `${top}px`
    tooltipRef.current.style.left = `${left}px`
  }, [visible, position])

  return (
    <div className="relative inline-block" ref={triggerRef} onMouseEnter={() => setVisible(true)} onMouseLeave={() => setVisible(false)} onFocus={() => setVisible(true)} onBlur={() => setVisible(false)}>
      {children}
      {visible && (
        <div
          ref={tooltipRef}
          className="fixed z-[var(--obs-z-tooltip)] pointer-events-none rounded px-2.5 py-1.5 text-[11px] font-medium text-[var(--obs-text)] bg-[var(--obs-nav)] border border-[var(--obs-line)] shadow-[var(--obs-shadow-lg)] animate-fade-in whitespace-nowrap"
          style={{ top: 0, left: 0 }}
        >
          {content}
        </div>
      )}
    </div>
  )
}


export function Dropdown({
  trigger,
  items,
  align = 'right',
}: {
  trigger: ReactNode
  items: Array<{
    label: string
    onClick: () => void
    icon?: ReactNode
    disabled?: boolean
    danger?: boolean
    divider?: boolean
  }>
  align?: 'left' | 'right'
}) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handleClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [])

  return (
    <div className="relative inline-block" ref={ref}>
      <div onClick={() => setOpen(!open)}>{trigger}</div>
      {open && (
        <div
          className={`fixed z-[var(--obs-z-dropdown)] mt-1 min-w-[180px] rounded-lg border border-[var(--obs-line)] bg-[var(--obs-nav)] shadow-[var(--obs-shadow-lg)] animate-fade-in ${align === 'right' ? 'right-0' : 'left-0'}`}
          style={{ position: 'fixed' }}
        >
          {items.map((item, i) => (
            <div key={i}>
              {item.divider && <div className="my-1 border-t border-[var(--obs-line-subtle)]" />}
              {!item.divider && (
                <button
                  type="button"
                  onClick={() => { item.onClick(); setOpen(false) }}
                  disabled={item.disabled}
                  className={`w-full flex items-center gap-2 px-3 py-2 text-sm text-left transition-colors ${item.danger ? 'text-[var(--obs-critical)] hover:bg-[var(--obs-critical-soft)]' : 'text-[var(--obs-text-secondary)] hover:bg-[var(--obs-interactive)] hover:text-[var(--obs-text)]'} ${item.disabled ? 'opacity-40 cursor-not-allowed' : 'cursor-pointer'}`}
                >
                  {item.icon && <span className="shrink-0">{item.icon}</span>}
                  {item.label}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export function Tabs({
  tabs,
  activeTab,
  onChange,
  className = '',
  layoutIdPrefix,
}: {
  tabs: Array<{ id: string; label: string; icon?: ReactNode; count?: number }>
  activeTab: string
  onChange: (id: string) => void
  className?: string
  layoutIdPrefix?: string
}) {
  const autoId = useId()
  const pillId = `${layoutIdPrefix || autoId}-active-pill`
  return (
    <div className={`inline-flex max-w-full flex-wrap rounded-lg border border-[var(--obs-line)] bg-[var(--obs-canvas)]/70 p-1 ${className}`}>
      {tabs.map(({ id, label, icon, count }) => {
        const active = activeTab === id
        return (
          <button
            key={id}
            type="button"
            onClick={() => onChange(id)}
            aria-pressed={active}
            className={`relative inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${active ? 'text-[var(--obs-cyan-active)]' : 'text-[var(--obs-text-muted)] hover:text-[var(--obs-text)]'}`}
          >
            {active && (
              <motion.span
                layoutId={pillId}
                transition={{ type: 'spring', stiffness: 420, damping: 32 }}
                className="absolute inset-0 rounded-md border border-[var(--obs-cyan)]/25 bg-[var(--obs-interactive)] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                aria-hidden="true"
              />
            )}
            <span className="relative z-10 inline-flex items-center gap-1.5">
              {icon}
              {label}
              {count !== undefined && (
                <span className="rounded-full bg-[var(--obs-cyan)]/18 text-[var(--obs-cyan-active)] text-[10px] font-mono-tech px-1.5 py-0.5 tabular-nums">{count}</span>
              )}
            </span>
          </button>
        )
      })}
    </div>
  )
}

export function ProgressBar({
  value,
  max = 100,
  className = '',
  showLabel = false,
}: {
  value: number
  max?: number
  className?: string
  showLabel?: boolean
}) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100))
  return (
    <div className={`${className} w-full`}>
      <div className="h-[4px] w-full overflow-hidden rounded-full bg-[var(--obs-interactive)]">
        <div
          className="h-full bg-[var(--obs-cyan)] transition-all duration-300 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>
      {showLabel && <div className="mt-1 text-right text-xs font-mono-tech text-[var(--obs-text-muted)] tabular-nums">{Math.round(pct)}%</div>}
    </div>
  )
}

export function Avatar({
  src,
  alt,
  name,
  size = 'md',
}: {
  src?: string
  alt?: string
  name?: string | null
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl'
}) {
  const sizes = { xs: 20, sm: 28, md: 36, lg: 48, xl: 64 }
  const sizePx = sizes[size]

  if (src) {
    return <img src={src} alt={alt || name || 'Avatar'} className="rounded-full" width={sizePx} height={sizePx} />
  }

  const cleanName = (name || '')
    .replace(/<[^>]*>/g, ' ')
    .replace(/["'“”‘’()[\]]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  const initials = (cleanName
    .split(' ')
    .map((part) => part.replace(/[^a-zA-Z0-9]/g, '')[0] || '')
    .filter(Boolean)
    .join('')
    .toUpperCase()
    .slice(0, 2)) || '?'

  return (
    <div
      className="inline-flex items-center justify-center rounded-full bg-[var(--obs-cyan)]/15 text-[var(--obs-cyan)] font-medium font-display select-none"
      style={{ width: sizePx, height: sizePx, fontSize: size === 'xs' ? 7 : size === 'sm' ? 9 : size === 'md' ? 11 : size === 'lg' ? 14 : 18 }}
      aria-label={name ?? undefined}
    >
      {initials || '?'}
    </div>
  )
}

export function Divider({ className = '', children }: { className?: string; children?: ReactNode }) {
  return (
    <div className={`flex items-center gap-3 ${className}`}>
      <div className="flex-1 border-t border-[var(--obs-line-subtle)]" />
      {children && <span className="text-xs text-[var(--obs-text-muted)] shrink-0">{children}</span>}
      <div className="flex-1 border-t border-[var(--obs-line-subtle)]" />
    </div>
  )
}

export function Kbd({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <kbd className={`inline-flex items-center rounded border border-[var(--obs-line)] bg-[var(--obs-canvas)] px-1.5 py-0.5 font-mono-tech text-[10px] text-[var(--obs-text-muted)] ${className}`}>
      {children}
    </kbd>
  )
}

export function Separator({ vertical = false, className = '' }: { vertical?: boolean; className?: string }) {
  return <div className={`${vertical ? 'w-px h-full' : 'h-px w-full'} bg-[var(--obs-line-subtle)] ${className}`} />
}

export function Card({
  children,
  className = '',
  hover = false,
  elevated = false,
}: {
  children: ReactNode
  className?: string
  hover?: boolean
  elevated?: boolean
}) {
  return (
    <div
      className={`
        rounded-lg border ${elevated ? 'border-[var(--obs-line)] bg-[var(--obs-elevated)]' : 'border-[var(--obs-line-subtle)] bg-[var(--obs-canvas-2)]'}
        ${hover ? 'transition-all duration-200 hover:border-[var(--obs-line)] hover:shadow-[var(--obs-shadow-md)]' : ''}
        ${className}
      `}
    >
      {children}
    </div>
  )
}

export function Skeleton({ className = '', variant = 'text', width, height }: { className?: string; variant?: 'text' | 'circular' | 'rectangular'; width?: string | number; height?: string | number }) {
  const base = 'animate-pulse bg-gradient-to-r from-[var(--obs-interactive)] via-[var(--obs-hover)] to-[var(--obs-interactive)] bg-[length:200%_100%]'
  const variants = {
    text: 'rounded h-3',
    circular: 'rounded-full',
    rectangular: 'rounded-lg',
  }
  return (
    <div
      className={`${base} ${variants[variant]} ${className}`}
      style={{ width, height, backgroundSize: '200% 100%' }}
    />
  )
}