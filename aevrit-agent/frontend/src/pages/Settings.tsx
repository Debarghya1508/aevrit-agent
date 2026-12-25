/** Settings — user preferences, ranking weights, integrations & local data export. */
import { useCallback, useEffect, useState } from 'react'
import {
  api,
  getSandboxStatus,
  getSkillEvolutionMetrics,
  proposeSkillEvolution,
  stageSkillEvolutionRollback,
  type GmailStatus,
  type RuntimeConfigData,
  type SandboxStatusData,
  type SkillEvolutionMetricsResponse,
  type UserProfileYamlData,
} from '../lib/api'
import { motion } from 'framer-motion'
import { AnimatedNumber } from '../components/motion'
import {
  Banner,
  Button,
  LoadingState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  Input,
} from '../components/ui'
import {
  Briefcase,
  Database,
  Download,
  Globe,
  MapPin,
  RotateCcw,
  Save,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react'

interface Preference {
  key: string
  value: string | string[]
  approved: boolean
  learned_from?: string
}

interface CalendarStatus {
  connected: boolean
  account_email?: string
  writes_enabled?: boolean
}

export default function Settings() {
  const [preferences, setPreferences] = useState<Record<string, Preference>>({})
  const [locations, setLocations] = useState('')
  const [interests, setInterests] = useState('')
  const [weights, setWeights] = useState<Record<string, number> | null>(null)
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [calendar, setCalendar] = useState<CalendarStatus | null>(null)
  const [runtimeCfg, setRuntimeCfg] = useState<RuntimeConfigData | null>(null)
  const [rtEmailCap, setRtEmailCap] = useState(10)
  const [rtJobCap, setRtJobCap] = useState(15)
  const [rtCooldownDays, setRtCooldownDays] = useState(30)
  const [rtFollowupDays, setRtFollowupDays] = useState(10)
  const [profileYaml, setProfileYaml] = useState('')
  const [profilePath, setProfilePath] = useState('data/user_profile.yaml')
  const [savingProfile, setSavingProfile] = useState(false)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const [prefRes, wRes, gmRes, calRes, rtRes, profRes] = await Promise.allSettled([
        api.get<{ preferences: Record<string, { value: string; learned_from?: string }> }>(
          '/preferences'
        ),
        api.get<{ weights: Record<string, number> }>('/career/ranking/weights'),
        api.get<GmailStatus>('/gmail/auth/status'),
        api.get<CalendarStatus>('/calendar/auth/status'),
        api.get<RuntimeConfigData>('/config/runtime'),
        api.get<UserProfileYamlData>('/profile'),
      ])

      if (prefRes.status === 'fulfilled') {
        const mapped = Object.entries(prefRes.value.preferences || {}).reduce(
          (acc, [k, v]) => ({
            ...acc,
            [k]: { key: k, value: v.value, approved: true, learned_from: v.learned_from },
          }),
          {} as Record<string, Preference>
        )
        setPreferences(mapped)
        setLocations(String(mapped['career_pref_locations']?.value || ''))
        setInterests(String(mapped['career_pref_interest_areas']?.value || ''))
      }
      if (wRes.status === 'fulfilled') setWeights(wRes.value.weights)
      if (gmRes.status === 'fulfilled') setGmail(gmRes.value)
      if (calRes.status === 'fulfilled') setCalendar(calRes.value)
      if (rtRes.status === 'fulfilled') {
        setRuntimeCfg(rtRes.value)
        setRtEmailCap(rtRes.value.daily_email_cap)
        setRtJobCap(rtRes.value.daily_job_app_cap)
        setRtCooldownDays(rtRes.value.professor_cooldown_days)
        setRtFollowupDays(rtRes.value.followup_delay_days)
      }
      if (profRes.status === 'fulfilled') {
        setProfileYaml(profRes.value.content || '')
        setProfilePath(profRes.value.path || 'data/user_profile.yaml')
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const savePreference = async (key: string, value: string) => {
    setSaving(true)
    setErr(null)
    setSuccess(null)
    try {
      await api.post('/preferences', { key, value, approved: true })
      setPreferences((prev) => ({
        ...prev,
        [key]: { key, value, approved: true },
      }))
      setSuccess(`Saved preference "${key}".`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setSaving(false)
    }
  }

  const saveRuntimeConfig = async (patch: Partial<RuntimeConfigData>) => {
    setSaving(true)
    setErr(null)
    setSuccess(null)
    try {
      const updated = await api.patch<RuntimeConfigData>('/config/runtime', patch)
      setRuntimeCfg(updated)
      setRtEmailCap(updated.daily_email_cap)
      setRtJobCap(updated.daily_job_app_cap)
      setRtCooldownDays(updated.professor_cooldown_days)
      setRtFollowupDays(updated.followup_delay_days)
      setSuccess('Runtime safety configuration saved to SQLite (persists across restarts).')
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setSaving(false)
    }
  }

  const saveProfileYaml = async () => {
    setSavingProfile(true)
    setErr(null)
    setSuccess(null)
    try {
      await api.put('/profile', { content: profileYaml })
      setSuccess(`Saved profile YAML to ${profilePath}.`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setSavingProfile(false)
    }
  }

  const downloadJson = async (endpoint: string, filename: string) => {
    setErr(null)
    try {
      const data = await api.get<Record<string, unknown>>(endpoint)
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      a.click()
      URL.revokeObjectURL(url)
      setSuccess(`Exported ${filename}.`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const [diag, setDiag] = useState<Record<string, unknown> | null>(null)
  const [backingUp, setBackingUp] = useState(false)
  const [backupRes, setBackupRes] = useState<Record<string, unknown> | null>(null)
  const [sandboxStatus, setSandboxStatus] = useState<SandboxStatusData | null>(null)
  const [skillMetrics, setSkillMetrics] = useState<SkillEvolutionMetricsResponse | null>(null)
  const [evolvingSkill, setEvolvingSkill] = useState<string | null>(null)

  useEffect(() => {
    void getSandboxStatus().then(setSandboxStatus).catch(() => setSandboxStatus(null))
    void getSkillEvolutionMetrics().then(setSkillMetrics).catch(() => setSkillMetrics(null))
  }, [])

  const loadDiag = () => {
    fetch('/api/diagnostics/summary')
      .then((r) => r.json())
      .then((d) => setDiag(d))
      .catch(() => setDiag(null))
  }

  return (
    <div className="space-y-6 animate-slide-up">
      <PageHeader
        title="Settings"
        subtitle="Manage preferences, career ranking weights, privacy status, and local data exports."
      />

      {runtimeCfg && (
        <Banner tone={runtimeCfg.dry_run ? 'success' : 'warn'}>
          <strong>{runtimeCfg.dry_run ? 'DRY_RUN SAFETY MODE ACTIVE:' : 'LIVE EXECUTION MODE ACTIVE:'}</strong>{' '}
          {runtimeCfg.dry_run
            ? 'All external emails and job applications are simulated without dispatching or clicking final submit.'
            : 'Approved actions will dispatch real external side effects under the hard cryptographic gate.'}
        </Banner>
      )}

      {err && (
        <Banner tone="error" onDismiss={() => setErr(null)}>
          {err}
        </Banner>
      )}
      {success && (
        <Banner tone="success" onDismiss={() => setSuccess(null)}>
          {success}
        </Banner>
      )}

      {loading && Object.keys(preferences).length === 0 ? (
        <LoadingState label="Loading settings…" />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* Runtime Safety & Rate Limits */}
          <Panel className="lg:col-span-2">
            <PanelHeader
              title="Runtime Safety & Rate Limits"
              subtitle="Persisted in SQLite runtime_config table — overrides survive server restarts."
              icon={<ShieldCheck size={15} className="text-[var(--obs-cyan)]" />}
              actions={
                runtimeCfg ? (
                  <StatusBadge tone={runtimeCfg.hmac_key_configured ? 'ok' : 'warn'}>
                    {runtimeCfg.hmac_key_configured ? 'HMAC Key Configured' : 'HMAC Key Missing (Live Blocked)'}
                  </StatusBadge>
                ) : null
              }
            />
            <div className="space-y-4 p-5">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div>
                  <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Daily Email Cap</label>
                  <Input
                    type="number"
                    min={1}
                    max={1000}
                    value={rtEmailCap}
                    onChange={(e) => setRtEmailCap(Number(e.target.value))}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Daily Job App Cap</label>
                  <Input
                    type="number"
                    min={1}
                    max={1000}
                    value={rtJobCap}
                    onChange={(e) => setRtJobCap(Number(e.target.value))}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Professor Cooldown (days)</label>
                  <Input
                    type="number"
                    min={1}
                    max={1000}
                    value={rtCooldownDays}
                    onChange={(e) => setRtCooldownDays(Number(e.target.value))}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-[var(--obs-text-muted)]">Follow-up Delay (days)</label>
                  <Input
                    type="number"
                    min={1}
                    max={1000}
                    value={rtFollowupDays}
                    onChange={(e) => setRtFollowupDays(Number(e.target.value))}
                  />
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  size="sm"
                  loading={saving}
                  onClick={() =>
                    void saveRuntimeConfig({
                      daily_email_cap: rtEmailCap,
                      daily_job_app_cap: rtJobCap,
                      professor_cooldown_days: rtCooldownDays,
                      followup_delay_days: rtFollowupDays,
                    })
                  }
                >
                  <Save size={13} /> Save Rate Limits
                </Button>
                {runtimeCfg && (
                  <Button
                    variant={runtimeCfg.auto_tailor_resume === false ? 'secondary' : 'primary'}
                    size="sm"
                    loading={saving}
                    onClick={() =>
                      void saveRuntimeConfig({
                        auto_tailor_resume: runtimeCfg.auto_tailor_resume === false,
                      })
                    }
                  >
                    {runtimeCfg.auto_tailor_resume === false
                      ? 'Auto-Tailor Resume: OFF'
                      : 'Auto-Tailor Resume: ON'}
                  </Button>
                )}
                {runtimeCfg && (
                  <Button
                    variant={runtimeCfg.auto_prep_dossier === false ? 'secondary' : 'primary'}
                    size="sm"
                    loading={saving}
                    onClick={() =>
                      void saveRuntimeConfig({
                        auto_prep_dossier: runtimeCfg.auto_prep_dossier === false,
                      })
                    }
                  >
                    {runtimeCfg.auto_prep_dossier === false
                      ? 'Auto Prep Dossiers: OFF'
                      : 'Auto Prep Dossiers: ON'}
                  </Button>
                )}
                {runtimeCfg && (
                  <>
                    <Button
                      variant={runtimeCfg.voice_enabled === false ? 'secondary' : 'primary'}
                      size="sm"
                      loading={saving}
                      onClick={() =>
                        void saveRuntimeConfig({
                          voice_enabled: runtimeCfg.voice_enabled === false,
                        })
                      }
                    >
                      {runtimeCfg.voice_enabled === false ? 'Voice Commands: OFF' : 'Voice Commands: ON'}
                    </Button>
                    <Button
                      variant={runtimeCfg.voice_tts_enabled === false ? 'secondary' : 'primary'}
                      size="sm"
                      loading={saving}
                      onClick={() =>
                        void saveRuntimeConfig({
                          voice_tts_enabled: runtimeCfg.voice_tts_enabled === false,
                        })
                      }
                    >
                      {runtimeCfg.voice_tts_enabled === false ? 'Neural TTS: OFF' : 'Neural TTS: ON'}
                    </Button>
                    <Button
                      variant={runtimeCfg.telegram_voice_reply ? 'primary' : 'secondary'}
                      size="sm"
                      loading={saving}
                      onClick={() =>
                        void saveRuntimeConfig({
                          telegram_voice_reply: !runtimeCfg.telegram_voice_reply,
                        })
                      }
                    >
                      {runtimeCfg.telegram_voice_reply ? 'Telegram MP3 Reply: ON' : 'Telegram MP3 Reply: OFF'}
                    </Button>
                  </>
                )}
                {runtimeCfg && (
                  <Button
                    variant={runtimeCfg.dry_run ? 'danger' : 'success'}
                    size="sm"
                    loading={saving}
                    onClick={() => void saveRuntimeConfig({ dry_run: !runtimeCfg.dry_run })}
                  >
                    {runtimeCfg.dry_run ? 'Disable DRY_RUN (Go Live)' : 'Enable DRY_RUN (Safe Mode)'}
                  </Button>
                )}
              </div>
            </div>
          </Panel>

          {/* User Profile YAML Editor */}
          <Panel className="lg:col-span-2">
            <PanelHeader
              title="Outreach & Job Profile (YAML)"
              subtitle={`Backed by ${profilePath} — drives discovery topics, target institutes, resume PDF path, and drafter context.`}
              icon={<Database size={15} className="text-[var(--obs-cyan)]" />}
              actions={
                <Button variant="primary" size="sm" loading={savingProfile} onClick={() => void saveProfileYaml()}>
                  <Save size={13} /> Save Profile YAML
                </Button>
              }
            />
            <div className="p-5">
              <textarea
                value={profileYaml}
                onChange={(e) => setProfileYaml(e.target.value)}
                rows={14}
                spellCheck={false}
                aria-label="User profile YAML"
                className="w-full rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-canvas)] p-3 font-mono text-xs text-[var(--obs-text)] focus:border-[var(--obs-cyan)] focus:outline-none"
              />
            </div>
          </Panel>

          {/* Personal & Career Preferences */}
          <Panel>
            <PanelHeader
              title="Personal & Career Preferences"
              subtitle="Stored locally in SQLite and used by Career ranking."
              icon={<SlidersHorizontal size={15} className="text-[var(--obs-cyan)]" />}
            />
            <div className="space-y-4 p-5">
              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-xs text-[var(--obs-text-muted)]">
                  <MapPin size={13} /> Preferred Locations (comma-separated)
                </label>
                <div className="flex gap-2">
                  <Input
                    type="text"
                    value={locations}
                    onChange={(e) => setLocations(e.target.value)}
                    placeholder="e.g., San Francisco, Remote, Bengaluru"
                    aria-label="Preferred locations"
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void savePreference('career_pref_locations', locations)}
                    loading={saving}
                  >
                    <Save size={13} /> Save
                  </Button>
                </div>
              </div>

              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-xs text-[var(--obs-text-muted)]">
                  <Globe size={13} /> Interest Areas (comma-separated)
                </label>
                <div className="flex gap-2">
                  <Input
                    type="text"
                    value={interests}
                    onChange={(e) => setInterests(e.target.value)}
                    placeholder="e.g., Machine Learning, NLP, Agentic AI"
                    aria-label="Interest areas"
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void savePreference('career_pref_interest_areas', interests)}
                    loading={saving}
                  >
                    <Save size={13} /> Save
                  </Button>
                </div>
              </div>
            </div>
          </Panel>

          {/* Ranking Weights */}
          <Panel>
            <PanelHeader
              title="Career Ranking Weights"
              subtitle="Adjusted automatically from your shortlist and reject feedback."
              icon={<Briefcase size={15} className="text-[var(--obs-cool)]" />}
              actions={
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={async () => {
                    await api.post('/career/ranking/weights/reset')
                    setSuccess('Reset ranking weights to defaults.')
                    await loadAll()
                  }}
                >
                  <RotateCcw size={13} /> Reset
                </Button>
              }
            />
            <div className="grid grid-cols-2 gap-2.5 p-5 sm:grid-cols-3">
              {weights ? (
                Object.entries(weights).map(([k, v]) => (
                  <div key={k} className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3">
                    <div className="text-[11px] capitalize text-[var(--obs-text-muted)]">
                      {k.replace(/_/g, ' ')}
                    </div>
                    <div className="mt-1 font-mono-tech text-sm font-medium text-[var(--obs-cyan)] tabular-nums">
                      {(v * 100).toFixed(1)}%
                    </div>
                  </div>
                ))
              ) : (
                <p className="col-span-full text-xs text-[var(--obs-text-muted)]">Weights unavailable.</p>
              )}
            </div>
          </Panel>

          {/* Privacy & Integration Safeguards */}
          <Panel>
            <PanelHeader
              title="Privacy & Integration Status"
              subtitle="Read-only view of active security boundaries."
              icon={<ShieldCheck size={15} className="text-[var(--obs-ok)]" />}
            />
            <div className="space-y-3 p-5 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--obs-text-secondary)]">Gmail OAuth</span>
                <StatusBadge tone={gmail?.connected ? 'ok' : 'warn'} dot>
                  {gmail?.connected ? gmail.email || 'Connected' : 'Disconnected'}
                </StatusBadge>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--obs-text-secondary)]">Google Calendar</span>
                <StatusBadge tone={calendar?.connected ? 'ok' : 'warn'} dot>
                  {calendar?.connected ? 'Connected' : 'Disconnected'}
                </StatusBadge>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--obs-text-secondary)]">Live Calendar Writes</span>
                <StatusBadge tone={calendar?.writes_enabled ? 'warn' : 'ok'}>
                  {calendar?.writes_enabled ? 'Enabled' : 'Disabled (Safe default)'}
                </StatusBadge>
              </div>
            </div>
          </Panel>

          {/* Local Data & Exports */}
          <Panel>
            <PanelHeader
              title="Local Data & Memory Exports"
              subtitle="All state stays on your device in local SQLite."
              icon={<Database size={15} className="text-[var(--obs-cyan)]" />}
            />
            <div className="space-y-2.5 p-5">
              <Button
                variant="secondary"
                className="w-full justify-start"
                onClick={() =>
                  void downloadJson(
                    '/profile/verified',
                    `aevrit-verified-profile-${new Date().toISOString().slice(0, 10)}.json`
                  )
                }
              >
                <Download size={14} /> Export Verified Profile JSON
              </Button>
              <Button
                variant="secondary"
                className="w-full justify-start"
                onClick={() =>
                  void downloadJson(
                    '/memory/export',
                    `aevrit-memory-${new Date().toISOString().slice(0, 10)}.json`
                  )
                }
              >
                <Download size={14} /> Export Full Memory JSON
              </Button>
            </div>
          </Panel>

          {/* System Diagnostics & Database Backup */}
          <Panel>
            <PanelHeader
              title="System Diagnostics & Backup"
              subtitle="Redacted operational telemetry, SQLite integrity, and verified backups"
            />
            <div className="p-4 space-y-3">
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" size="sm" onClick={loadDiag}>
                  Run Diagnostics Check
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={backingUp}
                  onClick={async () => {
                    setBackingUp(true)
                    try {
                      const res = await fetch('/api/diagnostics/backup', { method: 'POST' })
                      setBackupRes(await res.json())
                    } finally {
                      setBackingUp(false)
                    }
                  }}
                >
                  {backingUp ? 'Backing up...' : 'Create Verified DB Backup'}
                </Button>
              </div>
              {diag && (
                <pre className="text-[11px] font-mono text-[var(--obs-text-secondary)] bg-[var(--obs-canvas)] p-3 rounded border border-[var(--obs-line-subtle)] whitespace-pre-wrap break-all max-h-60 overflow-y-auto">
                  {JSON.stringify(diag, null, 2)}
                </pre>
              )}
              {backupRes && (
                <pre className="text-[11px] font-mono text-[var(--obs-ok)] bg-[var(--obs-canvas)] p-3 rounded border border-[var(--obs-line-subtle)] whitespace-pre-wrap break-all">
                  {JSON.stringify(backupRes, null, 2)}
                </pre>
              )}
            </div>
          </Panel>

          {/* Phase 6E: Docker Playwright Sandbox Mode */}
          <Panel className="lg:col-span-2">
            <PanelHeader
              title="Playwright Sandbox Isolation"
              subtitle="Control whether Playwright runs inside the hardened read-only Docker container (zero secret/DB mounts)."
              icon={<ShieldCheck size={15} className="text-[var(--obs-cyan)]" />}
              actions={
                sandboxStatus ? (
                  <StatusBadge tone={sandboxStatus.available ? 'ok' : 'warn'}>
                    {sandboxStatus.available ? 'Docker Sandbox Ready' : `Unavailable (${sandboxStatus.reason})`}
                  </StatusBadge>
                ) : null
              }
            />
            <div className="p-5">
              <div
                role="tablist"
                aria-label="Playwright sandbox mode"
                className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-[var(--obs-line)] bg-[var(--obs-canvas)]/70 p-1"
              >
                {(['auto', 'docker_required', 'local'] as const).map((mode) => {
                  const active = (runtimeCfg?.playwright_sandbox_mode || 'auto') === mode
                  return (
                    <button
                      key={mode}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      disabled={saving}
                      onClick={async () => {
                        await saveRuntimeConfig({ playwright_sandbox_mode: mode })
                        const st = await getSandboxStatus().catch(() => null)
                        if (st) setSandboxStatus(st)
                      }}
                      className={`relative rounded-lg px-3.5 py-1.5 font-mono-tech text-xs transition-colors cursor-pointer disabled:opacity-50 ${
                        active
                          ? 'text-[var(--obs-text)] font-medium'
                          : 'text-[var(--obs-text-muted)] hover:text-[var(--obs-text)]'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="sandbox-mode-pill"
                          transition={{ type: 'spring', stiffness: 420, damping: 32 }}
                          className="absolute inset-0 rounded-lg border border-[var(--obs-cyan)]/35 bg-[var(--obs-cyan-soft)]"
                          aria-hidden="true"
                        />
                      )}
                      <span className="relative z-10">{mode}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          </Panel>

          {/* Phase 6E: Self-Evolving SKILL.md Telemetry & Proposals */}
          <Panel className="lg:col-span-2">
            <PanelHeader
              title="Skill Evolution (Stage-Only)"
              subtitle="Grounded SQLite outcome telemetry powering unified-diff SKILL.md proposals gated by the Approval Center."
              icon={<SlidersHorizontal size={15} className="text-[var(--obs-cyan)]" />}
              actions={
                <div className="flex flex-wrap gap-2">
                  {(['professor-outreach', 'job-hunter-auto-apply', 'approval-center-ops'] as const).map(
                    (skill) => (
                      <Button
                        key={skill}
                        size="sm"
                        variant="secondary"
                        loading={evolvingSkill === skill}
                        onClick={async () => {
                          setEvolvingSkill(skill)
                          setErr(null)
                          setSuccess(null)
                          try {
                            const res = await proposeSkillEvolution(skill)
                            setSuccess(
                              res.status === 'no_changes_needed'
                                ? `No changes needed for ${skill}.`
                                : `Staged pending skill_update approval for ${skill}. Review diff in Approvals.`
                            )
                            setSkillMetrics(await getSkillEvolutionMetrics())
                          } catch (e) {
                            setErr(e instanceof Error ? e.message : String(e))
                          } finally {
                            setEvolvingSkill(null)
                          }
                        }}
                      >
                        Propose {skill}
                      </Button>
                    )
                  )}
                </div>
              }
            />
            <div className="space-y-4 p-5 text-xs">
              {skillMetrics && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3.5 space-y-2">
                    <div className="font-semibold text-[var(--obs-cyan)]">Professor Outreach Telemetry</div>
                    <div className="grid grid-cols-3 gap-2 tabular-nums">
                      <div>
                        <div className="text-[10px] text-[var(--obs-text-muted)]">Contacted</div>
                        <AnimatedNumber
                          value={skillMetrics.telemetry.professor_outreach.contacted_count}
                          className="font-display text-base font-semibold text-[var(--obs-text)]"
                        />
                      </div>
                      <div>
                        <div className="text-[10px] text-[var(--obs-text-muted)]">Reply Rate</div>
                        <div className="font-display text-base font-semibold text-[var(--obs-ok)]">
                          {(skillMetrics.telemetry.professor_outreach.reply_rate * 100).toFixed(1)}%
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-[var(--obs-text-muted)]">Edit Rate</div>
                        <div className="font-display text-base font-semibold text-[var(--obs-text)]">
                          {(skillMetrics.telemetry.professor_outreach.edit_rate * 100).toFixed(1)}%
                        </div>
                      </div>
                    </div>
                    <div className="text-[11px] text-[var(--obs-text-muted)] font-mono-tech">
                      Avg Edit Distance: {skillMetrics.telemetry.professor_outreach.avg_edit_distance}
                    </div>
                  </div>
                  <div className="rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3.5 space-y-2">
                    <div className="font-semibold text-[var(--obs-cyan)]">Job Hunter Telemetry</div>
                    <div className="grid grid-cols-3 gap-2 tabular-nums">
                      <div>
                        <div className="text-[10px] text-[var(--obs-text-muted)]">Staged</div>
                        <AnimatedNumber
                          value={skillMetrics.telemetry.job_hunter.staged_count}
                          className="font-display text-base font-semibold text-[var(--obs-text)]"
                        />
                      </div>
                      <div>
                        <div className="text-[10px] text-[var(--obs-text-muted)]">Handoff</div>
                        <div className="font-display text-base font-semibold text-[var(--obs-warn)]">
                          {(skillMetrics.telemetry.job_hunter.needs_human_handoff_rate * 100).toFixed(1)}%
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-[var(--obs-text-muted)]">Interview</div>
                        <div className="font-display text-base font-semibold text-[var(--obs-ok)]">
                          {(skillMetrics.telemetry.job_hunter.interview_conversion_rate * 100).toFixed(1)}%
                        </div>
                      </div>
                    </div>
                    <div className="text-[11px] text-[var(--obs-text-muted)] font-mono-tech">
                      Avg Edit Distance: {skillMetrics.telemetry.job_hunter.avg_edit_distance}
                    </div>
                  </div>
                </div>
              )}
              {(skillMetrics?.runs || []).length > 0 && (
                <div className="space-y-1.5">
                  <div className="font-semibold text-[var(--obs-text-muted)] uppercase text-[10px] tracking-wider">
                    Recent Evolution Runs
                  </div>
                  {skillMetrics!.runs.slice(0, 6).map((r) => (
                    <div
                      key={r.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--obs-line-subtle)] px-3 py-2"
                    >
                      <span>
                        #{r.id} <strong>{r.skill_name}</strong> — {r.rationale.slice(0, 80)}
                      </span>
                      <div className="flex items-center gap-2">
                        <StatusBadge tone={r.status === 'applied' ? 'ok' : r.status === 'rejected' ? 'warn' : 'neutral'}>
                          {r.status}
                        </StatusBadge>
                        {r.backup_path && r.status === 'applied' && (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={async () => {
                              try {
                                await stageSkillEvolutionRollback(r.id)
                                setSuccess(`Staged rollback approval for evolution run #${r.id}.`)
                                setSkillMetrics(await getSkillEvolutionMetrics())
                              } catch (e) {
                                setErr(e instanceof Error ? e.message : String(e))
                              }
                            }}
                          >
                            Stage Rollback
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Panel>
        </div>
      )}
    </div>
  )
}