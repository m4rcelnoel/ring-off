import { useEffect, useState } from 'react'
import { Loader2, CheckCircle2, LogOut } from 'lucide-react'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Separator } from '@/components/ui/separator'
import { Badge } from '@/components/ui/badge'
import CameraEditor from '@/components/CameraEditor'
import { api } from '@/lib/api'
import type { Settings } from '@/types'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCamerasChanged?: () => void
}

export default function SettingsSheet({ open, onOpenChange, onCamerasChanged }: Props) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [haUrl, setHaUrl] = useState('')
  const [haToken, setHaToken] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [pwError, setPwError] = useState('')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [pwSaving, setPwSaving] = useState(false)
  const [pwSaved, setPwSaved] = useState(false)

  const normUrl = (u: string) => u.trim().replace(/\/+$/, '')
  const haUrlChanged = settings != null && normUrl(haUrl) !== normUrl(settings.ha_url ?? '')

  useEffect(() => {
    if (!open) return
    api.get<Settings>('/api/settings').then(s => {
      setSettings(s)
      setHaUrl(s.ha_url)
    })
  }, [open])

  async function save() {
    if (!settings) return
    setSaving(true); setError(''); setSaved(false)
    try {
      await api.post('/api/settings', {
        ha_url:                    haUrl,
        ha_token:                  haToken || undefined,
        record_motion:             settings.record_motion,
        record_ding:               settings.record_ding,
        record_audio:              settings.record_audio,
        record_duration:           settings.record_duration,
        retention_days:            settings.retention_days,
        notify_url:                settings.notify_url,
        notify_on_motion:          settings.notify_on_motion,
        notify_on_ding:            settings.notify_on_ding,
        notify_on_low_battery:     settings.notify_on_low_battery,
        low_battery_threshold:     settings.low_battery_threshold,
        notify_on_connection_lost: settings.notify_on_connection_lost,
        ha_entity_filter:          settings.ha_entity_filter,
      })
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  async function rerunSetup() {
    await api.post('/api/setup/reset', {})
    location.reload()   // App re-reads /api/setup/state and shows the wizard
  }

  async function savePassword() {
    setPwSaving(true); setPwError('')
    try {
      await api.post('/api/app/set-password', {
        password: newPassword,
        current_password: currentPassword,
      })
      setNewPassword(''); setCurrentPassword('')
      setPwSaved(true)
      setTimeout(() => setPwSaved(false), 2000)
      if (settings) setSettings({ ...settings, app_password_set: Boolean(newPassword) })
    } catch (e) {
      setPwError(e instanceof Error ? e.message : 'Could not change the password')
    } finally {
      setPwSaving(false)
    }
  }

  async function logout() {
    try { await api.post('/api/app/logout', {}) } catch { /* reload shows the truth */ }
    location.reload()
  }

  const toggle = (key: 'record_motion' | 'record_ding' | 'record_audio' | 'notify_on_motion' | 'notify_on_ding' | 'notify_on_low_battery' | 'notify_on_connection_lost', val: boolean) =>
    setSettings(s => s ? { ...s, [key]: val } : s)

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="overflow-y-auto">
        <SheetHeader>
          <SheetTitle>Settings</SheetTitle>
        </SheetHeader>

        <div className="px-6 pb-6 space-y-6 mt-2">

          {/* Ring Account */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Ring Account</h3>
            <div className="flex items-center justify-between rounded-lg border border-border bg-accent/30 px-4 py-3">
              <div>
                <p className="text-sm font-medium">Status</p>
                <p className="text-xs text-muted-foreground mt-0.5">Token stored in ring-mqtt config</p>
              </div>
              <Badge variant="success">Connected</Badge>
            </div>
            <Button variant="outline" size="sm" className="w-full" onClick={rerunSetup}>
              Run setup again
            </Button>
            <p className="text-xs text-muted-foreground">
              Re-checks your services, lets you sign in to Ring again, and re-scans for devices.
            </p>
          </div>

          <Separator />

          {/* Cameras */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Cameras</h3>
            <p className="text-xs text-muted-foreground">
              Rename a camera or switch it off. A switched-off camera is gone from the dashboard and no longer logs, pushes or records events. Changes apply immediately — no restart, no re-running setup.
            </p>
            {open && <CameraEditor confirmInline onSaved={onCamerasChanged} />}
          </div>

          <Separator />

          {/* Recording */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Video Recording</h3>
            <p className="text-xs text-muted-foreground">Automatically record a video clip when events occur</p>

            <div className="space-y-3">
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">Record on Motion</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Save a clip when motion is detected</p>
                </div>
                <Switch
                  checked={settings?.record_motion ?? true}
                  onCheckedChange={v => toggle('record_motion', v)}
                />
              </div>

              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">Record on Doorbell</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Save a clip when the doorbell is pressed</p>
                </div>
                <Switch
                  checked={settings?.record_ding ?? true}
                  onCheckedChange={v => toggle('record_ding', v)}
                />
              </div>

              <div className="flex items-center justify-between gap-4 rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">Record Sound</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Applies to new clips. Recording audio may be restricted where you live — check your local laws.</p>
                </div>
                <Switch
                  aria-label="Record Sound"
                  checked={settings?.record_audio ?? true}
                  onCheckedChange={v => toggle('record_audio', v)}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="duration">Clip Duration (seconds)</Label>
                <Input
                  id="duration"
                  type="number"
                  min={10}
                  max={300}
                  value={settings?.record_duration ?? 60}
                  onChange={e => setSettings(s => s ? { ...s, record_duration: parseInt(e.target.value) || 60 } : s)}
                />
                <p className="text-xs text-muted-foreground">How long to record after an event (10–300 s)</p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="retention">Clip Retention (days)</Label>
                <Input
                  id="retention"
                  type="number"
                  min={0}
                  value={settings?.retention_days ?? 30}
                  onChange={e => setSettings(s => s ? { ...s, retention_days: parseInt(e.target.value) || 0 } : s)}
                />
                <p className="text-xs text-muted-foreground">
                  Automatically delete recordings older than this many days. Set to 0 to keep forever.
                </p>
              </div>
            </div>
          </div>

          <Separator />

          {/* Notifications */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Push Notifications</h3>
            <p className="text-xs text-muted-foreground">
              Send a push notification on events. Compatible with{' '}
              <span className="font-medium text-foreground">ntfy.sh</span> and{' '}
              <span className="font-medium text-foreground">Gotify</span>.
            </p>

            <div className="space-y-2">
              <Label htmlFor="notify-url">Notification URL</Label>
              <Input
                id="notify-url"
                type="url"
                placeholder="https://ntfy.sh/your-topic"
                value={settings?.notify_url ?? ''}
                onChange={e => setSettings(s => s ? { ...s, notify_url: e.target.value } : s)}
              />
              <p className="text-xs text-muted-foreground">
                ntfy.sh: <code className="text-foreground">https://ntfy.sh/your-topic</code>
                {' · '}Gotify: <code className="text-foreground">https://gotify.host/message?token=TOKEN</code>
              </p>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <p className="text-sm font-medium">Notify on Motion</p>
                <Switch
                  checked={settings?.notify_on_motion ?? true}
                  onCheckedChange={v => toggle('notify_on_motion', v)}
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <p className="text-sm font-medium">Notify on Doorbell</p>
                <Switch
                  checked={settings?.notify_on_ding ?? true}
                  onCheckedChange={v => toggle('notify_on_ding', v)}
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">Notify on Low Battery</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Alert when a device battery drops below the threshold</p>
                </div>
                <Switch
                  checked={settings?.notify_on_low_battery ?? true}
                  onCheckedChange={v => toggle('notify_on_low_battery', v)}
                />
              </div>
              {settings?.notify_on_low_battery && (
                <div className="space-y-2 pl-1">
                  <Label htmlFor="battery-threshold">Low Battery Threshold (%)</Label>
                  <Input
                    id="battery-threshold"
                    type="number"
                    min={1}
                    max={100}
                    value={settings?.low_battery_threshold ?? 20}
                    onChange={e => setSettings(s => s ? { ...s, low_battery_threshold: parseInt(e.target.value) || 20 } : s)}
                  />
                </div>
              )}
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">Notify on Connection Lost</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Alert when a device goes offline</p>
                </div>
                <Switch
                  checked={settings?.notify_on_connection_lost ?? true}
                  onCheckedChange={v => toggle('notify_on_connection_lost', v)}
                />
              </div>
            </div>
          </div>

          <Separator />

          {/* Home Assistant */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Home Assistant</h3>

            <div className="space-y-2">
              <Label htmlFor="ha-url">URL</Label>
              <Input id="ha-url" type="url" placeholder="http://homeassistant.local:8123"
                value={haUrl} onChange={e => setHaUrl(e.target.value)} />
            </div>

            <div className="space-y-2">
              <Label htmlFor="ha-token">Long-Lived Access Token</Label>
              <Input id="ha-token" type="password"
                placeholder={settings?.ha_token_set && !haUrlChanged ? '(saved — enter new to update)' : 'Paste token here'}
                value={haToken} onChange={e => setHaToken(e.target.value)} />
              <p className="text-xs text-muted-foreground">
                {settings?.ha_token_set && haUrlChanged && !haToken
                  ? 'The saved token is only sent to the URL it was entered for. Enter it again for the new URL.'
                  : 'Create one in HA → Profile → Long-Lived Access Tokens'}
              </p>
            </div>

            <div className="space-y-2">
              <Label htmlFor="ha-filter">Entity Filter</Label>
              <Input id="ha-filter" placeholder="ring, doorbell"
                value={settings?.ha_entity_filter ?? ''}
                onChange={e => setSettings(s => s ? { ...s, ha_entity_filter: e.target.value } : s)} />
              <p className="text-xs text-muted-foreground">
                Comma-separated terms matched against entity ids and friendly names.
                Leave blank for <code className="text-foreground">ring, doorbell</code> —
                add your own language's words if your entities are not named in English.
              </p>
            </div>
          </div>

          {error && (
            <p className="text-sm text-destructive bg-destructive/10 rounded-lg px-3 py-2">{error}</p>
          )}

          <Button className="w-full" onClick={save} disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            {saved && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
            {saved ? 'Saved!' : saving ? 'Saving…' : 'Save Settings'}
          </Button>

          <Separator />

          {/* App Authentication */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">App Access</h3>
            <p className="text-xs text-muted-foreground">
              Password-protect this dashboard. Leave blank to remove the password.
            </p>

            <div className="flex items-center justify-between rounded-lg border border-border bg-accent/30 px-4 py-3">
              <div>
                <p className="text-sm font-medium">Password Protection</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {settings?.app_password_set ? 'A password is set' : 'No password set'}
                </p>
              </div>
              <Badge variant={settings?.app_password_set ? 'success' : 'secondary'}>
                {settings?.app_password_set ? 'Enabled' : 'Disabled'}
              </Badge>
            </div>

            {settings?.app_password_set && (
              <div className="space-y-2">
                <Label htmlFor="current-password">Current Password</Label>
                <Input
                  id="current-password"
                  type="password"
                  placeholder="Required to change or remove"
                  value={currentPassword}
                  onChange={e => setCurrentPassword(e.target.value)}
                />
              </div>
            )}

            <div className="space-y-2">
              <Label htmlFor="app-password">New Password</Label>
              <Input
                id="app-password"
                type="password"
                placeholder={settings?.app_password_set ? '(blank removes the password)' : 'Set a password…'}
                value={newPassword}
                onChange={e => setNewPassword(e.target.value)}
              />
            </div>

            {pwError && (
              <p className="text-sm text-destructive bg-destructive/10 rounded-lg px-3 py-2">{pwError}</p>
            )}

            <Button variant="outline" className="w-full" onClick={savePassword}
              disabled={pwSaving || (Boolean(settings?.app_password_set) && !currentPassword)}>
              {pwSaving && <Loader2 className="h-4 w-4 animate-spin" />}
              {pwSaved && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
              {pwSaved ? 'Saved!' : settings?.app_password_set ? 'Update Password' : 'Set Password'}
            </Button>

            {settings?.app_password_set && (
              <Button variant="ghost" className="w-full text-muted-foreground" onClick={logout}>
                <LogOut className="h-4 w-4" />
                Log out of this browser
              </Button>
            )}
          </div>

        </div>
      </SheetContent>
    </Sheet>
  )
}
