import { useEffect, useRef } from 'react';
import { IconChevronLeft, IconChevronRight, IconX } from '@tabler/icons-react';
import type { ThumbModel } from '../../lib/thumbModel';
import SlideThumb from './SlideThumb';
import { useI18n } from '../../lib/i18n';

type Props = { models: ThumbModel[]; index: number; onIndex: (i: number) => void; onClose: () => void };

// Full-screen preview: arrows on the keyboard, mouse wheel, Escape. Focus goes to the close button and comes back when it closes.
export default function SlidePreview({ models, index, onIndex, onClose }: Props) {
  const { t } = useI18n();
  const closeBtn = useRef<HTMLButtonElement>(null);
  const last = useRef(0);
  const n = models.length;
  const go = (i: number) => onIndex(Math.min(Math.max(i, 0), n - 1));

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    closeBtn.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = prev; opener?.focus?.(); };
  }, []);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
      else if (e.key === 'ArrowRight' || e.key === 'ArrowDown' || e.key === 'PageDown') { e.preventDefault(); go(index + 1); }
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp' || e.key === 'PageUp') { e.preventDefault(); go(index - 1); }
      else if (e.key === 'Home') { e.preventDefault(); go(0); }
      else if (e.key === 'End') { e.preventDefault(); go(n - 1); }
      else if (e.key === 'Tab') {                         // the dialog keeps the focus inside its three buttons
        const f = Array.from(document.querySelectorAll<HTMLElement>('.sp-dialog button:not(:disabled)'));
        if (!f.length) return;
        const first = f[0], lastEl = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); lastEl.focus(); }
        else if (!e.shiftKey && document.activeElement === lastEl) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  });

  const m = models[index];
  if (!m) return null;
  return (
    <div className="sp-scrim" onClick={onClose} onWheel={e => {
      const now = Date.now();
      if (now - last.current < 250 || Math.abs(e.deltaY) < 8) return;
      last.current = now; go(index + (e.deltaY > 0 ? 1 : -1));
    }}>
      <div className="sp-dialog" role="dialog" aria-modal="true" aria-label={t('sp.dialog', { i: index + 1, n })} onClick={e => e.stopPropagation()}>
        <div className="sp-top">
          <span className="sp-count" aria-live="polite">{index + 1} / {n}{m.title ? ` · ${m.title}` : ''}</span>
          <button ref={closeBtn} type="button" className="sp-btn" onClick={onClose} aria-label={t('sp.close')}><IconX size={20} stroke={1.5} aria-hidden="true" /></button>
        </div>
        <div className="sp-stage">
          <button type="button" className="sp-btn sp-nav" onClick={() => go(index - 1)} disabled={index === 0} aria-label={t('sp.prev')}><IconChevronLeft size={24} stroke={1.5} aria-hidden="true" /></button>
          <div className="sp-slide"><SlideThumb model={m} label={t('sp.slide', { i: index + 1, title: m.title || t('sp.untitled') })} /></div>
          <button type="button" className="sp-btn sp-nav" onClick={() => go(index + 1)} disabled={index === n - 1} aria-label={t('sp.next')}><IconChevronRight size={24} stroke={1.5} aria-hidden="true" /></button>
        </div>
      </div>
    </div>
  );
}
