/** Aevrit Calendar — Google Calendar read/reminders, editable event drafts & .ics export. */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Banner,
  Button,
  EmptyState,
  PageHeader,
  Panel,
  PanelHeader,
  StatusBadge,
  Input,
  Textarea,
  Select,
} from '../components/ui'
import {
  Calendar as CalIcon,
  Clock,
  Download,
  Link2,
  Plus,
  Save,
  ShieldAlert,
  Trash2,
  Unplug,
} from 'lucide-react'

interface CalendarStatus {
  connected: boolean
  account_email?: string
  calendar_timezone?: string
  default_timezone?: string
  scopes?: string[]
  writes_enabled: boolean
  can_write_events?: boolean
  reason?: string
}

interface CalendarEvent {
  id: string
  summary: string
  start: string | null
  end: string | null
  timezone: string
  location?: string | null
  is_interview: boolean
}

interface Reminder {
  kind: string
  title: string
  when: string
  timezone: string
  source: string
  source_ref: string
}

interface EventDraft {
  id: number
  title: string
  event_date: string
  start_time: string
  end_time: string
  timezone: string
  notes: string | null
  source_type: string
  source_ref: string | null
  status: string
}

const TIMEZONES = ['Asia/Kolkata', 'UTC', 'America/New_York', 'America/Los_Angeles', 'Europe/London']

