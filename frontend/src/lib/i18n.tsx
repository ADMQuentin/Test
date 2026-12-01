import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { fr } from './locales/fr';
import { en } from './locales/en';

// Interface language (French or English). The choice is kept in the browser; the first visit follows the browser language.
export type Lang = 'fr' | 'en';
export const LANGS: { id: Lang; label: string; name: string }[] = [
  { id: 'fr', label: 'FR', name: 'Français' },
  { id: 'en', label: 'EN', name: 'English' },
];
const DICT: Record<Lang, Record<string, string>> = { fr, en };
const KEY = 'ui-lang';

function initial(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === 'fr' || saved === 'en') return saved;
  } catch { /* storage unavailable */ }
  return typeof navigator !== 'undefined' && navigator.language?.toLowerCase().startsWith('en') ? 'en' : 'fr';
}

type Vars = Record<string, string | number>;

/** Same as `t`, outside React (stores, helpers): follows the language chosen in the browser. */
export function tr(key: string, vars?: Vars): string {
  return translate(initial(), key, vars);
}
type Ctx = { lang: Lang; setLang: (l: Lang) => void; t: (key: string, vars?: Vars) => string; locale: string };
// The default value keeps a component from crashing if it is ever rendered outside the provider
// (for example while hot reloading replaces the module): it then speaks the saved language, and the switch has no effect until a reload.
const FALLBACK: Ctx = { lang: 'fr', setLang: () => { /* no provider: nothing to update */ }, locale: 'fr-FR', t: (key, vars) => translate(initial(), key, vars) };
const I18nContext = createContext<Ctx>(FALLBACK);

export function translate(lang: Lang, key: string, vars?: Vars): string {
  const raw = DICT[lang][key] ?? DICT.fr[key] ?? key;
  return vars ? raw.replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? `{${k}}`)) : raw;
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initial);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try { localStorage.setItem(KEY, l); } catch { /* ignore */ }
  }, []);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  const value = useMemo<Ctx>(
    () => ({ lang, setLang, locale: lang === 'en' ? 'en-GB' : 'fr-FR', t: (key, vars) => translate(lang, key, vars) }),
    [lang, setLang],
  );
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): Ctx {
  return useContext(I18nContext);
}
