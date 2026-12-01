import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { PROFILES, useProfile } from '../lib/profile';
import { SECTIONS } from '../lib/sections';
import { useAuth } from '../lib/auth';
import { useI18n } from '../lib/i18n';
import LanguageSwitch from './LanguageSwitch';
import {
  IconFileText,
  IconLogout,
  IconSettings,
  IconBell,
  IconSparkles,
  IconSelector,
  IconCheck,
  IconScale,
  IconShieldLock,
  IconMenu2,
  IconX,
} from '@tabler/icons-react';

// Browser tab title per page (keys of the dictionaries)
const PAGE_TITLES: Record<string, string> = {
  '/assistant': 'nav.assistant', '/successfactors': 'title.sap', '/controle-paie': 'nav.controle', '/reponse-salarie': 'nav.salarie',
  '/anomalies-dsn': 'nav.dsn', '/synthese-cloture': 'nav.synthese', '/cahier-de-recette': 'nav.recette', '/presentation': 'nav.workshop',
  '/conventions-boss': 'nav.boss', '/outils-controle': 'nav.outils', '/import': 'title.import', '/file': 'title.file', '/envoi': 'title.send',
  '/fiabilite': 'title.reliab', '/parametres': 'title.settings', '/parametres/securite': 'title.security',
};

const SUB = [
  { key: 'sub.import', to: '/import' },
  { key: 'sub.queue', to: '/file' },
  { key: 'sub.send', to: '/envoi' },
  { key: 'sub.reliab', to: '/fiabilite' },
];

function isCurrent(pathname: string, to: string): boolean {
  if (to === '/file') return pathname === '/file' || pathname.startsWith('/revue/');
  return pathname === to;
}

