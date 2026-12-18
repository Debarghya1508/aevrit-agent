import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

export type CoreState =
  | 'standby'
  | 'processing'
  | 'tool_execution'
  | 'awaiting_approval'
  | 'completed'
  | 'error'
  | 'offline'

export type DensityMode = 'comfortable' | 'compact'

interface UIContextValue {
  sidebarCollapsed: boolean
  setSidebarCollapsed: (v: boolean) => void
  toggleSidebar: () => void
  density: DensityMode
  setDensity: (d: DensityMode) => void
  focusMode: boolean
  setFocusMode: (v: boolean) => void
  lowPowerCore: boolean
  setLowPowerCore: (v: boolean) => void
  coreState: CoreState
  coreDetail: string | null
  setCoreStatus: (state: CoreState, detail?: string | null) => void
  paletteOpen: boolean
  setPaletteOpen: (v: boolean) => void
}

const UIContext = createContext<UIContextValue | null>(null)

function readBool(key: string, fallback: boolean): boolean {
  try {
    const v = localStorage.getItem(key)
    return v === null ? fallback : v === 'true'
  } catch {
    return fallback
  }
}

export function UIProvider({ children }: { children: ReactNode }) {
  const [sidebarCollapsed, setSidebarCollapsedState] = useState(() =>
    readBool('aevrit.sidebarCollapsed', false)
  )
  const [density, setDensityState] = useState<DensityMode>(() => {
    try {
      return localStorage.getItem('aevrit.density') === 'compact' ? 'compact' : 'comfortable'
    } catch {
      return 'comfortable'
    }
  })
  const [focusMode, setFocusModeState] = useState(() => readBool('aevrit.focusMode', false))
  const [lowPowerCore, setLowPowerCoreState] = useState(() =>
    readBool('aevrit.lowPowerCore', false)
  )
  const [coreState, setCoreState] = useState<CoreState>('standby')
  const [coreDetail, setCoreDetail] = useState<string | null>(null)
  const [paletteOpen, setPaletteOpen] = useState(false)

  const setSidebarCollapsed = useCallback((v: boolean) => {
    setSidebarCollapsedState(v)
    try {
      localStorage.setItem('aevrit.sidebarCollapsed', String(v))
    } catch {
      /* ignore */
    }
  }, [])

  const toggleSidebar = useCallback(() => {
    setSidebarCollapsed(!sidebarCollapsed)
  }, [sidebarCollapsed, setSidebarCollapsed])

  const setDensity = useCallback((d: DensityMode) => {
    setDensityState(d)
    try {
      localStorage.setItem('aevrit.density', d)
    } catch {
      /* ignore */
    }
  }, [])

  const setFocusMode = useCallback((v: boolean) => {
    setFocusModeState(v)
    try {
      localStorage.setItem('aevrit.focusMode', String(v))
    } catch {
      /* ignore */
    }
  }, [])

  const setLowPowerCore = useCallback((v: boolean) => {
    setLowPowerCoreState(v)
    try {
      localStorage.setItem('aevrit.lowPowerCore', String(v))
    } catch {
      /* ignore */
    }
  }, [])

  const setCoreStatus = useCallback((state: CoreState, detail?: string | null) => {
    setCoreState(state)
    setCoreDetail(detail ?? null)
  }, [])

  // Global Ctrl+K / Cmd+K listener
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((prev) => !prev)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <UIContext.Provider
      value={{
        sidebarCollapsed,
        setSidebarCollapsed,
        toggleSidebar,
        density,
        setDensity,
        focusMode,
        setFocusMode,
        lowPowerCore,
        setLowPowerCore,
        coreState,
        coreDetail,
        setCoreStatus,
        paletteOpen,
        setPaletteOpen,
      }}
    >
      {children}
    </UIContext.Provider>
  )
}

export function useUI() {
  const ctx = useContext(UIContext)
  if (!ctx) throw new Error('useUI must be used inside UIProvider')
  return ctx
}
