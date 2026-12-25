/** Approval Centre — human-in-the-loop review for all external actions. */
import { useCallback, useEffect, useState } from 'react'
import { api, type Approval, type GmailStatus } from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
} from '../components/ui'
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Shield,
  ShieldAlert,
  UserCheck,
  X,
} from 'lucide-react'

export default function Approvals() {
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [humanSession, setHumanSession] = useState<{
    valid: boolean
    account_email?: string
  } | null>(null)
  const [checkingSession, setCheckingSession] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const checkHumanSession = useCallback(async () => {
    setCheckingSession(true)
    try {
      const res = await api.get<{ valid: boolean; account_email?: string }>(
        '/human/session/status'
      )
      setHumanSession(res)
    } catch {
      setHumanSession({ valid: false })
    } finally {
      setCheckingSession(false)
    }
  }, [])

  const initHumanSession = useCallback(async () => {
    setCheckingSession(true)
    setErr('')
    try {
      const gmail_status = await api.get<GmailStatus>('/gmail/auth/status')
      await api.post<{ expires_in: number }>('/human/session/init', {
        gmail_status,
      })
      await checkHumanSession()
    } catch {
      setErr(
        'Human session initialization failed. Ensure Gmail is connected or retry browser authentication.'
      )
    } finally {
      setCheckingSession(false)
    }
  }, [checkHumanSession])

  const loadApprovals = useCallback(async () => {
    try {
      const res = await api.get<{ approvals: Approval[] }>('/approvals')
      setApprovals(res.approvals || [])
    } catch (e) {
      const msgText = e instanceof Error ? e.message : String(e)
      // 401 is expected before browser human-session authentication; the session card explains this.
      if (!msgText.includes('401') && !msgText.toLowerCase().includes('human authorization')) {
        setErr(msgText)
      }
    }
  }, [])

  useEffect(() => {
    void loadApprovals()
    void checkHumanSession()
  }, [loadApprovals, checkHumanSession])

  const approveAndSend = async (id: string) => {
    setBusyId(id)
    setErr('')
    setMsg('')
    try {
      await api.post(`/approvals/${id}/decision`, { decision: 'approve' })
      await api.post(`/approvals/${id}/execute`)
      setMsg(`Approval ${id} approved and executed.`)
      await loadApprovals()
    } catch (e) {
      const s = e instanceof Error ? e.message : String(e)
      setErr(s)
      if (s.includes('401') || s.includes('Human authorization')) {
        await checkHumanSession()
      }
    } finally {
      setBusyId(null)
    }
  }

  const reject = async (id: string) => {
    setBusyId(id)
    setErr('')
    setMsg('')
    try {
      await api.post(`/approvals/${id}/decision`, { decision: 'reject' })
      setMsg(`Approval ${id} rejected.`)
      await loadApprovals()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusyId(null)
    }
  }

  const pending = approvals.filter((a) => a.status === 'pending')
  const history = approvals.filter((a) => a.status !== 'pending')

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Approval Centre"
        subtitle="Review each external action before execution. This local browser session does not independently verify human identity."
        meta={
          humanSession?.valid ? (
            <StatusBadge tone="ok" dot>
              Local review session active ({humanSession.account_email || 'local'})
            </StatusBadge>
          ) : (
            <StatusBadge tone="warn" dot>
              Review session required
            </StatusBadge>
          )
        }
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              void loadApprovals()
              void checkHumanSession()
            }}
          >
            <RefreshCw size={13} /> Refresh
          </Button>
        }
      />

      {err && (
        <Banner tone="error" onDismiss={() => setErr('')}>
          {err}
        </Banner>
      )}
      {msg && (
        <Banner tone="success" onDismiss={() => setMsg('')}>
          {msg}
        </Banner>
      )}

      {/* Human Session Gate */}
      <Panel>
        <PanelHeader
          title="Local Review Session"
          icon={<Shield size={15} className="text-[var(--obs-cyan)]" />}
          actions={
            checkingSession ? <Loader2 size={14} className="animate-spin text-[var(--obs-text-muted)]" /> : null
          }
        />
        <div className="p-5">
          {humanSession?.valid ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 text-sm text-[var(--obs-ok)]">
                <UserCheck size={16} />
                <span>
                  Review session for{' '}
                  <strong className="font-medium">
                    {humanSession.account_email || 'local account'}
                  </strong>
                </span>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={async () => {
                  await api.del('/human/session')
                  await checkHumanSession()
                }}
              >
                Lock Session
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex items-start gap-2.5 text-sm text-[var(--obs-warn)]">
                <AlertCircle size={16} className="mt-0.5 shrink-0" />
                <div>
                  <div className="font-medium">A local review session is required before approving actions</div>
                  <p className="mt-1 text-xs text-[var(--obs-text-muted)]">
                    Start a temporary local review session. Another process running as this user
                    may also be able to create one; this is not independent identity verification.
                  </p>
                </div>
              </div>
              <Button
                variant="primary"
                size="sm"
                onClick={() => void initHumanSession()}
                loading={checkingSession}
              >
                <UserCheck size={14} /> Start review session
              </Button>
            </div>
          )}
        </div>
      </Panel>

      {/* Pending Approvals */}
      <Panel>
        <PanelHeader
          title={`Pending Approvals (${pending.length})`}
          icon={
            <ShieldAlert
              size={15}
              className={pending.length > 0 ? 'text-[var(--obs-warn)]' : 'text-[var(--obs-ok)]'}
            />
          }
        />
        <div className="p-5">
          {pending.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 size={24} className="text-[var(--obs-ok)]" />}
              title="No pending approvals"
              description="External actions proposed by AEVRIT or composed in Aevrit Mail will appear here for review."
            />
          ) : (
            <ul className="space-y-3">
              {pending.map((a) => (
                <li
                  key={a.id}
                  className="space-y-3 rounded-xl border border-[var(--obs-warn)]/25 bg-[var(--obs-elevated)] p-4"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge tone="warn">{a.action_type}</StatusBadge>
                        <span className="font-mono-tech text-[11px] text-[var(--obs-text-muted)]">{a.id}</span>
                      </div>
                      <h3 className="mt-1.5 text-sm font-semibold text-[var(--obs-text)]">
                        {a.payload.subject || '(No subject)'}
                      </h3>
                      <div className="mt-0.5 text-xs text-[var(--obs-text-muted)]">
                        Recipient: <span className="text-[var(--obs-text-secondary)]">{a.payload.to}</span>
                      </div>
                    </div>
                    <span className="text-xs text-[var(--obs-text-muted)] tabular-nums">
                      {new Date(a.created_at).toLocaleString()}
                    </span>
                  </div>

                  <div className="whitespace-pre-wrap rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-nav)] p-3 text-xs leading-relaxed text-[var(--obs-text-secondary)] break-words">
                    {a.payload.body}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {humanSession?.valid ? (
                      <>
                        <Button
                          variant="success"
                          size="sm"
                          onClick={() => void approveAndSend(a.id)}
                          loading={busyId === a.id}
                        >
                          <Check size={13} /> Approve &amp; Execute
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          onClick={() => void reject(a.id)}
                          disabled={busyId === a.id}
                        >
                          <X size={13} /> Reject
                        </Button>
                      </>
                    ) : (
                      <Button variant="secondary" size="sm" disabled>
                        <Check size={13} /> Approve &amp; Execute (authentication required)
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Panel>

      {/* Approval Audit History */}
      {history.length > 0 && (
        <Panel>
          <PanelHeader title={`Recent Decisions (${history.length})`} />
          <div className="divide-y divide-[var(--obs-line-subtle)] p-5">
            {history.slice(0, 15).map((a) => (
              <div
                key={a.id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0 text-xs"
              >
                <div className="min-w-0">
                  <span className="font-medium text-[var(--obs-text)]">{a.payload.subject}</span>
                  <span className="ml-2 text-[var(--obs-text-muted)]">to {a.payload.to}</span>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <StatusBadge
                    tone={
                      a.status === 'executed' || a.status === 'approved'
                        ? 'ok'
                        : a.status === 'rejected'
                          ? 'danger'
                          : 'neutral'
                    }
                  >
                    {a.status}
                  </StatusBadge>
                  <span className="text-[var(--obs-text-muted)] tabular-nums">
                    {new Date(a.decided_at || a.created_at).toLocaleDateString()}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  )
}