export default function Layout() {
  const { t } = useI18n();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const onSF = pathname === '/successfactors';
  // Mobile: the sidebar becomes a slide-in panel opened by a burger button
  const [navOpen, setNavOpen] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const burgerRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { setNavOpen(false); }, [pathname]);
  useEffect(() => {
    if (!navOpen) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setNavOpen(false); burgerRef.current?.focus(); } };
    document.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = prev; };
  }, [navOpen]);
  useEffect(() => {
    const key = pathname.startsWith('/revue/') ? 'title.review' : PAGE_TITLES[pathname];
    document.title = key ? `${t(key)} · HR Path AI` : 'HR Path AI';
  }, [pathname, t]);
  const { profile, setProfileId } = useProfile();
  const { logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => { if (profileRef.current && !profileRef.current.contains(e.target as Node)) setMenuOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenuOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [menuOpen]);

  // Profile switch: sidebar and page fade out (170 ms), the new profile is applied, then everything fades back in (~200 ms)
  const [fading, setFading] = useState(false);
  const fadeTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(fadeTimer.current), []);

  function chooseProfile(id: string) {
    setMenuOpen(false);
    if (id === profile.id || fading) return;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setProfileId(id); return; }
    setFading(true);
    fadeTimer.current = window.setTimeout(() => { setProfileId(id); setFading(false); }, 170);
  }
  const PAY_PAGES = SECTIONS.paie.slice(2).map(({ key, to, icon }) => ({ to, title: t(`nav.${key}`), icon }));   // after « Arrêts de travail » and « Conventions et BOSS »
  const inArrets = SUB.some(sub => isCurrent(pathname, sub.to));   // sub-menus show only inside « Arrêts de travail »

  return (
    <div className={`app-shell${fading ? ' is-switching' : ''}`}>
      <div className={`nav-scrim${navOpen ? ' is-open' : ''}`} onClick={() => setNavOpen(false)} aria-hidden="true" />
      <aside id="app-sidebar" className={`app-sidebar${navOpen ? ' is-open' : ''}`} aria-label={t('nav.aria')}>
        <button ref={closeRef} type="button" className="nav-close" onClick={() => { setNavOpen(false); burgerRef.current?.focus(); }} aria-label={t('menu.close')}><IconX size={20} stroke={1.5} /></button>
        <Link to="/assistant" className="app-brand" aria-label="HR Path AI">
          <img src="/hr-path-logo.svg" alt="HR Path" />
          <span className="app-brand-pill">AI</span>
        </Link>

        <nav className="app-nav" aria-label={t('nav.assistant.group')} style={{ marginBottom: 20 }}>
          <NavLink to="/assistant" end className={`app-nav-item${pathname === '/assistant' ? ' is-active-solid' : ''}`}>
            <IconSparkles size={20} stroke={1.5} />
            {t('nav.assistant')}
          </NavLink>
        </nav>

        {profile.section === 'conseil' && (<>
        <p className="app-eyebrow">{t('eyebrow.conseil')}</p>
        <nav className="app-nav" aria-label={t('eyebrow.conseil')} style={{ marginBottom: 20 }}>
          {SECTIONS.conseil.map(({ key, to, icon: Icon }) => (
            <NavLink key={to} to={to} className={`app-nav-item${pathname === to ? ' is-active-solid' : ''}`}>
              <Icon size={20} stroke={1.5} />
              {t(`nav.${key}`)}
            </NavLink>
          ))}
        </nav>

        </>)}

        {profile.section === 'paie' && (<>
        <p className="app-eyebrow">{t('eyebrow.paie')}</p>
        <nav className="app-nav" aria-label={t('eyebrow.paie')}>
          <NavLink to="/file" className={`app-nav-item${inArrets ? ' is-active' : ''}`} aria-current={inArrets ? 'true' : undefined}>
            <IconFileText size={20} stroke={1.5} />
            {t('nav.paie')}
          </NavLink>
          {inArrets && (
            <div className="app-subnav">
              {SUB.map(sub => (
                <NavLink
                  key={sub.to}
                  to={sub.to}
                  className={`app-subnav-item${isCurrent(pathname, sub.to) ? ' is-current' : ''}`}
                >
                  {t(sub.key)}
                </NavLink>
              ))}
            </div>
          )}
          <NavLink to="/conventions-boss" className={`app-nav-item${pathname === '/conventions-boss' ? ' is-active-solid' : ''}`}>
            <IconScale size={20} stroke={1.5} />
            {t('nav.boss')}
          </NavLink>
          {PAY_PAGES.map(({ to, title, icon: Icon }) => (
            <NavLink key={to} to={to} className={`app-nav-item${pathname === to ? ' is-active-solid' : ''}`}>
              <Icon size={20} stroke={1.5} />
              {title}
            </NavLink>
          ))}
        </nav>
        </>)}

        <div className="app-sidebar-foot">
          <div className="app-profile" ref={profileRef}>
            {menuOpen && (
              <div className="profile-menu" role="menu" aria-label={t('profile.menu.aria')}>
                <p className="profile-menu-title">{t('profile.menu.title')}</p>
                {PROFILES.map(p => (
                  <button
                    key={p.id}
                    type="button"
                    role="menuitemradio"
                    aria-checked={p.id === profile.id}
                    className={`profile-opt${p.id === profile.id ? ' is-on' : ''}`}
                    onClick={() => chooseProfile(p.id)}
                  >
                    <span className="app-avatar" data-tone={p.section} style={{ width: 32, height: 32, flexBasis: 32, fontSize: 12 }}>{p.initials}</span>
                    <span style={{ flex: 1, minWidth: 0 }}>
                      <b>{p.first}</b>
                      <small>{t(`role.${p.id}`)}</small>
                    </span>
                    {p.id === profile.id && <IconCheck size={18} stroke={1.5} />}
                  </button>
                ))}
              </div>
            )}
            <button
              type="button"
              className="app-user app-user-btn"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(o => !o)}
            >
              <div className="app-avatar" data-tone={profile.section}>{profile.initials}</div>
              <div style={{ flex: 1, minWidth: 0, textAlign: 'left' }}>
                <div className="app-user-name">{profile.first}</div>
                <div className="app-user-sub">{t(`role.${profile.id}`)}</div>
              </div>
              <IconSelector size={18} stroke={1.5} style={{ flex: '0 0 auto', color: 'var(--on-dark-faint)' }} />
            </button>
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
            <button
              type="button"
              className={`app-round-btn${pathname.startsWith('/parametres') ? ' is-active' : ''}`}
              title={t('btn.settings')}
              aria-label={t('btn.settings')}
              onClick={() => navigate('/parametres')}
            >
              <IconSettings size={20} stroke={1.5} />
            </button>
            <button type="button" className="app-round-btn" title={t('btn.logout')} aria-label={t('btn.logout')} onClick={() => { void logout(); }}>
              <IconLogout size={20} stroke={1.5} />
            </button>
            <button type="button" className="app-round-btn" title={t('btn.notifications')} aria-label={t('btn.notifications')}>
              <IconBell size={20} stroke={1.5} />
            </button>
          </div>
          <p className="powered-by">{t('powered')}</p>
        </div>
      </aside>

      <main className={`app-content${pathname === '/assistant' ? ' has-home-bg' : ''}`}>
        <header className="app-topbar">
          <button ref={burgerRef} type="button" className="m-burger" onClick={() => setNavOpen(true)} aria-label={t('menu.open')} aria-expanded={navOpen} aria-controls="app-sidebar">
            <IconMenu2 size={22} stroke={1.5} />
          </button>
          <img src="/hr-path-logo-dark.svg" alt="HR Path AI" className="m-brand" />
          <span id="topbar-slot" className="topbar-slot" />
          <LanguageSwitch className="topbar-lang" />
          <span className="hosting-badge">
            <IconShieldLock size={16} stroke={1.5} aria-hidden="true" />
            {t('hosting')}
          </span>
        </header>
        <div className="app-content-inner">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
