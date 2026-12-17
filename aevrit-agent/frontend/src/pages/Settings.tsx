/** Settings — user preferences, profile verification, and app configuration */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import {
  Settings as SettingsIcon, ShieldCheck, Clock, Globe, Briefcase, MapPin,
  Loader2, CheckCircle, Download, Upload
} from 'lucide-react'

interface Preference {
  key: string
  value: string | string[]
  approved: boolean
  learned_from?: string
}

export default function Settings() {
  const [preferences, setPreferences] = useState<Record<string, Preference>>({})
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const loadPreferences = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const res = await api.get<{ preferences: Record<string, { value: string; learned_from?: string }> }>('/preferences')
      setPreferences(Object.entries(res.preferences || {}).reduce((acc, [k, v]) => ({
        ...acc,
        [k]: { key: k, value: v.value, approved: true, learned_from: v.learned_from }
      }), {} as Record<string, Preference>))
    } catch (e) {
      setErr(String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  const handleUpdate = useCallback(async (key: string, value: string) => {
    setSaving(true)
    setErr(null)
    try {
      await api.post('/preferences', { key, value, approved: true })
      setPreferences(prev => ({ ...prev, [key]: { ...prev[key], value } }))
      setSuccess('Saved')
      setTimeout(() => setSuccess(null), 2000)
    } catch (e) {
      setErr(String(e))
    } finally {
      setSaving(false)
    }
  }, [])

  useEffect(() => { loadPreferences() }, [loadPreferences])

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] gap-4">
      <div>
        <h2 className="text-2xl font-semibold mb-1">Settings</h2>
        <p className="text-sm text-slate-500">Manage your preferences and application settings.</p>
      </div>

      {err && <div className="rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-sm p-3">{err}</div>}

      <div className="rounded-xl border border-white/10 bg-[#0d1220]">
        <div className="p-4 border-b border-white/10">
          <h3 className="font-medium flex items-center gap-2">
            <SettingsIcon size={18} className="text-indigo-400" /> Profile Preferences
          </h3>
        </div>
        
        {loading ? (
          <div className="flex items-center justify-center p-8">
            <Loader2 size={24} className="animate-spin text-indigo-400" />
          </div>
        ) : (
          <div className="p-4 space-y-4">
            {/* Locations */}
            <div>
              <label className="text-xs text-slate-400 mb-2 block flex items-center gap-2">
                <MapPin size={14} /> Preferred Locations (comma-separated)
              </label>
              <input
                type="text"
                value={preferences['career_pref_locations']?.value as string || ''}
                onChange={e => handleUpdate('career_pref_locations', e.target.value)}
                placeholder="e.g., San Francisco, Remote, Seattle"
                className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
              />
            </div>

            {/* Interest Areas */}
            <div>
              <label className="text-xs text-slate-400 mb-2 block flex items-center gap-2">
                <Globe size={14} /> Interest Areas (comma-separated)
              </label>
              <input
                type="text"
                value={preferences['career_pref_interest_areas']?.value as string || ''}
                onChange={e => handleUpdate('career_pref_interest_areas', e.target.value)}
                placeholder="e.g., Machine Learning, NLP, Agentic AI"
                className="w-full rounded-lg bg-white/5 border border-white/10 px-3 py-2 text-sm text-slate-100 outline-none focus:border-indigo-400"
              />
            </div>

            {/* Rankings */}
            <div>
              <label className="text-xs text-slate-400 mb-2 block flex items-center gap-2">
                <Briefcase size={14} /> Ranking Weights
              </label>
              <p className="text-xs text-slate-400 mb-2">See /career/ranking/weights for current values</p>
            </div>
          </div>
        )}
      </div>

      {/* Profile Section */}
      <div className="rounded-xl border border-white/10 bg-[#0d1220]">
        <div className="p-4 border-b border-white/10">
          <h3 className="font-medium flex items-center gap-2">
            <ShieldCheck size={18} className="text-emerald-400" /> Profile Status
          </h3>
        </div>
        <div className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-slate-300">Verified Facts Tracked</span>
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">Live</span>
          </div>
          <button className="w-full px-3 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5 flex items-center justify-center gap-2">
            <Download size={14} /> Export Verified Profile
          </button>
          <button className="w-full px-3 py-2 rounded-lg border border-white/10 text-sm text-slate-300 hover:bg-white/5 flex items-center justify-center gap-2">
            <Upload size={14} /> Import Resume (Deduplicates)
          </button>
        </div>
      </div>

      {/* App Settings */}
      <div className="rounded-xl border border-white/10 bg-[#0d1220]">
        <div className="p-4 border-b border-white/10">
          <h3 className="font-medium flex items-center gap-2">
            <Clock size={18} className="text-amber-400" /> Application Settings
          </h3>
        </div>
        <div className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-slate-300">Last Database Reset</span>
            <span className="text-xs text-slate-500">Never</span>
          </div>
          <button disabled={saving} className="px-3 py-2 rounded-lg bg-amber-500/20 text-amber-300 text-sm hover:bg-amber-500/30 flex items-center gap-1">
            <Loader2 size={14} className={saving ? 'animate-spin' : 'hidden'} />
            Reset Application Data
          </button>
        </div>
      </div>

      {/* Save confirmation */}
      {success && (
        <div className="fixed bottom-4 right-4 px-4 py-2 rounded-lg bg-emerald-500/20 text-emerald-300 text-sm flex items-center gap-2">
          <CheckCircle size={14} /> {success}
        </div>
      )}
    </div>
  )
}