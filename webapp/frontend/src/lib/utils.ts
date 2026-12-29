import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import i18n, { formatLocale } from '@/lib/i18n'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatRelativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return i18n.t('events.just_now')
  const relative = new Intl.RelativeTimeFormat(formatLocale(), { style: 'short' })
  if (mins < 60) return relative.format(-mins, 'minute')
  if (mins < 1440) return relative.format(-Math.floor(mins / 60), 'hour')
  return new Date(iso).toLocaleDateString(formatLocale())
}

export function formatBytes(bytes: number): string {
  const number = (value: number, digits: number) => value.toLocaleString(formatLocale(),
    { minimumFractionDigits: digits, maximumFractionDigits: digits })
  if (bytes < 1024 * 1024) return `${number(bytes / 1024, 0)} KB`
  return `${number(bytes / (1024 * 1024), 1)} MB`
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(formatLocale(), {
    month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}
