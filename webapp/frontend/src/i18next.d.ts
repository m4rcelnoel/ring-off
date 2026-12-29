import 'i18next'
import type en from '../../locales/en.json'

// Makes t('…') accept only keys that exist in en.json.
declare module 'i18next' {
  interface CustomTypeOptions {
    defaultNS: 'translation'
    resources: { translation: typeof en }
    interpolationPrefix: '{'
    interpolationSuffix: '}'
  }
}
