import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Bell, PersonStanding, Footprints, Trash2, Play, RefreshCw, Video } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { formatBytes, formatDate } from '@/lib/utils'
import type { Camera, Clip } from '@/types'

interface Props {
  cameras: Camera[]
}

interface VideoModalProps {
  clip: Clip
  cameraName: string
  onClose: () => void
}

function VideoModal({ clip, cameraName, onClose }: VideoModalProps) {
  const { t } = useTranslation()
  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl rounded-xl overflow-hidden border border-border bg-black"
        onClick={e => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-card">
          <div>
            <span className="font-medium text-sm">{cameraName}</span>
            <span className="text-xs text-muted-foreground ml-2">{clip.filename}</span>
          </div>
          <Button size="sm" variant="ghost" aria-label={t('common.close')} onClick={onClose}>✕</Button>
        </div>
        <video
          src={`/recordings/files/${clip.path}`}
          controls
          autoPlay
          // Any clip shape letterboxes instead of being forced into 16:9 (PR #3).
          className="w-full h-auto max-h-[80vh] object-contain bg-black"
        />
      </div>
    </div>
  )
}

export default function RecordingsPanel({ cameras }: Props) {
  const { t } = useTranslation()
  const [clips, setClips] = useState<Clip[]>([])
  const [loading, setLoading] = useState(true)
  const [playing, setPlaying] = useState<Clip | null>(null)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const cameraName = (device_id: string) =>
    cameras.find(c => c.device_id === device_id)?.name ?? device_id

  async function loadClips() {
    setLoading(true)
    try {
      const data = await api.get<Clip[]>('/api/recordings')
      setClips(data)
      setError(null)
    } catch (e) {
      setError(t('recordings.load_failed', { reason: e instanceof Error ? e.message : String(e) }))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { loadClips() }, [])

  async function deleteClip(clip: Clip) {
    if (!window.confirm(t('recordings.confirm_delete', { file: clip.filename }))) return
    const key = clip.path
    setDeleting(key)
    try {
      await api.delete(`/api/recordings/${clip.device_id}/${clip.filename}`)
      setClips(prev => prev.filter(c => c.path !== clip.path))
      setError(null)
    } catch (e) {
      // Used to be ignored: the clip simply stayed in the list, unexplained.
      setError(t('recordings.delete_failed',
        { file: clip.filename, reason: e instanceof Error ? e.message : String(e) }))
    } finally {
      setDeleting(null)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-40 text-muted-foreground text-sm">
        {t('recordings.loading')}
      </div>
    )
  }

  const errorBanner = error && (
    <div role="alert" className="mx-4 my-3 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
      {error}
    </div>
  )

  if (!clips.length) {
    if (errorBanner) return errorBanner
    return (
      <div className="flex flex-col items-center justify-center h-40 text-muted-foreground gap-2">
        <Video className="h-8 w-8 opacity-20" />
        <span className="text-sm">{t('recordings.empty')}</span>
      </div>
    )
  }

  return (
    <>
      {errorBanner}
      <div className="divide-y divide-border">
        {clips.map(clip => {
          const isPerson = clip.kind === 'motion' && clip.filename.includes('_motion')
          return (
            <div
              key={clip.path}
              className="flex items-center gap-3 px-4 py-3 hover:bg-accent/40 transition-colors group"
            >
              <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${
                clip.kind === 'motion'
                  ? 'bg-amber-500/10 text-amber-400'
                  : 'bg-emerald-500/10 text-emerald-400'
              }`}>
                {clip.kind === 'ding'
                  ? <Bell className="h-4 w-4" />
                  : <Footprints className="h-4 w-4" />
                }
              </div>

              <button className="flex-1 min-w-0 text-left" onClick={() => setPlaying(clip)}>
                <p className="text-sm font-medium truncate">{cameraName(clip.device_id)}</p>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {formatDate(clip.created)} · {formatBytes(clip.size)}
                </p>
              </button>

              {/* Hover-only on desktop. On touch screens there is no hover: the
                  buttons were invisible but still tappable, so a tap on the
                  right of a row could delete a clip unseen. */}
              <div className="flex items-center gap-1 transition-opacity lg:opacity-0 lg:group-hover:opacity-100 lg:focus-within:opacity-100 [@media(hover:none)]:opacity-100">
                <Button
                  size="icon"
                  variant="ghost"
                  className="h-7 w-7"
                  title={t('recordings.play')}
                  onClick={() => setPlaying(clip)}
                >
                  <Play className="h-3.5 w-3.5" />
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  className="h-7 w-7 text-destructive hover:text-destructive"
                  title={t('recordings.delete')}
                  disabled={deleting === clip.path}
                  onClick={() => deleteClip(clip)}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )
        })}
      </div>

      {playing && (
        <VideoModal
          clip={playing}
          cameraName={cameraName(playing.device_id)}
          onClose={() => setPlaying(null)}
        />
      )}
    </>
  )
}
