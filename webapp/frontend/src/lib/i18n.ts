import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from '../../../locales/en.json'

// One JSON file per language in webapp/locales, read by the backend too (push
// notifications). A new file is picked up here without any code change; see
// docs/translating.md. English ships in the main bundle as the fallback, every
// other language is a chunk of its own that only its users download.
const files = import.meta.glob<{ default: object }>(
  ['../../../locales/*.json', '!../../../locales/en.json'])

const loaders = Object.fromEntries(
  Object.entries(files).map(([path, load]) => [path.replace(/^.*\/|\.json$/g, ''), load]),
)

const FALLBACK = 'en'
const CODES = [FALLBACK, ...Object.keys(loaders)]
const STORAGE_KEY = 'ringoff:language'

const base = (code: string) => code.toLowerCase().split('-')[0]

/** "de" → "Deutsch": the language's name in the language itself. */
function nativeName(code: string): string {
  try {
    const name = new Intl.DisplayNames([code], { type: 'language' }).of(code) ?? code
    return name.charAt(0).toLocaleUpperCase(code) + name.slice(1)
  } catch {
    return code
  }
}

export const LANGUAGES = CODES
  .map(code => ({ code, name: nativeName(code) }))
  .sort((a, b) => a.name.localeCompare(b.name))

/** The best available language for the browser's preferences, in their order. */
export function matchLanguage(preferred: readonly string[], available: string[]): string {
  for (const wanted of preferred) {
    const match = available.find(code => code.toLowerCase() === wanted.toLowerCase())
      ?? available.find(code => code.toLowerCase() === base(wanted))
      ?? available.find(code => base(code) === base(wanted))
    if (match) return match
  }
  return FALLBACK
}

/** The language picked in this browser, or '' to follow the browser. */
export function storedLanguage(): string {
  try {
    const code = localStorage.getItem(STORAGE_KEY) ?? ''
    return CODES.includes(code) ? code : ''
  } catch {
    return ''   // storage blocked
  }
}

async function activate(choice: string) {
  let code = choice || matchLanguage(navigator.languages, CODES)
  if (!i18n.hasResourceBundle(code, 'translation')) {
    try {
      i18n.addResourceBundle(code, 'translation', (await loaders[code]()).default)
    } catch (e) {
      // e.g. an old tab after an update: the chunk is gone. Stay readable.
      console.error(`Could not load language ${code}:`, e)
      code = FALLBACK
    }
  }
  await i18n.changeLanguage(code)
  document.documentElement.lang = code
}

/** '' goes back to following the browser. */
export async function setLanguage(choice: string) {
  try {
    if (choice) localStorage.setItem(STORAGE_KEY, choice)
    else localStorage.removeItem(STORAGE_KEY)
  } catch { /* storage blocked: applies until the page is reloaded */ }
  await activate(choice)
}

export async function initI18n() {
  await i18n.use(initReactI18next).init({
    lng: FALLBACK,
    fallbackLng: FALLBACK,
    resources: { en: { translation: en } },
    // An empty string in a half-finished translation means "not done yet".
    returnEmptyString: false,
    // {name} instead of {{name}}: the backend fills in the same placeholders.
    // React escapes, so i18next must not do it a second time.
    interpolation: { prefix: '{', suffix: '}', escapeValue: false },
  })
  await activate(storedLanguage())
}

/**
 * Locale for dates and numbers. Keeps the browser's region when it speaks the
 * chosen language: an English UI in an en-GB browser shows British dates.
 */
export function formatLocale(): string {
  return navigator.languages.find(l => base(l) === base(i18n.language)) ?? i18n.language
}

/** A text the backend sends as key plus values, next to its English wording. */
export interface ServerMessage {
  code: string
  params?: Record<string, string | number | ServerMessage>
}

export function translateMessage(message: ServerMessage | null | undefined, english: string): string {
  if (!message || !i18n.exists(message.code)) return english
  const params = Object.fromEntries(
    Object.entries(message.params ?? {}).map(([name, value]) =>
      [name, typeof value === 'object' ? translateMessage(value, value.code) : value]),
  )
  return (i18n.t as (key: string, values: object) => string)(message.code, params)
}

export default i18n
