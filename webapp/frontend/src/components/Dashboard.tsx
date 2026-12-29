import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Settings, RefreshCw, Wifi, WifiOff, Bell, PersonStanding, Video, X, Home } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Separator } from '@/components/ui/separator'
import CameraCard, { VideoPlayer } from '@/components/CameraCard'
import { useAspect } from '@/lib/aspect'
import ChimeCard from '@/components/ChimeCard'
import EventsFeed from '@/components/EventsFeed'
import HAPanel from '@/components/HAPanel'
import RecordingsPanel from '@/components/RecordingsPanel'
import SettingsSheet from '@/components/SettingsSheet'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { useEvents } from '@/hooks/useEvents'
import { api } from '@/lib/api'
import { translateMessage } from '@/lib/i18n'
import { APP_VERSION, APP_AUTHOR, APP_YEAR, APP_REPO } from '@/version'
import type { Camera, RingEvent } from '@/types'

type SidebarTab = 'events' | 'recordings' | 'ha'

// Columns follow the space and the number of cameras, not the window width.
// Fixed lg:3 / xl:4 columns ignored the 20rem sidebar and left two cameras as
// 256px tiles next to empty tracks. auto-fit lets the cameras that exist share
// the row (two get half each), while four still fit side by side on a wide
// screen. min(100%, …) keeps a single column from overflowing small phones.
const CAMERA_GRID =
  'grid items-start gap-4 grid-cols-[repeat(auto-fit,minmax(min(100%,340px),1fr))]'

const SIDEBAR_TABS = [
  { key: 'events',     label: 'dashboard.tab_events',     icon: Bell },
  { key: 'recordings', label: 'dashboard.tab_recordings', icon: Video },
  { key: 'ha',         label: 'dashboard.tab_ha',         icon: Home },
] as const

interface Toast { id: string; event: RingEvent; camera?: Camera }

