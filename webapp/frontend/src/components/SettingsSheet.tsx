import { useEffect, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import { Loader2, CheckCircle2, LogOut } from 'lucide-react'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Separator } from '@/components/ui/separator'
import { Badge } from '@/components/ui/badge'
import { NativeSelect } from '@/components/ui/native-select'
import LanguageSelect from '@/components/LanguageSelect'
import CameraEditor from '@/components/CameraEditor'
import { api } from '@/lib/api'
import { LANGUAGES } from '@/lib/i18n'
import type { Settings } from '@/types'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCamerasChanged?: () => void
}

export default function SettingsSheet({ open, onOpenChange, onCamerasChanged }: Props) {
  const { t } = useTranslation()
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
        notify_language:           settings.notify_language || undefined,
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
      setError(e instanceof Error ? e.message : t('common.save_failed'))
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
      setPwError(e instanceof Error ? e.message : t('settings.password_failed'))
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
          <SheetTitle>{t('settings.title')}</SheetTitle>
        </SheetHeader>

        <div className="px-6 pb-6 space-y-6 mt-2">

          {/* Language */}
          <div className="space-y-2">
            <Label htmlFor="ui-language">{t('common.language')}</Label>
            <LanguageSelect id="ui-language" />
            <p className="text-xs text-muted-foreground">{t('settings.language_hint')}</p>
          </div>

          <Separator />

          {/* Ring Account */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">{t('settings.ring_account')}</h3>
            <div className="flex items-center justify-between rounded-lg border border-border bg-accent/30 px-4 py-3">
              <div>
                <p className="text-sm font-medium">{t('settings.status')}</p>
                <p className="text-xs text-muted-foreground mt-0.5">{t('settings.token_stored')}</p>
              </div>
              <Badge variant="success">{t('settings.connected')}</Badge>
            </div>
            <Button variant="outline" size="sm" className="w-full" onClick={rerunSetup}>
              {t('settings.rerun_setup')}
            </Button>
            <p className="text-xs text-muted-foreground">
              {t('settings.rerun_setup_hint')}
            </p>
          </div>

          <Separator />

          {/* Cameras */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">{t('settings.cameras')}</h3>
            <p className="text-xs text-muted-foreground">
              {t('settings.cameras_hint')}
            </p>
            {open && <CameraEditor confirmInline onSaved={onCamerasChanged} />}
          </div>

          <Separator />

          {/* Recording */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">{t('settings.recording')}</h3>
            <p className="text-xs text-muted-foreground">{t('settings.recording_hint')}</p>

            <div className="space-y-3">
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">{t('settings.record_motion')}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">{t('settings.record_motion_hint')}</p>
                </div>
                <Switch
                  aria-label={t('settings.record_motion')}
                  checked={settings?.record_motion ?? true}
                  onCheckedChange={v => toggle('record_motion', v)}
                />
              </div>

              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">{t('settings.record_ding')}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">{t('settings.record_ding_hint')}</p>
                </div>
                <Switch
                  aria-label={t('settings.record_ding')}
                  checked={settings?.record_ding ?? true}
                  onCheckedChange={v => toggle('record_ding', v)}
                />
              </div>

              <div className="flex items-center justify-between gap-4 rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">{t('settings.record_sound')}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">{t('settings.record_sound_hint')}</p>
                </div>
                <Switch
                  aria-label={t('settings.record_sound')}
                  checked={settings?.record_audio ?? true}
                  onCheckedChange={v => toggle('record_audio', v)}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="duration">{t('settings.duration')}</Label>
                <Input
                  id="duration"
                  type="number"
                  min={10}
                  max={300}
                  value={settings?.record_duration ?? 60}
                  onChange={e => setSettings(s => s ? { ...s, record_duration: parseInt(e.target.value) || 60 } : s)}
                />
                <p className="text-xs text-muted-foreground">{t('settings.duration_hint')}</p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="retention">{t('settings.retention')}</Label>
                <Input
                  id="retention"
                  type="number"
                  min={0}
                  value={settings?.retention_days ?? 30}
                  onChange={e => setSettings(s => s ? { ...s, retention_days: parseInt(e.target.value) || 0 } : s)}
                />
                <p className="text-xs text-muted-foreground">
                  {t('settings.retention_hint')}
                </p>
              </div>
            </div>
          </div>

          <Separator />

          {/* Notifications */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">{t('settings.notifications')}</h3>
            <p className="text-xs text-muted-foreground">
              <Trans i18nKey="settings.notifications_hint"
                components={{ strong: <strong className="font-medium text-foreground" /> }} />
            </p>

            <div className="space-y-2">
              <Label htmlFor="notify-url">{t('settings.notify_url')}</Label>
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

            <div className="space-y-2">
              <Label htmlFor="notify-language">{t('settings.notify_language')}</Label>
              {/* Never chosen: the server sends English. */}
              <NativeSelect id="notify-language" value={settings?.notify_language || 'en'}
                onChange={e => setSettings(s => s ? { ...s, notify_language: e.target.value } : s)}>
                {LANGUAGES.map(l => <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>)}
              </NativeSelect>
              <p className="text-xs text-muted-foreground">{t('settings.notify_language_hint')}</p>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <p className="text-sm font-medium">{t('settings.notify_motion')}</p>
                <Switch
                  aria-label={t('settings.notify_motion')}
                  checked={settings?.notify_on_motion ?? true}
                  onCheckedChange={v => toggle('notify_on_motion', v)}
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <p className="text-sm font-medium">{t('settings.notify_ding')}</p>
                <Switch
                  aria-label={t('settings.notify_ding')}
                  checked={settings?.notify_on_ding ?? true}
                  onCheckedChange={v => toggle('notify_on_ding', v)}
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
                <div>
                  <p className="text-sm font-medium">{t('settings.notify_battery')}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">{t('settings.notify_battery_hint')}</p>
                </div>
                <Switch
                  aria-label={t('settings.notify_battery')}
                  checked={settings?.notify_on_low_battery ?? true}
                  onCheckedChange={v => toggle('notify_on_low_battery', v)}
                />
              </div>
              {settings?.notify_on_low_battery && (
                <div className="space-y-2 pl-1">
                  <Label htmlFor="battery-threshold">{t('settings.battery_threshold')}</Label>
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
                  <p className="text-sm font-medium">{t('settings.notify_offline')}</p>
                  <p className="text-xs text-muted-foreground mt-0.5">{t('settings.notify_offline_hint')}</p>
                </div>
                <Switch
                  aria-label={t('settings.notify_offline')}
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
              <Label htmlFor="ha-url">{t('settings.ha_url')}</Label>
              <Input id="ha-url" type="url" placeholder="http://homeassistant.local:8123"
                value={haUrl} onChange={e => setHaUrl(e.target.value)} />
            </div>

            <div className="space-y-2">
              <Label htmlFor="ha-token">{t('settings.ha_token')}</Label>
              <Input id="ha-token" type="password"
                placeholder={settings?.ha_token_set && !haUrlChanged ? t('settings.ha_token_saved') : t('settings.ha_token_placeholder')}
                value={haToken} onChange={e => setHaToken(e.target.value)} />
              <p className="text-xs text-muted-foreground">
                {settings?.ha_token_set && haUrlChanged && !haToken
                  ? t('settings.ha_token_url_changed')
                  : t('settings.ha_token_hint')}
              </p>
            </div>

            <div className="space-y-2">
              <Label htmlFor="ha-filter">{t('settings.ha_filter')}</Label>
              <Input id="ha-filter" placeholder="ring, doorbell"
                value={settings?.ha_entity_filter ?? ''}
                onChange={e => setSettings(s => s ? { ...s, ha_entity_filter: e.target.value } : s)} />
              <p className="text-xs text-muted-foreground">
                <Trans i18nKey="settings.ha_filter_hint"
                  components={{ code: <code className="text-foreground" /> }} />
              </p>
            </div>
          </div>

          {error && (
            <p className="text-sm text-destructive bg-destructive/10 rounded-lg px-3 py-2">{error}</p>
          )}

          <Button className="w-full" onClick={save} disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin" />}
            {saved && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
            {saved ? t('common.saved') : saving ? t('common.saving') : t('settings.save')}
          </Button>

          <Separator />

          {/* App Authentication */}
          <div className="space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">{t('settings.access')}</h3>
            <p className="text-xs text-muted-foreground">
              {t('settings.access_hint')}
            </p>

            <div className="flex items-center justify-between rounded-lg border border-border bg-accent/30 px-4 py-3">
              <div>
                <p className="text-sm font-medium">{t('settings.password_protection')}</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {settings?.app_password_set ? t('settings.password_set') : t('settings.password_not_set')}
                </p>
              </div>
              <Badge variant={settings?.app_password_set ? 'success' : 'secondary'}>
                {settings?.app_password_set ? t('settings.enabled') : t('settings.disabled')}
              </Badge>
            </div>

            {settings?.app_password_set && (
              <div className="space-y-2">
                <Label htmlFor="current-password">{t('settings.current_password')}</Label>
                <Input
                  id="current-password"
                  type="password"
                  placeholder={t('settings.current_password_placeholder')}
                  value={currentPassword}
                  onChange={e => setCurrentPassword(e.target.value)}
                />
              </div>
            )}

            <div className="space-y-2">
              <Label htmlFor="app-password">{t('settings.new_password')}</Label>
              <Input
                id="app-password"
                type="password"
                placeholder={settings?.app_password_set ? t('settings.new_password_blank') : t('settings.new_password_placeholder')}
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
              {pwSaved ? t('common.saved') : settings?.app_password_set ? t('settings.update_password') : t('settings.set_password')}
            </Button>

            {settings?.app_password_set && (
              <Button variant="ghost" className="w-full text-muted-foreground" onClick={logout}>
                <LogOut className="h-4 w-4" />
                {t('settings.logout')}
              </Button>
            )}
          </div>

        </div>
      </SheetContent>
    </Sheet>
  )
}
