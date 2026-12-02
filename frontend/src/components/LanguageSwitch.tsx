import { IconLanguage } from '@tabler/icons-react';
import { LANGS, useI18n } from '../lib/i18n';

// FR | EN switch, shown on the access page and in the top bar of the app.
export default function LanguageSwitch({ className = '' }: { className?: string }) {
  const { lang, setLang, t } = useI18n();
  return (
    <div className={`lang-switch ${className}`} role="group" aria-label={t('lang.label')}>
      <IconLanguage size={16} stroke={1.5} aria-hidden="true" />
      {LANGS.map(l => (
        <button key={l.id} type="button" className={lang === l.id ? 'is-on' : ''} aria-pressed={lang === l.id} lang={l.id} title={l.name} aria-label={l.name} onClick={() => setLang(l.id)}>
          {l.label}
        </button>
      ))}
    </div>
  );
}
