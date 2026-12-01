import { useEffect, useState } from 'react';
import { IconCopy, IconDownload, IconFolderOpen, IconPresentation, IconTrash } from '@tabler/icons-react';
import { actions, usePresentation, type LibraryItem } from '../../lib/presentationStore';
import SlideThumb from './SlideThumb';
import { useI18n } from '../../lib/i18n';

const fmtDate = (iso: string, locale: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString(locale, { day: 'numeric', month: 'long', year: 'numeric' });
};

// « Mes présentations »: what was generated in the last 30 days, with the cover, and the usual actions.
export default function LibraryScreen() {
  const { t, locale } = useI18n();
  const { library: lib } = usePresentation();
  const [confirm, setConfirm] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  useEffect(() => { void actions.loadLibrary(); }, []);

  const run = async (fn: () => Promise<string | null>) => { setMsg(null); const err = await fn(); if (err) setMsg(err); };
  const items = lib.items ?? [];

  const create = (
    <button type="button" className="btn-gradient" onClick={() => { actions.setTab('create'); }}><IconPresentation size={18} stroke={1.5} aria-hidden="true" />{t('lib.create')}</button>
  );

  if (lib.loading && lib.items === null) {
    return (
      <section aria-label={t('lib.title')} aria-busy="true">
        <ul className="lb-grid" aria-hidden="true">
          {[0, 1, 2].map(i => <li key={i} className="lb-card"><div className="rs-thumb is-grey" /><span className="pc-skel pc-skel-line w60" style={{ marginTop: 12 }} /><span className="pc-skel pc-skel-line w90" style={{ marginTop: 8 }} /></li>)}
        </ul>
      </section>
    );
  }
  if (lib.error && lib.items === null) {
    return (
      <section className="pc-panel" aria-label={t('lib.title')}>
        <p className="pay-status is-error" role="alert">{lib.error}</p>
        <div className="pc-bar"><button type="button" className="btn-secondary" onClick={() => { void actions.loadLibrary(); }}>{t('common.retry')}</button></div>
      </section>
    );
  }
  if (items.length === 0) {
    return (
      <section className="pc-empty lb-empty" aria-label={t('lib.title')}>
        <IconFolderOpen size={36} stroke={1.5} aria-hidden="true" />
        <h2>{t('lib.emptyTitle')}</h2>
        <p>{t('lib.emptyText')}</p>
        {create}
      </section>
    );
  }
  return (
    <section aria-label={t('lib.title')}>
      <div className="rs-head">
        <div><h2 className="rs-title">{t('lib.title')}</h2><p className="rs-sub">{t(items.length > 1 ? 'lib.count.many' : 'lib.count.one', { n: items.length })}</p></div>
        {create}
      </div>
      {(msg || lib.error) && (
        <div className="pay-status is-error" role="alert" style={{ flexWrap: 'wrap' }}>
          <span style={{ flex: 1, minWidth: 220 }}>{msg ?? lib.error}</span>
          <button type="button" className="btn-secondary" onClick={() => { setMsg(null); void actions.loadLibrary(); }}>{t('common.retry')}</button>
        </div>
      )}
      <ul className="lb-grid">
        {items.map((it: LibraryItem) => (
          <li key={it.id} className="lb-card">
            <div className="rs-thumb">{it.cover ? <SlideThumb model={it.cover} label={t('lib.cover', { title: it.title })} /> : null}</div>
            <h3 className="lb-title">{it.title || it.name}</h3>
            <p className="lb-meta">{fmtDate(it.updated ?? it.created, locale)} · {t(it.slides > 1 ? 'lib.slides.many' : 'lib.slides.one', { n: it.slides })}</p>
            {confirm === it.id ? (
              <div className="rs-inline" role="alert">
                <span>{t('lib.confirm', { title: it.title || it.name })}</span>
                <button type="button" className="btn-secondary" onClick={() => { setConfirm(null); void run(() => actions.deleteStored(it.id)); }}>{t('lib.delete')}</button>
                <button type="button" className="btn-secondary" onClick={() => setConfirm(null)}>{t('lib.keep')}</button>
              </div>
            ) : (
              <div className="lb-actions">
                <button type="button" className="btn-secondary" disabled={opening === it.id} onClick={async () => { setOpening(it.id); await run(() => actions.openPresentation(it.id)); setOpening(null); }}>
                  <IconFolderOpen size={16} stroke={1.5} aria-hidden="true" />{opening === it.id ? t('lib.opening') : t('lib.open')}
                </button>
                <button type="button" className="pc-icon-btn is-solid" aria-label={t('lib.dup.aria', { title: it.title || it.name })} title={t('lib.dup')} onClick={() => { void run(() => actions.duplicateStored(it.id)); }}><IconCopy size={16} stroke={1.5} aria-hidden="true" /></button>
                <a className="pc-icon-btn is-solid" href={`/api/presentation/${it.id}/file`} download={it.name} aria-label={t('lib.dl.aria', { title: it.title || it.name })} title={t('lib.dl')}><IconDownload size={16} stroke={1.5} aria-hidden="true" /></a>
                <button type="button" className="pc-icon-btn is-solid" aria-label={t('lib.del.aria', { title: it.title || it.name })} title={t('lib.delete')} onClick={() => setConfirm(it.id)}><IconTrash size={16} stroke={1.5} aria-hidden="true" /></button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {lib.loading && <p className="sr-only" role="status">{t('lib.refresh')}</p>}
    </section>
  );
}
