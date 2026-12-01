import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { IconEye, IconEyeOff, IconFlask, IconLock, IconShieldLock, IconSparkles, IconFileText, IconPresentation } from '@tabler/icons-react';
import { useAuth } from '../lib/auth';
import { useI18n } from '../lib/i18n';
import LanguageSwitch from '../components/LanguageSwitch';

const POINTS = [
  { icon: IconSparkles, k: 'lp.pt1' },
  { icon: IconFileText, k: 'lp.pt2' },
  { icon: IconPresentation, k: 'lp.pt3' },
];

// The server answers in French; these two messages are shown in the chosen language.
const SERVER_MESSAGES: Record<string, string> = {
  'Mot de passe incorrect.': 'lp.err.wrong',
  'Trop de tentatives. Patientez une minute avant de réessayer.': 'lp.err.brake',
  'Le serveur ne répond pas. Réessayez dans un instant.': 'lp.err.network',
  'Connexion impossible. Réessayez.': 'lp.err.generic',
};

// Landing page with the access form. Everything else of the app stays behind it.
export default function LandingPage() {
  const { state, login } = useAuth();
  const { t } = useI18n();
  const location = useLocation();
  const from = (location.state as { from?: { pathname: string; search?: string } } | null)?.from;
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { field.current?.focus(); }, []);
  useEffect(() => { document.title = `${t('lp.doctitle')} · HR Path AI`; }, [t]);

  if (state === 'in') return <Navigate to={from ? `${from.pathname}${from.search ?? ''}` : '/assistant'} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy || !password) return;
    setBusy(true); setError(null);
    const err = await login(password);
    setBusy(false);
    if (err) { setError(SERVER_MESSAGES[err] ? t(SERVER_MESSAGES[err]) : err); setPassword(''); field.current?.focus(); }
  }

  return (
    <main className="lp">
      <div className="lp-bg" aria-hidden="true" />
      <LanguageSwitch className="lp-lang" />
      <div className="lp-inner">
        <section className="lp-hero">
          <div className="lp-brand"><img src="/hr-path-logo-dark.svg" alt="HR Path" /><span className="app-brand-pill">AI</span></div>
          <h1>{t('lp.title.a')}<strong>{t('lp.title.b')}</strong></h1>
          <p className="lp-lead">{t('lp.lead')}</p>
          <ul className="lp-points">
            {POINTS.map(p => (
              <li key={p.k}>
                <span className="lp-pt-icon"><p.icon size={20} stroke={1.5} aria-hidden="true" /></span>
                <span><b>{t(`${p.k}.title`)}</b><small>{t(`${p.k}.text`)}</small></span>
              </li>
            ))}
          </ul>
        </section>

        <section className="lp-card" aria-labelledby={`${id}-t`}>
          <span className="lp-lock"><IconLock size={22} stroke={1.5} aria-hidden="true" /></span>
          <h2 id={`${id}-t`}>{t('lp.card.title')}</h2>
          <p className="lp-sub">{t('lp.card.sub')}</p>
          <form onSubmit={submit} noValidate>
            <label htmlFor={`${id}-pw`}>{t('lp.password')}</label>
            <div className={`lp-field${error ? ' is-error' : ''}`}>
              <input
                id={`${id}-pw`} ref={field} type={show ? 'text' : 'password'} value={password} autoComplete="current-password" spellCheck={false}
                aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-err` : undefined} maxLength={200}
                onChange={e => { setPassword(e.target.value); if (error) setError(null); }}
              />
              <button type="button" className="lp-eye" onClick={() => setShow(s => !s)} aria-label={show ? t('lp.hide') : t('lp.show')} aria-pressed={show}>
                {show ? <IconEyeOff size={18} stroke={1.5} aria-hidden="true" /> : <IconEye size={18} stroke={1.5} aria-hidden="true" />}
              </button>
            </div>
            <p id={`${id}-err`} className="lp-error" role="alert">{error}</p>
            <button type="submit" className="btn-gradient lp-submit" disabled={busy || !password}>{busy ? t('lp.checking') : t('lp.submit')}</button>
          </form>
          <p className="lp-foot"><IconShieldLock size={16} stroke={1.5} aria-hidden="true" />{t('lp.foot')}</p>
        </section>
      </div>
      <p className="lp-proto" role="note"><IconFlask size={16} stroke={1.5} aria-hidden="true" />{t('lp.proto')}</p>
    </main>
  );
}
