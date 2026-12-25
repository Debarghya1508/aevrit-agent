import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { AlertCircle, CheckCircle2, Info, ShieldAlert, X } from 'lucide-react'

export type ToastTone = 'info' | 'success' | 'warn' | 'error'

export interface ToastItem {
  id: string
  title: string
  description?: string
  tone: ToastTone
  durationMs: number
}

interface ToastContextValue {
  pushToast: (opts: { title: string; description?: string; tone?: ToastTone; durationMs?: number }) => void
  dismissToast: (id: string) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const pushToast = useCallback(
    ({
      title,
      description,
      tone = 'info',
      durationMs = 4200,
    }: {
      title: string
      description?: string
      tone?: ToastTone
      durationMs?: number
    }) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      setToasts((prev) => [...prev.slice(-3), { id, title, description, tone, durationMs }])
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id))
      }, durationMs)
    },
    []
  )

  return (
    <ToastContext.Provider value={{ pushToast, dismissToast }}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed right-4 top-16 z-[var(--obs-z-toast)] flex w-[min(92vw,360px)] flex-col gap-2"
      >
        <AnimatePresence initial={false}>
          {toasts.map((t) => {
            const Icon =
              t.tone === 'success'
                ? CheckCircle2
                : t.tone === 'warn'
                  ? ShieldAlert
                  : t.tone === 'error'
                    ? AlertCircle
                    : Info
            const accent = {
              success: 'border-[#10B981]/35 text-[#34D399]',
              warn: 'border-[#F59E0B]/40 text-[#FCD34D]',
              error: 'border-[#F43F5E]/40 text-[#FB7185]',
              info: 'border-[#38BDF8]/35 text-[#7DD3FC]',
            }[t.tone]
            const barColor = {
              success: 'bg-[#10B981]',
              warn: 'bg-[#F59E0B]',
              error: 'bg-[#F43F5E]',
              info: 'bg-[#38BDF8]',
            }[t.tone]

            return (
              <motion.div
                key={t.id}
                layout
                initial={{ opacity: 0, x: 28, scale: 0.96 }}
                animate={{ opacity: 1, x: 0, scale: 1 }}
                exit={{ opacity: 0, x: 28, scale: 0.96 }}
                transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                className={`pointer-events-auto relative overflow-hidden rounded-lg border obs-glass-modal px-3.5 py-2.5 ${accent}`}
              >
                <div className="flex items-start gap-2.5">
                  <Icon size={15} className="mt-0.5 shrink-0" />
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-[var(--obs-text)]">{t.title}</div>
                    {t.description && (
                      <div className="mt-0.5 text-[11px] leading-snug text-[var(--obs-text-secondary)] break-words">
                        {t.description}
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => dismissToast(t.id)}
                    aria-label="Dismiss notification"
                    className="shrink-0 rounded p-0.5 text-[var(--obs-text-muted)] hover:text-[var(--obs-text)] cursor-pointer"
                  >
                    <X size={13} />
                  </button>
                </div>
                <motion.div
                  initial={{ scaleX: 1 }}
                  animate={{ scaleX: 0 }}
                  transition={{ duration: t.durationMs / 1000, ease: 'linear' }}
                  style={{ transformOrigin: 'left center' }}
                  className={`absolute bottom-0 left-0 h-[2px] w-full opacity-75 ${barColor}`}
                />
              </motion.div>
            )
          })}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const ctx = useContext(ToastContext)
  if (!ctx) {
    return {
      pushToast: () => {},
      dismissToast: () => {},
    }
  }
  return ctx
}
