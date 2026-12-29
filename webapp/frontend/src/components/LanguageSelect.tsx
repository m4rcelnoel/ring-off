import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Languages } from 'lucide-react'
import { NativeSelect } from '@/components/ui/native-select'
import { LANGUAGES, setLanguage, storedLanguage } from '@/lib/i18n'
import { cn } from '@/lib/utils'

/** Language of the UI in this browser, shared by login, wizard and settings. */
export default function LanguageSelect({ id, className }: { id?: string; className?: string }) {
  const { t } = useTranslation()
  const [choice, setChoice] = useState(storedLanguage)

  return (
    <div className={cn('relative', className)}>
      <Languages className="pointer-events-none absolute left-3 z-10 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
      <NativeSelect
        id={id}
        aria-label={t('common.language')}
        className="pl-9"
        value={choice}
        onChange={e => { setChoice(e.target.value); void setLanguage(e.target.value) }}
      >
        <option value="">{t('common.browser_language')}</option>
        {LANGUAGES.map(l => <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>)}
      </NativeSelect>
    </div>
  )
}
