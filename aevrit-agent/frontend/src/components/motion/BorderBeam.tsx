import { type ReactNode } from 'react'

/** Rotating conic-gradient 1px border beam for flagship cards & active voice stage. */
export function BorderBeam({
  children,
  active = true,
  tone = 'cyan',
  className = '',
  innerClassName = '',
}: {
  children: ReactNode
  active?: boolean
  tone?: 'cyan' | 'emerald' | 'indigo' | 'amber' | 'crimson'
  className?: string
  innerClassName?: string
}) {
  const toneClass =
    tone === 'emerald'
      ? 'obs-border-beam-emerald'
      : tone === 'indigo'
        ? 'obs-border-beam-indigo'
        : tone === 'amber'
          ? 'obs-border-beam-amber'
          : tone === 'crimson'
            ? 'obs-border-beam-crimson'
            : 'obs-border-beam-cyan'

  return (
    <div
      className={`obs-border-beam ${active ? 'obs-border-beam-active' : ''} ${toneClass} ${className}`}
    >
      <div className={`obs-border-beam-inner rounded-[inherit] ${innerClassName}`}>{children}</div>
    </div>
  )
}
