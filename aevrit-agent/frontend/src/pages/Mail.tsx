/** Aevrit Mail — Gmail snapshot & approval-gated compose. */
import { useCallback, useEffect, useState } from 'react'
import { api, type Approval, type GmailStatus, type InboxSummary } from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  LoadingState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  Input,
  Textarea,
} from '../components/ui'
import { Check, Loader2, Mail as MailIcon, Send, ShieldAlert, UserCheck, X } from 'lucide-react'

export default function Mail() {
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [statusLoading, setStatusLoading] = useState(true)
  const [summary, setSummary] = useState<InboxSummary | null>(null)
  const [approvals, setApprovals] = useState<Approval[]>([])
  const [to, setTo] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [humanSession, setHumanSession] = useState<{
    valid: boolean
    account_email?: string
  } | null>(null)
  const [checkingSession, setCheckingSession] = useState(false)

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
      setErr('Authentication requires browser interaction. Please retry.')
    } finally {
      setCheckingSession(false)
    }
  }, [checkHumanSession])

  const load = useCallback(async () => {
    try {
      const status = await api.get<GmailStatus>('/gmail/auth/status')
      setGmail(status)
      if (status.connected) {
        setSummary(await api.get<InboxSummary>('/gmail/summary?max_results=20'))
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
    try {
      const ap_res = await api.get<{ approvals: Approval[] }>('/approvals')
      setApprovals(ap_res.approvals || [])
    } catch {
      /* ignore */
    } finally {
      setStatusLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
    void checkHumanSession()
  }, [load, checkHumanSession])

  const requestApproval = async () => {
    setMsg('')
    setErr('')
    try {
      await api.post<Approval>('/approvals', { to, subject, body })
      setMsg('Approval requested. Review below or in Approval Centre to execute.')
      setTo('')
      setSubject('')
      setBody('')
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const approveAndSend = async (id: string) => {
    try {
      await api.post(`/approvals/${id}/decision`, { decision: 'approve' })
      await api.post(`/approvals/${id}/execute`)
      setMsg('Email approved and sent successfully.')
      await load()
    } catch (e) {
      const s = e instanceof Error ? e.message : String(e)
      setErr(s)
      if (s.includes('401') || s.includes('Human authorization')) {
        await checkHumanSession()
      }
    }
  }

  const reject = async (id: string) => {
    try {
      await api.post(`/approvals/${id}/decision`, { decision: 'reject' })
      await load()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  if (statusLoading && !gmail) {
    return <LoadingState label="Checking Gmail connection…" />
  }

  if (!gmail?.connected) {
    return (
      <div className="space-y-5 animate-slide-up">
        <PageHeader title="Aevrit Mail" subtitle="Gmail is not connected yet." />
        <EmptyState
          icon={<MailIcon size={26} />}
          title="Connect Gmail to compose & review mail"
          description="Use Google OAuth to connect your account. Outbound sends remain approval-gated."
          action={
            <Button
              variant="primary"
              size="sm"
              onClick={async () => {
                try {
                  const r = await api.post<{ authorization_url: string }>('/gmail/auth/start')
                  window.open(r.authorization_url, '_blank')
                } catch (e) {
                  setErr(e instanceof Error ? e.message : String(e))
                }
              }}
            >
              Connect Gmail (Google OAuth)
            </Button>
          }
        />
        {err && <Banner tone="error">{err}</Banner>}
      </div>
    )
  }

  const pending = approvals.filter((a) => a.status === 'pending')

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Aevrit Mail"
        subtitle={`Connected as ${gmail.email} — ${gmail.messages_total?.toLocaleString() ?? 0} messages indexed.`}
        meta={
          <StatusBadge tone="ok" dot>
            Gmail connected
          </StatusBadge>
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

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel>
          <PanelHeader title="Inbox Snapshot" icon={<MailIcon size={15} className="text-[var(--obs-cyan)]" />} />
          <div className="p-5">
            {summary ? (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  {Object.entries(summary.categories).map(([cat, n]) => (
                    <StatusBadge key={cat} tone="neutral">
                      <span className="capitalize">{cat}</span>
                      <span className="font-mono-tech text-[var(--obs-text)]">{n}</span>
                    </StatusBadge>
                  ))}
                </div>
                <ul className="max-h-80 divide-y divide-[var(--obs-line-subtle)] overflow-y-auto">
                  {summary.top.map((m, i) => (
                    <li key={i} className="py-2.5 first:pt-0 last:pb-0 text-sm">
                      <div className="truncate font-medium text-[var(--obs-text)]">{m.subject}</div>
                      <div className="mt-0.5 truncate text-xs text-[var(--obs-text-muted)]">
                        {m.from} · {new Date(m.date).toLocaleString()}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="text-sm text-[var(--obs-text-muted)]">Loading inbox summary…</p>
            )}
          </div>
        </Panel>

        <Panel>
          <PanelHeader
            title="Compose (Approval-Gated)"
            subtitle="Nothing is sent directly. Every send requires your explicit approval."
            icon={<ShieldAlert size={15} className="text-[var(--obs-warn)]" />}
          />
          <div className="space-y-3 p-5">
            <Input
              value={to}
              onChange={(e) => setTo(e.target.value)}
              placeholder="To"
              aria-label="Recipient email"
            />
            <Input
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="Subject"
              aria-label="Email subject"
            />
            <Textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Message body"
              rows={6}
              aria-label="Email body"
            />
            <Button
              variant="primary"
              size="sm"
              onClick={() => void requestApproval()}
              disabled={!to || !subject || !body}
            >
              <Send size={13} /> Request Send Approval
            </Button>
          </div>
        </Panel>
      </div>

      <Panel>
        <PanelHeader
          title={`Pending Approvals (${pending.length})`}
          actions={
            checkingSession ? <Loader2 size={14} className="animate-spin text-[var(--obs-text-muted)]" /> : null
          }
        />
        <div className="space-y-4 p-5">
          {!humanSession?.valid ? (
            <div className="rounded-lg border border-[var(--obs-warn)]/25 bg-[var(--obs-warn-soft)] p-4 space-y-2.5">
              <div className="text-sm font-medium text-[var(--obs-warn)]">
                Browser authentication required to approve or execute sends
              </div>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void initHumanSession()}
                disabled={checkingSession}
              >
                <UserCheck size={13} /> Authenticate in Browser
              </Button>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-xs text-[var(--obs-ok)]">
              <UserCheck size={14} />
              <span>
                Authenticated as{' '}
                <strong>{humanSession.account_email || 'verified human'}</strong>
              </span>
            </div>
          )}

          {pending.length === 0 && humanSession?.valid && (
            <p className="text-sm text-[var(--obs-text-muted)]">No pending approvals.</p>
          )}

          <ul className="space-y-3">
            {pending.map((a) => (
              <li
                key={a.id}
                className="space-y-2 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3.5"
              >
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-[var(--obs-text)]">
                      {a.payload.subject}
                    </div>
                    <div className="text-xs text-[var(--obs-text-muted)]">to {a.payload.to}</div>
                  </div>
                  <span className="shrink-0 text-xs text-[var(--obs-text-muted)] tabular-nums">
                    {new Date(a.created_at).toLocaleString()}
                  </span>
                </div>
                <p className="line-clamp-2 break-words text-xs text-[var(--obs-text-secondary)]">{a.payload.body}</p>
                <div className="flex gap-2">
                  {humanSession?.valid ? (
                    <>
                      <Button
                        variant="success"
                        size="sm"
                        onClick={() => void approveAndSend(a.id)}
                      >
                        <Check size={12} /> Approve &amp; Send
                      </Button>
                      <Button variant="danger" size="sm" onClick={() => void reject(a.id)}>
                        <X size={12} /> Reject
                      </Button>
                    </>
                  ) : (
                    <Button variant="secondary" size="sm" disabled>
                      <Check size={12} /> Approve &amp; Send (auth required)
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </Panel>
    </div>
  )
}