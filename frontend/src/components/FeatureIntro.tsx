import { useState, type ComponentType } from 'react';
import { useLocation } from 'react-router-dom';
import { IconArrowRight } from '@tabler/icons-react';
import { useI18n } from '../lib/i18n';

const KEY = (id: string) => `intro-seen:${id}`;

// First use of a feature: show the welcome screen until the user clicks « Commencer ».
// Arriving with a pre-filled request (home suggestion) skips it.
export function useIntro(id: string): [boolean, () => void] {
  const arrivedWithRequest = !!(useLocation().state as { question?: string } | null)?.question;
  const [show, setShow] = useState(() => {
    if (arrivedWithRequest) return false;
    try { return localStorage.getItem(KEY(id)) !== '1'; } catch { return false; }
  });
  const dismiss = () => {
    try { localStorage.setItem(KEY(id), '1'); } catch { /* ignore */ }
    setShow(false);
  };
  return [show, dismiss];
}

export default function FeatureIntro({ icon: Icon, title, sentence, onStart }: {
  icon: ComponentType<{ size?: number; stroke?: number }>; title: string; sentence: string; onStart: () => void;
}) {
  const { t } = useI18n();
  return (
    <section className="intro" aria-label={t('intro.aria', { title })}>
      <div className="intro-art" aria-hidden="true">
        <span className="intro-blob" />
        <span className="intro-card intro-card-a"><i /><i /><i /></span>
        <span className="intro-card intro-card-b"><i /><i /></span>
        <span className="intro-icon"><Icon size={40} stroke={1.5} /></span>
      </div>
      <h2>{title}</h2>
      <p>{sentence}</p>
      <button type="button" className="btn-gradient" onClick={onStart}>{t('intro.start')}<IconArrowRight size={18} stroke={1.5} /></button>
    </section>
  );
}
