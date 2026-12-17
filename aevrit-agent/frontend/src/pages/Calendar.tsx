/** Aevrit Calendar — Google Calendar read/reminders, editable event drafts & .ics export. */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Calendar as CalIcon, Clock, Download, Plus, Save, ShieldAlert, Trash2, Unplug, Link2
} from 'lucide-react'

interface CalendarStatus {
  connected: boolean
  account_email?: string
  calendar_timezone?: string
  default_timezone?: string
  scopes?: string[]
  writes_enabled: boolean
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

export default function Calendar() {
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
        api.get<{ reminders: Reminder[] }>(`/calendar/reminders?days=30&timezone=${encodeURIComponent(timezone)}`),
        api.get<{ drafts: EventDraft[] }>('/calendar/drafts'),
      ])
      setStatus(st)
      setReminders(rem.reminders || [])
      setDrafts(dr.drafts || [])
      if (st.connected) {
        const ev = await api.get<{ events: CalendarEvent[] }>(`/calendar/events?days=14&timezone=${encodeURIComponent(timezone)}`)
        setEvents(ev.events || [])
      } else {
        setEvents([])
      }
    } catch (e) { setErr(String(e)) }
  }, [timezone])

  useEffect(() => { loadAll() }, [loadAll])

  const handleConnect = async () => {
    setErr(null)
    try {
      const r = await api.post<{ authorization_url: string }>('/calendar/auth/start', { include_write_scope: false })
      window.open(r.authorization_url, '_blank')
      setNotice('Opened Google Calendar OAuth consent in a new tab (read-only minimum scope).')
    } catch (e) { setErr(String(e)) }
  }

  const handleDisconnect = async () => {
    await api.del('/calendar/auth')
    setNotice('Disconnected Google Calendar.')
    loadAll()
  }

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim() || !eventDate) return
    setErr(null); setNotice(null)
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
      setTitle(''); setNotes('')
      setNotice('Saved editable Calendar Event Draft locally (not written to Google Calendar).')
      await loadAll()
    } catch (e) { setErr(String(e)) }
  }

  const handleSuggestOpp = async () => {
    if (!suggestOppId.trim()) return
    setErr(null); setNotice(null)
    try {
      const d = await api.post<EventDraft>('/calendar/drafts/suggest', {
        source_type: 'opportunity',
        source_id: suggestOppId.trim(),
        timezone,
      })
      setSuggestOppId('')
      setNotice(`Suggested draft "${d.title}" created from Career opportunity.`)
      await loadAll()
    } catch (e) { setErr(String(e)) }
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
    } catch (e) { setErr(String(e)) }
  }

  const handleDeleteDraft = async (id: number) => {
    await api.del(`/calendar/drafts/${id}`)
    await loadAll()
  }

  const handleTryWrite = async (id: number) => {
    setErr(null); setNotice(null)
    try {
      await api.post(`/calendar/drafts/${id}/approve-create`)
    } catch (e) {
      setErr(String(e))
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">Calendar & Reminders</h2>
          <p className="text-sm text-slate-400">
            Minimum-scope Google Calendar viewer, Career deadline reminders, editable event drafts, and .ics export.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select value={timezone} onChange={e => setTimezone(e.target.value)}
            className="rounded-lg bg-slate-900 border border-white/15 px-3 py-1.5 text-xs text-slate-200">
            {TIMEZONES.map(tz => <option key={tz} value={tz}>TZ: {tz}</option>)}
          </select>
          {status?.connected ? (
            <button onClick={handleDisconnect}
              className="rounded-lg border border-red-500/30 bg-red-500/10 text-red-300 text-xs px-3 py-1.5 flex items-center gap-1">
              <Unplug size={13} /> Disconnect
            </button>
          ) : (
            <button onClick={handleConnect}
              className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-1.5 flex items-center gap-1">
              <Link2 size={13} /> Connect Google Calendar (Read-Only)
            </button>
          )}
        </div>
      </div>

      {/* Status Banner */}
      <div className="rounded-lg border border-white/10 bg-[#111827] p-3 text-xs flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${status?.connected ? 'bg-emerald-400' : 'bg-amber-400'}`} />
          <span>
            {status?.connected
              ? `Connected: ${status.account_email || 'primary'} · Scopes: ${(status.scopes || []).join(', ')}`
              : 'Google Calendar: Disconnected (Career deadline reminders & local event drafts remain active)'}
          </span>
        </div>
        <span className="text-amber-300 flex items-center gap-1">
          <ShieldAlert size={13} /> Live Calendar writes disabled ({status?.writes_enabled ? 'enabled' : 'CALENDAR_WRITES_ENABLED=False'})
        </span>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm p-3">{notice}</div>}

      <div className="grid lg:grid-cols-2 gap-5">
        {/* Reminders + Upcoming Events */}
        <section className="space-y-4">
          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm flex items-center gap-2">
              <Clock size={15} className="text-amber-400" /> Interview & Application Reminders ({reminders.length})
            </h3>
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {reminders.map((r, i) => (
                <div key={i} className="rounded-lg border border-white/10 p-3 text-xs flex items-center justify-between gap-2">
                  <div>
                    <div className="font-medium text-slate-100">{r.title}</div>
                    <div className="text-slate-400">{r.when} ({r.timezone}) · {r.source}</div>
                  </div>
                  <span className="px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300">{r.kind}</span>
                </div>
              ))}
              {reminders.length === 0 && <p className="text-xs text-slate-500">No upcoming deadlines or interview reminders in the next 30 days.</p>}
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm flex items-center gap-2">
              <CalIcon size={15} className="text-indigo-400" /> Upcoming Google Calendar Events ({events.length})
            </h3>
            {!status?.connected ? (
              <p className="text-xs text-slate-500">Connect Google Calendar above (read-only scope) to view your upcoming calendar events.</p>
            ) : events.length === 0 ? (
              <p className="text-xs text-slate-500">No events in the next 14 days.</p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto">
                {events.map(ev => (
                  <div key={ev.id} className="rounded-lg border border-white/10 p-3 text-xs space-y-0.5">
                    <div className="font-medium text-slate-100">{ev.summary}</div>
                    <div className="text-slate-400">{ev.start} → {ev.end} ({ev.timezone})</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Editable Event Drafts + Suggest */}
        <section className="space-y-4">
          <form onSubmit={handleCreateDraft} className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <h3 className="font-medium text-sm flex items-center gap-2">
                <Plus size={15} className="text-indigo-400" /> New Event Draft ({timezone})
              </h3>
              <div className="flex items-center gap-1.5">
                <input value={suggestOppId} onChange={e => setSuggestOppId(e.target.value)}
                  placeholder="Opp ID" className="w-20 rounded bg-white/5 border border-white/10 px-2 py-1 text-xs" />
                <button type="button" onClick={handleSuggestOpp}
                  className="text-xs px-2.5 py-1 rounded bg-indigo-500/20 text-indigo-300 hover:bg-indigo-500/30">
                  Suggest from Opp
                </button>
              </div>
            </div>
            <input required value={title} onChange={e => setTitle(e.target.value)} placeholder="Event title (e.g. AI Research Intern Interview)"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm outline-none focus:border-indigo-400" />
            <div className="grid grid-cols-3 gap-2">
              <input type="date" value={eventDate} onChange={e => setEventDate(e.target.value)}
                className="rounded-lg bg-white/5 border border-white/10 px-2.5 py-1.5 text-xs" />
              <input type="time" value={startTime} onChange={e => setStartTime(e.target.value)}
                className="rounded-lg bg-white/5 border border-white/10 px-2.5 py-1.5 text-xs" />
              <input type="time" value={endTime} onChange={e => setEndTime(e.target.value)}
                className="rounded-lg bg-white/5 border border-white/10 px-2.5 py-1.5 text-xs" />
            </div>
            <textarea rows={2} value={notes} onChange={e => setNotes(e.target.value)} placeholder="Preparation notes or meeting link…"
              className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-xs outline-none" />
            <button type="submit" className="rounded-lg bg-indigo-500 hover:bg-indigo-400 text-white text-xs px-3 py-2">
              Save Event Draft
            </button>
          </form>

          <div className="rounded-xl border border-white/10 bg-[#111827] p-5 space-y-3">
            <h3 className="font-medium text-sm">Saved Event Drafts ({drafts.length})</h3>
            <div className="space-y-2 max-h-80 overflow-y-auto">
              {drafts.map(d => (
                <div key={d.id} className="rounded-lg border border-white/10 p-3 text-xs space-y-2">
                  {editingId === d.id ? (
                    <div className="space-y-2">
                      <input value={editTitle} onChange={e => setEditTitle(e.target.value)}
                        className="w-full rounded bg-white/5 border border-white/15 px-2.5 py-1 text-xs" />
                      <div className="grid grid-cols-3 gap-2">
                        <input type="date" value={editDate} onChange={e => setEditDate(e.target.value)} className="rounded bg-white/5 border border-white/15 px-2 py-1" />
                        <input type="time" value={editStart} onChange={e => setEditStart(e.target.value)} className="rounded bg-white/5 border border-white/15 px-2 py-1" />
                        <input type="time" value={editEnd} onChange={e => setEditEnd(e.target.value)} className="rounded bg-white/5 border border-white/15 px-2 py-1" />
                      </div>
                      <textarea rows={2} value={editNotes} onChange={e => setEditNotes(e.target.value)}
                        className="w-full rounded bg-white/5 border border-white/15 px-2 py-1" />
                      <div className="flex gap-2">
                        <button onClick={() => handleSaveEdit(d.id)} className="px-2.5 py-1 rounded bg-emerald-500/20 text-emerald-300 flex items-center gap-1">
                          <Save size={11} /> Save
                        </button>
                        <button onClick={() => setEditingId(null)} className="text-slate-400">Cancel</button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-semibold text-slate-100">{d.title}</div>
                          <div className="text-slate-400">{d.event_date} · {d.start_time}–{d.end_time} ({d.timezone}) · {d.source_type}</div>
                        </div>
                        <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300">{d.status}</span>
                      </div>
                      {d.notes && <p className="text-slate-300 whitespace-pre-wrap">{d.notes}</p>}
                      <div className="flex flex-wrap gap-2 pt-1">
                        <button onClick={() => {
                          setEditingId(d.id); setEditTitle(d.title); setEditDate(d.event_date)
                          setEditStart(d.start_time); setEditEnd(d.end_time); setEditNotes(d.notes || '')
                        }} className="px-2 py-1 rounded border border-white/10 text-slate-300 hover:bg-white/5">
                          Edit
                        </button>
                        <a href={`/api/calendar/drafts/${d.id}/ics`}
                          className="px-2 py-1 rounded border border-white/10 text-indigo-300 hover:bg-white/5 flex items-center gap-1">
                          <Download size={11} /> Export .ics
                        </a>
                        <button onClick={() => handleTryWrite(d.id)}
                          className="px-2 py-1 rounded border border-amber-500/30 text-amber-300 hover:bg-amber-500/10">
                          Approve & Write
                        </button>
                        <button onClick={() => handleDeleteDraft(d.id)} className="text-red-300 ml-auto"><Trash2 size={13} /></button>
                      </div>
                    </>
                  )}
                </div>
              ))}
              {drafts.length === 0 && <p className="text-xs text-slate-500">No saved event drafts yet.</p>}
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}