export default function Calendar({ onOpenApprovals }: { onOpenApprovals?: () => void }) {
  const [status, setStatus] = useState<CalendarStatus | null>(null)
  const [timezone, setTimezone] = useState('Asia/Kolkata')
  const [events, setEvents] = useState<CalendarEvent[]>([])
  const [reminders, setReminders] = useState<Reminder[]>([])
  const [drafts, setDrafts] = useState<EventDraft[]>([])

  // New draft form
  const [title, setTitle] = useState('')
  const [eventDate, setEventDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [startTime, setStartTime] = useState('10:00')
  const [endTime, setEndTime] = useState('11:00')
  const [notes, setNotes] = useState('')

  // Editing existing draft
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editTitle, setEditTitle] = useState('')
  const [editDate, setEditDate] = useState('')
  const [editStart, setEditStart] = useState('')
  const [editEnd, setEditEnd] = useState('')
  const [editNotes, setEditNotes] = useState('')

  // Suggest from opportunity ID
  const [suggestOppId, setSuggestOppId] = useState('')

  const [err, setErr] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setErr(null)
    try {
      const [st, rem, dr] = await Promise.all([
        api.get<CalendarStatus>('/calendar/auth/status'),
        api.get<{ reminders: Reminder[] }>(
          `/calendar/reminders?days=30&timezone=${encodeURIComponent(timezone)}`
        ),
        api.get<{ drafts: EventDraft[] }>('/calendar/drafts'),
      ])
      setStatus(st)
      setReminders(rem.reminders || [])
      setDrafts(dr.drafts || [])
      if (st.connected) {
        const ev = await api.get<{ events: CalendarEvent[] }>(
          `/calendar/events?days=14&timezone=${encodeURIComponent(timezone)}`
        )
        setEvents(ev.events || [])
      } else {
        setEvents([])
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [timezone])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleConnect = async () => {
    setErr(null)
    try {
      const r = await api.post<{ authorization_url: string }>('/calendar/auth/start', {
        include_write_scope: false,
      })
      window.open(r.authorization_url, '_blank')
      setNotice('Opened Google Calendar OAuth consent in a new tab (read-only minimum scope).')
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleDisconnect = async () => {
    await api.del('/calendar/auth')
    setNotice('Disconnected Google Calendar.')
    await loadAll()
  }

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim() || !eventDate) return
    setErr(null)
    setNotice(null)
    try {
      await api.post('/calendar/drafts', {
        title: title.trim(),
        event_date: eventDate,
        start_time: startTime,
        end_time: endTime,
        timezone,
        notes: notes.trim() || null,
        source_type: 'manual',
      })
      setTitle('')
      setNotes('')
      setNotice('Saved editable Calendar Event Draft locally (not written to Google Calendar).')
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleSuggestOpp = async () => {
    if (!suggestOppId.trim()) return
    setErr(null)
    setNotice(null)
    try {
      const d = await api.post<EventDraft>('/calendar/drafts/suggest', {
        source_type: 'opportunity',
        source_id: suggestOppId.trim(),
        timezone,
      })
      setSuggestOppId('')
      setNotice(`Suggested draft "${d.title}" created from Career opportunity.`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleSaveEdit = async (id: number) => {
    setErr(null)
    try {
      await api.patch(`/calendar/drafts/${id}`, {
        title: editTitle,
        event_date: editDate,
        start_time: editStart,
        end_time: editEnd,
        timezone,
        notes: editNotes,
      })
      setEditingId(null)
      setNotice(`Updated event draft #${id}.`)
      await loadAll()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  const handleDeleteDraft = async (id: number) => {
    await api.del(`/calendar/drafts/${id}`)
    await loadAll()
  }

  const handleTryWrite = async (id: number) => {
    setErr(null)
    setNotice(null)
    try {
      await api.post(`/calendar/drafts/${id}/approve-create`)
      setNotice("Approval requested. Open Approval Centre to review the event.")
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div className="space-y-5 animate-slide-up">
      <PageHeader
        title="Calendar & Reminders"
        subtitle="Minimum-scope Google Calendar viewer, Career deadline reminders, editable local event drafts, and .ics export."
        meta={
          status?.connected ? (
            <StatusBadge tone="ok" dot>
              Connected: {status.account_email || 'primary'}
            </StatusBadge>
          ) : (
            <StatusBadge tone="warn" dot>
              Disconnected (local drafts active)
            </StatusBadge>
          )
        }
        actions={
          <>
            <Select
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              aria-label="Timezone"
              className="w-auto text-xs"
            >
              {TIMEZONES.map((tz) => (
                <option key={tz} value={tz}>
                  TZ: {tz}
                </option>
              ))}
            </Select>
            {status?.connected ? (
              <Button variant="danger" size="sm" onClick={() => void handleDisconnect()}>
                <Unplug size={13} /> Disconnect
              </Button>
            ) : (
              <Button variant="primary" size="sm" onClick={() => void handleConnect()}>
                <Link2 size={13} /> Connect Google Calendar (Read-Only)
              </Button>
            )}
          </>
        }
      />

      <Banner tone="info">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span>
            {status?.connected
              ? `Scopes: ${(status.scopes || []).join(', ')}`
              : 'Google Calendar is disconnected. Career deadline reminders and local event drafts remain active.'}
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium text-[var(--obs-warn)]">
            <ShieldAlert size={13} />
            Live Calendar writes: {status ? (status.writes_enabled ? 'enabled' : 'disabled') : 'status unavailable'}
          </span>
          {status?.writes_enabled && onOpenApprovals && (
            <Button variant="secondary" size="sm" onClick={onOpenApprovals}>Open Approval Centre</Button>
          )}
        </div>
      </Banner>

      {err && (
        <Banner tone="error" onDismiss={() => setErr(null)}>
          {err}
        </Banner>
      )}
      {notice && (
        <Banner tone="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Reminders + Upcoming Events */}
        <div className="space-y-5">
          <Panel>
            <PanelHeader
              title={`Interview & Application Reminders (${reminders.length})`}
              icon={<Clock size={15} className="text-[var(--obs-warn)]" />}
            />
            <div className="max-h-72 space-y-2 overflow-y-auto p-4">
              {reminders.map((r, i) => (
                <div
                  key={i}
                  className="flex items-center justify-between gap-3 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[var(--obs-text)]">{r.title}</div>
                    <div className="mt-0.5 text-[var(--obs-text-muted)]">
                      {r.when} ({r.timezone}) · {r.source}
                    </div>
                  </div>
                  <StatusBadge tone="cool" className="shrink-0">
                    {r.kind}
                  </StatusBadge>
                </div>
              ))}
              {reminders.length === 0 && (
                <p className="text-xs text-[var(--obs-text-muted)]">
                  No upcoming deadlines or interview reminders in the next 30 days.
                </p>
              )}
            </div>
          </Panel>

          <Panel>
            <PanelHeader
              title={`Upcoming Google Calendar Events (${events.length})`}
              icon={<CalIcon size={15} className="text-[var(--obs-cyan)]" />}
            />
            <div className="max-h-72 space-y-2 overflow-y-auto p-4">
              {!status?.connected ? (
                <EmptyState
                  icon={<CalIcon size={22} />}
                  title="Google Calendar disconnected"
                  description="Connect Google Calendar above (read-only scope) to view upcoming events."
                />
              ) : events.length === 0 ? (
                <p className="text-xs text-[var(--obs-text-muted)]">No events in the next 14 days.</p>
              ) : (
                events.map((ev) => (
                  <div
                    key={ev.id}
                    className="space-y-0.5 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3 text-xs"
                  >
                    <div className="font-medium text-[var(--obs-text)]">{ev.summary}</div>
                    <div className="font-mono-tech text-[11px] text-[var(--obs-text-muted)] tabular-nums">
                      {ev.start} → {ev.end} ({ev.timezone})
                    </div>
                  </div>
                ))
              )}
            </div>
          </Panel>
        </div>

        {/* Editable Event Drafts + Suggest */}
        <div className="space-y-5">
          <Panel>
            <PanelHeader
              title={`New Event Draft (${timezone})`}
              icon={<Plus size={15} className="text-[var(--obs-cyan)]" />}
            />
            <form onSubmit={handleCreateDraft} className="space-y-3 p-4">
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-2.5">
                <span className="text-xs text-[var(--obs-text-muted)]">Prefill from Career:</span>
                <Input
                  value={suggestOppId}
                  onChange={(e) => setSuggestOppId(e.target.value)}
                  placeholder="Opp ID"
                  aria-label="Opportunity ID for suggestion"
                  className="w-24 py-1 text-xs"
                />
                <Button variant="secondary" size="sm" onClick={() => void handleSuggestOpp()}>
                  Suggest from Opp
                </Button>
              </div>
              <Input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Event title (e.g. AI Research Intern Interview)"
                aria-label="Event draft title"
              />
              <div className="grid grid-cols-3 gap-2">
                <Input
                  type="date"
                  value={eventDate}
                  onChange={(e) => setEventDate(e.target.value)}
                  aria-label="Event date"
                />
                <Input
                  type="time"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                  aria-label="Start time"
                />
                <Input
                  type="time"
                  value={endTime}
                  onChange={(e) => setEndTime(e.target.value)}
                  aria-label="End time"
                />
              </div>
              <Textarea
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Preparation notes or meeting link…"
                aria-label="Event draft notes"
              />
              <Button type="submit" variant="primary" size="sm">
                Save Event Draft
              </Button>
            </form>
          </Panel>

          <Panel>
            <PanelHeader title={`Saved Event Drafts (${drafts.length})`} />
            <div className="max-h-80 space-y-2.5 overflow-y-auto p-4">
              {drafts.map((d) => (
                <div
                  key={d.id}
                  className="space-y-2 rounded-lg border border-[var(--obs-line-subtle)] bg-[var(--obs-elevated)] p-3 text-xs"
                >
                  {editingId === d.id ? (
                    <div className="space-y-2">
                      <Input
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        aria-label="Edit draft title"
                      />
                      <div className="grid grid-cols-3 gap-2">
                        <Input
                          type="date"
                          value={editDate}
                          onChange={(e) => setEditDate(e.target.value)}
                          aria-label="Edit draft date"
                        />
                        <Input
                          type="time"
                          value={editStart}
                          onChange={(e) => setEditStart(e.target.value)}
                          aria-label="Edit draft start time"
                        />
                        <Input
                          type="time"
                          value={editEnd}
                          onChange={(e) => setEditEnd(e.target.value)}
                          aria-label="Edit draft end time"
                        />
                      </div>
                      <Textarea
                        rows={2}
                        value={editNotes}
                        onChange={(e) => setEditNotes(e.target.value)}
                        aria-label="Edit draft notes"
                      />
                      <div className="flex gap-2">
                        <Button variant="success" size="sm" onClick={() => void handleSaveEdit(d.id)}>
                          <Save size={11} /> Save
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => setEditingId(null)}>
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold text-[var(--obs-text)]">{d.title}</div>
                          <div className="mt-0.5 text-[var(--obs-text-muted)]">
                            {d.event_date} · {d.start_time}–{d.end_time} ({d.timezone}) ·{' '}
                            {d.source_type}
                          </div>
                        </div>
                        <StatusBadge tone="warn">{d.status}</StatusBadge>
                      </div>
                      {d.notes && (
                        <p className="whitespace-pre-wrap text-[var(--obs-text-secondary)]">{d.notes}</p>
                      )}
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setEditingId(d.id)
                            setEditTitle(d.title)
                            setEditDate(d.event_date)
                            setEditStart(d.start_time)
                            setEditEnd(d.end_time)
                            setEditNotes(d.notes || '')
                          }}
                        >
                          Edit
                        </Button>
                        <a
                          href={`/api/calendar/drafts/${d.id}/ics`}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--obs-line)] bg-[var(--obs-nav)] px-2.5 py-1.5 text-xs text-[var(--obs-cyan)] hover:bg-[var(--obs-interactive)]"
                        >
                          <Download size={11} /> Export .ics
                        </a>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleTryWrite(d.id)}
                          disabled={!status?.writes_enabled || !status?.can_write_events}
                          title={status?.writes_enabled ? undefined : 'Calendar writes are disabled. Export the draft as an .ics file instead.'}
                          className="text-[var(--obs-warn)]"
                        >
                          Request Approval
                        </Button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteDraft(d.id)}
                          className="ml-auto rounded p-1 text-[var(--obs-critical)] hover:bg-[var(--obs-critical-soft)] cursor-pointer"
                          aria-label={`Delete event draft ${d.title}`}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              ))}
              {drafts.length === 0 && (
                <p className="text-xs text-[var(--obs-text-muted)]">No saved event drafts yet.</p>
              )}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  )
}
