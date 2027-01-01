import type { ServerMessage } from '@/lib/i18n'

export interface Camera {
  id: string
  name: string
  /** Set while the name is only a placeholder nobody has chosen. */
  name_message?: ServerMessage | null
  stream: string
  device_id?: string | null
  has_snapshot?: boolean
}

export interface DeviceState {
  id: string
  type: 'camera' | 'chime'
  location_id: string
  battery_level?: number | null
  firmware?: string | null
  last_update?: string | null
  wifi_network?: string | null
  wifi_signal?: number | null
}

export type DeviceStates = Record<string, DeviceState>

export interface RingEvent {
  id: string
  device_id: string
  location_id: string
  kind: 'motion' | 'ding'
  timestamp: string
  person_detected?: boolean
}

export interface Clip {
  device_id: string
  filename: string
  path: string
  size: number
  created: string
  kind: 'motion' | 'ding'
}

export interface HAEntity {
  entity_id: string
  state: string
  attributes: { friendly_name?: string; [key: string]: unknown }
}

export interface Settings {
  ha_url: string
  ha_token_set: boolean
  record_motion: boolean
  record_ding: boolean
  record_audio: boolean
  record_duration: number
  retention_days: number
  notify_url: string
  /** '' until someone has chosen one. */
  notify_language: string
  notify_on_motion: boolean
  notify_on_ding: boolean
  notify_on_low_battery: boolean
  low_battery_threshold: number
  notify_on_connection_lost: boolean
  ha_entity_filter: string
  /** go2rtc streams that are not from Ring. Saved with the camera list. */
  show_other_cameras: boolean
  app_password_set: boolean
}

export interface Status {
  ring_configured: boolean
  ha_configured: boolean
}

export interface AppStatus {
  auth_required: boolean
  authenticated: boolean
}

export interface SetupState {
  complete: boolean
  ring_authenticated: boolean
  app_password_set: boolean
  cameras_found: number
}

export interface PreflightCheck {
  key: string
  label: string
  label_message: ServerMessage
  ok: boolean
  required: boolean
  hint: string | null
  hint_message: ServerMessage | null
}

export interface Preflight {
  ok: boolean
  checks: PreflightCheck[]
}

export interface DiscoveredDevice {
  device_id: string
  name: string
  /** Set while the name is only a placeholder nobody has chosen. */
  name_message?: ServerMessage | null
  enabled?: boolean
  battery_level?: number | null
  wifi_signal?: number | null
  has_snapshot: boolean
}

export interface Discovered {
  ring_authenticated: boolean
  mqtt_connected: boolean
  cameras: DiscoveredDevice[]
  chimes: DiscoveredDevice[]
}