export default function Dashboard() {
  const { t } = useTranslation()
  const [cameraList, setCameraList] = useState<Camera[]>([])
  // `t` changes with the language, and placeholder names have to follow it.
  const cameras = useMemo(
    () => cameraList.map(c => ({ ...c, name: translateMessage(c.name_message, c.name) })),
    [cameraList, t])
  const [loadingCams, setLoadingCams] = useState(true)
  const [camerasError, setCamerasError] = useState<string | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [expandedCamera, setExpandedCamera] = useState<Camera | null>(null)
  const [sidebarTab, setSidebarTab] = useState<SidebarTab>('events')
  // Below lg the sidebar has no room; its panels open full-screen instead.
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false)

  const openMobilePanel = (tab: SidebarTab) => {
    setSidebarTab(tab)
    setMobilePanelOpen(true)
  }
  const toastTimers = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map())

  const { events, deviceStates, connected } = useEvents((ev) => {
    const camera = cameras.find(c => c.id === ev.device_id || c.stream === ev.device_id || c.device_id === ev.device_id)
    const toast: Toast = { id: ev.id, event: ev, camera }
    setToasts(t => [toast, ...t].slice(0, 5))
    const timer = setTimeout(() => removeToast(ev.id), 5000)
    toastTimers.current.set(ev.id, timer)
  })

  const removeToast = (id: string) => {
    setToasts(t => t.filter(t => t.id !== id))
    const timer = toastTimers.current.get(id)
    if (timer) { clearTimeout(timer); toastTimers.current.delete(id) }
  }

  const loadCameras = async () => {
    setLoadingCams(true)
    try {
      setCameraList(await api.get<Camera[]>('/api/cameras'))
      setCamerasError(null)
    }
    catch (e) {
      // Not "no cameras": the list could not be loaded at all. Saying "is
      // ring-mqtt running?" here sent people to the wrong service.
      setCamerasError(e instanceof Error ? e.message : String(e))
    }
    finally { setLoadingCams(false) }
  }

  useEffect(() => { loadCameras() }, [])

  const cameraDeviceState = (camera: Camera) =>
    camera.device_id ? deviceStates[camera.device_id] : undefined

  const chimes = Object.values(deviceStates).filter(d => d.type === 'chime')

  return (
    <div className="flex h-screen h-[100dvh] flex-col">

      {/* Header */}
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-border bg-card/80 backdrop-blur px-4 lg:px-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary/10">
            <div className="h-3 w-3 rounded-full bg-primary" />
          </div>
          <span className="font-semibold text-base tracking-tight">Ring Off</span>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground mr-2">
            {connected
              ? <><Wifi className="h-3.5 w-3.5 text-emerald-400" /><span className="text-emerald-400">{t('common.live')}</span></>
              : <><WifiOff className="h-3.5 w-3.5" /><span>{t('dashboard.offline')}</span></>
            }
          </div>
          <Button size="icon" variant="ghost" className="h-8 w-8" onClick={loadCameras} title={t('dashboard.refresh')}>
            <RefreshCw className="h-4 w-4" />
          </Button>
          <Button size="icon" variant="ghost" className="h-8 w-8" onClick={() => setSettingsOpen(true)} title={t('dashboard.settings')}>
            <Settings className="h-4 w-4" />
          </Button>
        </div>
      </header>

      {/* Main layout */}
      <div className="flex flex-1 overflow-hidden">

        {/* Camera grid */}
        <main className="flex-1 overflow-y-auto p-4 pb-24 lg:p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-semibold text-sm text-muted-foreground uppercase tracking-widest">{t('dashboard.cameras')}</h2>
            <span className="text-xs text-muted-foreground">{t('dashboard.device_count', { count: cameras.length })}</span>
          </div>

          {loadingCams ? (
            <div className={CAMERA_GRID}>
              <Skeleton className="aspect-video rounded-xl" />
              <Skeleton className="aspect-video rounded-xl" />
            </div>
          ) : camerasError ? (
            <div role="alert" className="flex flex-col items-center justify-center h-48 text-muted-foreground gap-3 text-center">
              <span className="text-sm">{t('dashboard.load_failed', { reason: camerasError })}</span>
              <Button size="sm" variant="outline" onClick={loadCameras}>
                <RefreshCw className="h-3.5 w-3.5 mr-1.5" /> {t('common.try_again')}
              </Button>
            </div>
          ) : cameras.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-48 text-muted-foreground gap-2">
              <span className="text-sm">{t('dashboard.no_cameras')}</span>
            </div>
          ) : (
            <div className={CAMERA_GRID}>
              {cameras.map(cam => (
                <CameraCard
                  key={cam.id}
                  camera={cam}
                  onExpand={setExpandedCamera}
                  deviceState={cameraDeviceState(cam)}
                />
              ))}
            </div>
          )}

          {/* Chimes section */}
          {chimes.length > 0 && (
            <div className="mt-8">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="font-semibold text-sm text-muted-foreground uppercase tracking-widest">{t('dashboard.chimes')}</h2>
                <span className="text-xs text-muted-foreground">{t('dashboard.device_count', { count: chimes.length })}</span>
              </div>
              <div className="rounded-xl border border-border bg-card overflow-hidden">
                {chimes.map((chime) => (
                  <ChimeCard
                    key={chime.id}
                    deviceState={chime}
                    name={t('devices.default_chime', { id: chime.id.slice(-4).toUpperCase() })}
                  />
                ))}
              </div>
            </div>
          )}
        </main>

        {/* Sidebar */}
        <aside className="hidden lg:flex w-80 shrink-0 flex-col border-l border-border overflow-hidden">

          <SidebarTabBar tab={sidebarTab} onSelect={setSidebarTab} />
          <div className="flex-1 overflow-y-auto">
            <SidebarContent tab={sidebarTab} events={events} cameras={cameras} />
          </div>

          {/* Footer */}
          <div className="shrink-0 px-4 py-3 border-t border-border">
            <a href={APP_REPO} target="_blank" rel="noopener noreferrer"
              className="text-[10px] text-muted-foreground/50 hover:text-muted-foreground transition-colors block leading-relaxed">
              {APP_VERSION} · © {APP_YEAR} {APP_AUTHOR}
            </a>
            <p className="text-[10px] text-muted-foreground/30 leading-relaxed mt-0.5">
              {t('dashboard.powered_by', { projects: 'ring-mqtt · go2rtc · FastAPI · React' })}
            </p>
          </div>
        </aside>
      </div>

      {/* Mobile: bottom navigation. Without it, phones had no way to reach
          events or recordings — the sidebar is hidden below lg. */}
      <nav className="lg:hidden fixed inset-x-0 bottom-0 z-30 flex border-t border-border bg-card/95 backdrop-blur pb-[env(safe-area-inset-bottom)]">
        {SIDEBAR_TABS.map(tab => (
          <button
            key={tab.key}
            onClick={() => openMobilePanel(tab.key)}
            className="flex-1 flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium text-muted-foreground active:text-foreground"
          >
            <tab.icon className="h-5 w-5" />
            {t(tab.label)}
            {tab.key === 'events' && events.length > 0 && (
              <span className="sr-only">({events.length})</span>
            )}
          </button>
        ))}
      </nav>

      <Sheet open={mobilePanelOpen} onOpenChange={setMobilePanelOpen}>
        <SheetContent className="lg:hidden" aria-describedby={undefined}>
          <div className="flex h-14 shrink-0 items-center border-b border-border px-4 pr-12">
            <SheetTitle className="text-base">Ring Off</SheetTitle>
          </div>
          <SidebarTabBar tab={sidebarTab} onSelect={setSidebarTab} />
          <div className="flex-1 overflow-y-auto pb-[env(safe-area-inset-bottom)]">
            <SidebarContent tab={sidebarTab} events={events} cameras={cameras} />
          </div>
          <div className="shrink-0 px-4 py-3 border-t border-border text-[10px] text-muted-foreground/50">
            {APP_VERSION} · © {APP_YEAR} {APP_AUTHOR}
          </div>
        </SheetContent>
      </Sheet>

      {/* Camera fullscreen modal */}
      {expandedCamera && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4 animate-fade-in"
          onClick={() => setExpandedCamera(null)}>
          <div className="w-full max-w-4xl rounded-xl overflow-hidden border border-border bg-black"
            onClick={e => e.stopPropagation()}>
            <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-card">
              <span className="font-medium text-sm">{expandedCamera.name}</span>
              <Button size="icon" variant="ghost" className="h-7 w-7" title={t('common.close')} onClick={() => setExpandedCamera(null)}>
                <X className="h-4 w-4" />
              </Button>
            </div>
            <ExpandedVideo stream={expandedCamera.stream} />
          </div>
        </div>
      )}

      {/* Toast notifications */}
      <div className="fixed bottom-20 right-4 lg:bottom-4 z-40 flex flex-col gap-2 items-end">
        {toasts.map(toast => {
          const isPerson = toast.event.kind === 'motion' && toast.event.person_detected
          return (
            <div key={toast.id}
              className={`flex items-center gap-3 rounded-xl border px-4 py-3 shadow-2xl bg-card min-w-[240px] animate-fade-in cursor-pointer ${
                toast.event.kind === 'motion' ? 'border-amber-500/30' : 'border-emerald-500/30'
              }`}
              onClick={() => removeToast(toast.id)}>
              <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
                toast.event.kind === 'motion' ? 'bg-amber-500/10 text-amber-400' : 'bg-emerald-500/10 text-emerald-400'
              }`}>
                {toast.event.kind === 'motion' ? <PersonStanding className="h-4 w-4" /> : <Bell className="h-4 w-4" />}
              </div>
              <div className="flex-1">
                <p className="text-sm font-medium">{toast.camera?.name ?? toast.event.device_id}</p>
                <p className="text-xs text-muted-foreground">
                  {toast.event.kind === 'motion'
                    ? isPerson ? t('events.person') : t('events.motion')
                    : t('events.ding')}
                </p>
              </div>
            </div>
          )
        })}
      </div>

      <SettingsSheet
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        onCamerasChanged={loadCameras}
      />
    </div>
  )
}


/**
 * The expanded player keeps the camera's own shape, but a square feed at
 * max-w-4xl would be taller than most screens — so it is capped at 80vh and
 * narrows to match instead of stretching.
 */
function ExpandedVideo({ stream }: { stream: string }) {
  const aspect = useAspect(stream)
  return (
    <div className="mx-auto max-w-full"
      style={{ aspectRatio: aspect, width: `min(100%, calc(80vh * ${aspect}))` }}>
      <VideoPlayer streamName={stream} />
    </div>
  )
}


function SidebarTabBar({ tab, onSelect }: { tab: SidebarTab; onSelect: (tab: SidebarTab) => void }) {
  const { t } = useTranslation()
  return (
    <div className="flex shrink-0 border-b border-border">
      {SIDEBAR_TABS.map(item => (
        <button
          key={item.key}
          onClick={() => onSelect(item.key)}
          className={`flex-1 flex items-center justify-center gap-1.5 px-3 py-2.5 text-xs font-medium transition-colors border-b-2 ${
            tab === item.key
              ? 'border-primary text-foreground'
              : 'border-transparent text-muted-foreground hover:text-foreground'
          }`}
        >
          <item.icon className="h-3.5 w-3.5" />
          {t(item.label)}
        </button>
      ))}
    </div>
  )
}

function SidebarContent({ tab, events, cameras }: {
  tab: SidebarTab
  events: RingEvent[]
  cameras: Camera[]
}) {
  if (tab === 'events') return <EventsFeed events={events} cameras={cameras} />
  if (tab === 'recordings') return <RecordingsPanel cameras={cameras} />
  return <HAPanel />
}
