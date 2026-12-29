import { useCallback, useEffect, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import {
  Check, X, Loader2, Circle, AlertTriangle, RefreshCw, Video, Bell,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { NativeSelect } from '@/components/ui/native-select'
import LanguageSelect from '@/components/LanguageSelect'
import RingAuthForm from '@/components/RingAuthForm'
import CameraEditor from '@/components/CameraEditor'
import { api } from '@/lib/api'
import i18n, { LANGUAGES, translateMessage, type ServerMessage } from '@/lib/i18n'
import type { Discovered, Preflight, PreflightCheck, Settings } from '@/types'

type Step = 'preflight' | 'ring' | 'discovery' | 'cameras' | 'alerts' | 'done'

const STEPS = [
  { key: 'preflight', label: 'setup.step_checks' },
  { key: 'ring',      label: 'setup.step_ring' },
  { key: 'discovery', label: 'setup.step_devices' },
  { key: 'cameras',   label: 'setup.step_cameras' },
  { key: 'alerts',    label: 'setup.step_alerts' },
  { key: 'done',      label: 'setup.step_finish' },
] as const satisfies readonly { key: Step; label: string }[]

interface Props {
  onFinished: () => void
  ringAlreadyAuthenticated: boolean
}

export default function SetupWizard({ onFinished, ringAlreadyAuthenticated }: Props) {
  const { t } = useTranslation()
  const [step, setStep] = useState<Step>(ringAlreadyAuthenticated ? 'discovery' : 'preflight')

  const finish = async (password: string) => {
    if (password) {
      await api.post('/api/app/set-password', { password })
      // Log straight in, otherwise the very next request is blocked by the
      // password we just set and setup can never be marked complete.
      await api.post('/api/app/login', { password })
    }
    await api.post('/api/setup/complete', {})
    onFinished()
  }

  const stepIndex = STEPS.findIndex(s => s.key === step)

  return (
    <div className="min-h-screen flex items-center justify-center p-6 bg-[radial-gradient(ellipse_at_50%_-20%,rgba(99,102,241,0.15),transparent_60%)]">
      <div className="w-full max-w-lg space-y-6">

        <div className="flex flex-col items-center gap-3">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-primary/10 border border-primary/20">
            <Circle className="h-7 w-7 text-primary" strokeWidth={1.5} />
          </div>
          <div className="text-center">
            <h1 className="text-2xl font-semibold tracking-tight">{t('setup.title')}</h1>
            <p className="text-sm text-muted-foreground mt-1">
              {t('setup.subtitle')}
            </p>
          </div>
        </div>

        {/* Step indicator. Phones only have room for the current step's name. */}
        <ol className="flex items-center justify-center gap-1 sm:gap-2">
          {STEPS.map((s, i) => (
            <li key={s.key} className="relative flex items-center gap-1 sm:gap-2">
              <span className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-medium transition-colors ${
                i < stepIndex ? 'bg-primary/20 text-primary'
                  : i === stepIndex ? 'bg-primary text-primary-foreground'
                  : 'bg-muted text-muted-foreground'
              }`}>
                {i < stepIndex ? <Check className="h-3 w-3" /> : i + 1}
              </span>
              <span className={`text-xs ${i === stepIndex ? 'text-foreground' : 'sr-only sm:not-sr-only text-muted-foreground'}`}>
                {t(s.label)}
              </span>
              {i < STEPS.length - 1 && <span className="w-2 sm:w-4 h-px bg-border" />}
            </li>
          ))}
        </ol>

        <div className="rounded-xl border border-border bg-card p-6 shadow-2xl">
          {step === 'preflight' && <PreflightStep onNext={() => setStep('ring')} />}
          {step === 'ring' && <RingStep onNext={() => setStep('discovery')} />}
          {step === 'discovery' && <DiscoveryStep onNext={() => setStep('cameras')} />}
          {step === 'cameras' && <CameraStep onNext={() => setStep('alerts')} />}
          {step === 'alerts' && <AlertsStep onNext={() => setStep('done')} />}
          {step === 'done' && <DoneStep onFinish={finish} />}
        </div>

        <LanguageSelect className="mx-auto w-52" />
      </div>
    </div>
  )
}

// ── Step 1: preflight ─────────────────────────────────────────────────────────

function CheckRow({ check }: { check: PreflightCheck }) {
  const { t } = useTranslation()
  const failedButOptional = !check.ok && !check.required
  return (
    <div className="rounded-lg border border-border px-4 py-3">
      <div className="flex items-center gap-3">
        <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full ${
          check.ok ? 'bg-emerald-500/10 text-emerald-400'
            : failedButOptional ? 'bg-amber-500/10 text-amber-400'
            : 'bg-destructive/10 text-destructive'
        }`}>
          {check.ok ? <Check className="h-3 w-3" />
            : failedButOptional ? <AlertTriangle className="h-3 w-3" />
            : <X className="h-3 w-3" />}
        </span>
        <span className="text-sm font-medium flex-1">{translateMessage(check.label_message, check.label)}</span>
        {failedButOptional && <span className="text-[10px] uppercase tracking-wide text-amber-400">{t('setup.optional')}</span>}
      </div>
      {check.hint && <p className="text-xs text-muted-foreground mt-2 pl-8 leading-relaxed">{translateMessage(check.hint_message, check.hint)}</p>}
    </div>
  )
}

function PreflightStep({ onNext }: { onNext: () => void }) {
  const { t } = useTranslation()
  const [result, setResult] = useState<Preflight | null>(null)
  const [checking, setChecking] = useState(false)

  const run = useCallback(async () => {
    setChecking(true)
    try { setResult(await api.get<Preflight>('/api/setup/preflight')) }
    finally { setChecking(false) }
  }, [])

  useEffect(() => { run() }, [run])

  if (!result) {
    return (
      <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> {t('setup.checking')}
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-medium">{t('setup.checks_title')}</h2>
        <p className="text-xs text-muted-foreground mt-1">
          {t('setup.checks_text')}
        </p>
      </div>
      <div className="space-y-2">
        {result.checks.map(c => <CheckRow key={c.key} check={c} />)}
      </div>
      <div className="flex gap-2">
        <Button variant="outline" onClick={run} disabled={checking} className="flex-1">
          {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
          {t('setup.recheck')}
        </Button>
        <Button onClick={onNext} disabled={!result.ok} className="flex-1">{t('common.continue')}</Button>
      </div>
      {!result.ok && (
        <p className="text-xs text-muted-foreground text-center">
          {t('setup.checks_failed')}
        </p>
      )}
    </div>
  )
}

// ── Step 2: Ring account ──────────────────────────────────────────────────────

function RingStep({ onNext }: { onNext: () => void }) {
  const { t } = useTranslation()
  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-medium">{t('setup.ring_title')}</h2>
        <p className="text-xs text-muted-foreground mt-1">
          {t('setup.ring_text')}
        </p>
      </div>
      <RingAuthForm onSuccess={onNext} />
    </div>
  )
}

// ── Step 3: discovery ─────────────────────────────────────────────────────────

function DiscoveryStep({ onNext }: { onNext: () => void }) {
  const { t } = useTranslation()
  const [found, setFound] = useState<Discovered | null>(null)
  const [waited, setWaited] = useState(0)

  useEffect(() => {
    let cancelled = false
    const poll = async () => {
      try {
        const data = await api.get<Discovered>('/api/setup/discovered')
        if (!cancelled) setFound(data)
      } catch { /* keep polling — ring-mqtt is probably still restarting */ }
    }
    poll()
    const timer = setInterval(() => { setWaited(w => w + 2); poll() }, 2000)
    return () => { cancelled = true; clearInterval(timer) }
  }, [])

  const cameras = found?.cameras ?? []
  const chimes = found?.chimes ?? []
  const nothingYet = cameras.length === 0 && chimes.length === 0

  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-medium">{t('setup.devices_title')}</h2>
        <p className="text-xs text-muted-foreground mt-1">
          {t('setup.devices_text')}
        </p>
      </div>

      {nothingYet ? (
        <div className="flex flex-col items-center justify-center gap-3 py-8 text-center">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          <p className="text-sm text-muted-foreground">{t('setup.devices_waiting')}</p>
          <p className="text-xs text-muted-foreground/70 max-w-xs leading-relaxed">
            {t('setup.devices_waiting_hint')}
          </p>
          {waited >= 90 && (
            <p className="text-xs text-amber-400 max-w-xs leading-relaxed">
              <Trans i18nKey="setup.devices_slow" components={{ code: <code /> }} />
            </p>
          )}
        </div>
      ) : (
        <div className="space-y-2">
          {cameras.map(d => (
            <div key={d.device_id} className="flex items-center gap-3 rounded-lg border border-border px-4 py-3">
              <Video className="h-4 w-4 text-primary shrink-0" />
              <span className="text-sm font-medium flex-1">{translateMessage(d.name_message, d.name)}</span>
              {d.battery_level != null && (
                <span className="text-xs text-muted-foreground">{d.battery_level}%</span>
              )}
            </div>
          ))}
          {chimes.map(d => (
            <div key={d.device_id} className="flex items-center gap-3 rounded-lg border border-border px-4 py-3">
              <Bell className="h-4 w-4 text-muted-foreground shrink-0" />
              <span className="text-sm font-medium flex-1">{translateMessage(d.name_message, d.name)}</span>
            </div>
          ))}
          <p className="text-xs text-muted-foreground pt-1">
            {t('setup.devices_found', {
              devices: [
                t('setup.camera_count', { count: cameras.length }),
                ...(chimes.length > 0 ? [t('setup.chime_count', { count: chimes.length })] : []),
              ].join(', '),
            })}
          </p>
        </div>
      )}

      <Button onClick={onNext} className="w-full" disabled={nothingYet}>{t('common.continue')}</Button>
    </div>
  )
}

// ── Step 4: name the cameras ──────────────────────────────────────────────────

function CameraStep({ onNext }: { onNext: () => void }) {
  const { t } = useTranslation()
  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-medium">{t('setup.cameras_title')}</h2>
        <p className="text-xs text-muted-foreground mt-1">
          {t('setup.cameras_text')}
        </p>
      </div>
      <CameraEditor onSaved={onNext} />
    </div>
  )
}

// ── Step 5: recording and alerts ──────────────────────────────────────────────

interface TestResult { ok: boolean; detail: string; detail_message?: ServerMessage | null }

function AlertsStep({ onNext }: { onNext: () => void }) {
  const { t } = useTranslation()
  const [settings, setSettings] = useState<Settings | null>(null)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<TestResult | null>(null)

  useEffect(() => {
    api.get<Settings>('/api/settings').then(s =>
      // Push texts start out in the language the wizard is read in, until the
      // user has picked one.
      setSettings({ ...s, notify_language: s.notify_language || i18n.language }))
  }, [])

  const patch = (change: Partial<Settings>) =>
    setSettings(s => (s ? { ...s, ...change } : s))

  async function test() {
    setTesting(true); setTestResult(null)
    try {
      setTestResult(await api.post<TestResult>(
        '/api/setup/test-notification', {
          notify_url: settings?.notify_url ?? '',
          notify_language: settings?.notify_language,
        }))
    } catch (e) {
      setTestResult({ ok: false, detail: e instanceof Error ? e.message : t('setup.test_failed') })
    } finally {
      setTesting(false)
    }
  }

  async function save() {
    if (!settings) return
    setSaving(true)
    try {
      await api.post('/api/settings', {
        ha_url: settings.ha_url,
        record_motion: settings.record_motion,
        record_ding: settings.record_ding,
        record_audio: settings.record_audio,
        record_duration: settings.record_duration,
        retention_days: settings.retention_days,
        notify_url: settings.notify_url,
        notify_language: settings.notify_language,
        notify_on_motion: settings.notify_on_motion,
        notify_on_ding: settings.notify_on_ding,
        notify_on_low_battery: settings.notify_on_low_battery,
        low_battery_threshold: settings.low_battery_threshold,
        notify_on_connection_lost: settings.notify_on_connection_lost,
      })
      onNext()
    } finally {
      setSaving(false)
    }
  }

  if (!settings) {
    return (
      <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> {t('common.loading')}
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-medium">{t('setup.alerts_title')}</h2>
        <p className="text-xs text-muted-foreground mt-1">
          {t('setup.alerts_text')}
        </p>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
          <div>
            <p className="text-sm font-medium">{t('settings.record_motion')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{t('settings.record_motion_hint')}</p>
          </div>
          <Switch aria-label={t('settings.record_motion')} checked={settings.record_motion}
            onCheckedChange={v => patch({ record_motion: v })} />
        </div>
        <div className="flex items-center justify-between rounded-lg border border-border px-4 py-3">
          <div>
            <p className="text-sm font-medium">{t('settings.record_ding')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{t('settings.record_ding_hint')}</p>
          </div>
          <Switch aria-label={t('settings.record_ding')} checked={settings.record_ding}
            onCheckedChange={v => patch({ record_ding: v })} />
        </div>
        <div className="flex items-center justify-between gap-4 rounded-lg border border-border px-4 py-3">
          <div>
            <p className="text-sm font-medium">{t('settings.record_sound')}</p>
            <p className="text-xs text-muted-foreground mt-0.5">{t('setup.record_sound_hint')}</p>
          </div>
          <Switch aria-label={t('settings.record_sound')} checked={settings.record_audio}
            onCheckedChange={v => patch({ record_audio: v })} />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <Label htmlFor="w-duration" className="text-xs">{t('setup.clip_length')}</Label>
          <Input id="w-duration" type="number" min={10} max={300} className="h-8"
            value={settings.record_duration}
            onChange={e => patch({ record_duration: parseInt(e.target.value) || 60 })} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="w-retention" className="text-xs">{t('setup.keep_for')}</Label>
          <Input id="w-retention" type="number" min={0} className="h-8"
            value={settings.retention_days}
            onChange={e => patch({ retention_days: parseInt(e.target.value) || 0 })} />
        </div>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="w-notify" className="text-xs">{t('setup.notify_url')}</Label>
        <Input id="w-notify" type="url" placeholder="https://ntfy.sh/your-topic" className="h-8"
          value={settings.notify_url}
          onChange={e => { patch({ notify_url: e.target.value }); setTestResult(null) }} />
        <p className="text-[10px] text-muted-foreground">
          {t('setup.notify_hint')}
        </p>
        <div className="space-y-1.5 py-1.5">
          <Label htmlFor="w-notify-language" className="text-xs">{t('settings.notify_language')}</Label>
          <NativeSelect id="w-notify-language" className="h-8" value={settings.notify_language}
            onChange={e => { patch({ notify_language: e.target.value }); setTestResult(null) }}>
            {LANGUAGES.map(l => <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>)}
          </NativeSelect>
        </div>
        <Button type="button" variant="outline" size="sm" className="w-full"
          disabled={testing || !settings.notify_url} onClick={test}>
          {testing && <Loader2 className="h-4 w-4 animate-spin" />}
          {t('setup.test_notification')}
        </Button>
        {testResult && (
          <p className={`text-xs rounded-md px-3 py-2 ${
            testResult.ok ? 'text-emerald-400 bg-emerald-500/10' : 'text-destructive bg-destructive/10'
          }`}>
            {testResult.ok ? t('setup.test_sent')
              : translateMessage(testResult.detail_message, testResult.detail)}
          </p>
        )}
      </div>

      <Button onClick={save} disabled={saving} className="w-full">
        {saving && <Loader2 className="h-4 w-4 animate-spin" />}
        {t('common.continue')}
      </Button>
    </div>
  )
}

// ── Step 6: password and finish ───────────────────────────────────────────────

function DoneStep({ onFinish }: { onFinish: (password: string) => Promise<void> }) {
  const { t } = useTranslation()
  const [password, setPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  async function done() {
    setSaving(true); setError('')
    try {
      await onFinish(password)
    } catch (e) {
      setError(e instanceof Error ? e.message : t('setup.finish_failed'))
      setSaving(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-center">
        <span className="flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-400">
          <Check className="h-6 w-6" />
        </span>
      </div>
      <div className="text-center">
        <h2 className="font-medium">{t('setup.finish_title')}</h2>
        <p className="text-xs text-muted-foreground mt-1 leading-relaxed">
          {t('setup.finish_text')}
        </p>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="w-password" className="text-xs">{t('setup.finish_password')}</Label>
        <Input id="w-password" type="password" placeholder={t('setup.finish_password_placeholder')} className="h-8"
          value={password} onChange={e => setPassword(e.target.value)} />
      </div>

      {error && <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>}

      <Button className="w-full" disabled={saving} onClick={done}>
        {saving && <Loader2 className="h-4 w-4 animate-spin" />}
        {password ? t('setup.finish_with_password') : t('setup.finish_without_password')}
      </Button>
    </div>
  )
}
