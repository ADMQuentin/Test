import { useEffect, useState } from 'react';
import { IconArrowBackUp, IconCopy, IconDownload, IconFileTypePdf, IconPencil, IconPlus, IconRefresh, IconSend, IconTrash, IconX } from '@tabler/icons-react';
import { actions, usePresentation } from '../../lib/presentationStore';
import SlideEditPanel from './SlideEditPanel';
import SlidePreview from './SlidePreview';
import SlideThumb from './SlideThumb';
import { useI18n } from '../../lib/i18n';

function Elapsed({ since }: { since: number }) {
  const { t } = useI18n();
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 500); return () => clearInterval(timer); }, []);
  const sec = Math.max(0, Math.round((now - since) / 1000));
  return <>{sec >= 60 ? t('time.minsec', { m: Math.floor(sec / 60), s: sec % 60 }) : t('time.sec', { s: sec })}</>;
}

// Screen 3, generation: grey thumbnails that fill in one by one as each slide is rendered. No full-screen spinner.
function Generating({ onRetry }: { onRetry: () => void }) {
  const { t } = useI18n();
  const { gen, plan } = usePresentation();
  if (!gen) return null;
  const titles = plan?.cards.filter(c => c.slide.type !== 'pending').map(c => String(c.slide.titre)) ?? [];
  return (
    <section aria-label={t('rs.genTitle')} aria-busy={!gen.error}>
      <div className="rs-head">
        <div>
          <h2 className="rs-title">{t('rs.genTitle')}</h2>
          <p className="rs-sub" role="status" aria-live="polite">{gen.error ? t('rs.stopped') : t('rs.progress', { done: gen.done, total: gen.total })}{!gen.error && <> · <Elapsed since={gen.startedAt} /></>}</p>
        </div>
      </div>
      {gen.error && (
        <div className="pay-status is-error" role="alert" style={{ flexWrap: 'wrap' }}>
          <span style={{ flex: 1, minWidth: 220 }}>{gen.error}</span>
          <button type="button" className="btn-secondary" onClick={() => actions.go('plan')}>{t('rs.backPlan')}</button>
          <button type="button" className="btn-secondary" onClick={onRetry}>{t('common.retry')}</button>
        </div>
      )}
      <ol className="rs-grid">
        {Array.from({ length: gen.total }, (_, i) => {
          const models = gen.models[i];
          return models ? models.map((m, j) => (
            <li key={`${i}-${j}`} className="rs-item is-filled">
              <div className="rs-thumb"><SlideThumb model={m} label={t('rs.slide', { i: i + 1 })} /></div>
              <p className="rs-cap"><b>{i + 1}</b><span>{m.title || titles[i] || ''}</span></p>
            </li>
          )) : (
            <li key={i} className="rs-item" aria-label={t('rs.waiting', { i: i + 1 })}>
              <div className="rs-thumb is-grey" />
              <p className="rs-cap"><b>{i + 1}</b><span>{titles[i] ?? ''}</span></p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function when(iso: string, locale: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const hm = d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? hm : `${d.toLocaleDateString(locale, { day: 'numeric', month: 'short' })} ${hm}`;
}

export default function ResultScreen({ onRetry }: { onRetry: () => void }) {
  const { t, locale } = useI18n();
  const st = usePresentation();
  const b = st.built;
  const [open, setOpen] = useState<number | null>(null);
  const [editIdx, setEditIdx] = useState<number | null>(null);
  const [regen, setRegen] = useState<number | null>(null);
  const [regenText, setRegenText] = useState('');
  const [del, setDel] = useState<number | null>(null);
  const [ask, setAsk] = useState('');
  const [lastAsk, setLastAsk] = useState('');
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfMsg, setPdfMsg] = useState<string | null>(null);

  if (st.gen) return <Generating onRetry={onRetry} />;
  if (!b) {
    return (
      <section className="pc-panel" aria-label={t('rs.done')}>
        {st.buildError && <p className="pay-status is-error" role="alert">{st.buildError}</p>}
        <p className="pay-status">{t('rs.none')}</p>
        <div className="pc-bar">
          <button type="button" className="btn-secondary" onClick={() => actions.go('plan')}>{t('rs.backPlan')}</button>
          <button type="button" className="btn-secondary" onClick={onRetry}>{t('common.retry')}</button>
        </div>
      </section>
    );
  }

  const busy = st.busyBuilt;
  const flat = b.groups.flatMap((g, gi) => g.map(model => ({ gi, model })));
  const previewModels = flat.map(f => f.model);

  async function pdf() {
    setPdfBusy(true); setPdfMsg(null);
    try {
      const r = await fetch(`/api/presentation/${b!.id}/pdf`);
      if (!r.ok) {
        const j = await r.json().catch(() => ({}));
        throw new Error(typeof j.detail === 'string' ? j.detail : t('rs.pdfErr'));
      }
      const name = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') ?? '')?.[1] ?? 'Presentation.pdf';
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (r.headers.get('X-PDF-Mode') === 'apercu') setPdfMsg(t('rs.pdfPreview'));
    } catch (e) {
      setPdfMsg(e instanceof Error ? e.message : t('rs.pdfErr'));
    } finally { setPdfBusy(false); }
  }

  const send = async (text: string) => {
    setLastAsk(text);
    if (await actions.adjustBuilt(text)) setAsk('');
  };

  return (
    <section aria-label={t('rs.done')}>
      <div className="rs-head">
        <div style={{ minWidth: 0 }}>
          <h2 className="rs-title">{b.name.replace(/\.pptx$/i, '').replace(/_/g, ' ')}</h2>
          <p className="rs-sub">{t(b.slides > 1 ? 'ps.n.many' : 'ps.n.one', { n: b.slides })}{b.corrections > 0 ? ` · ${t(b.corrections > 1 ? 'rs.corr.many' : 'rs.corr.one', { n: b.corrections })}` : ''}</p>
        </div>
        <div className="rs-actions">
          <a className="btn-gradient" href={`/api/presentation/${b.id}/file`} download={b.name}><IconDownload size={18} stroke={1.5} aria-hidden="true" />{t('rs.downloadPpt')}</a>
          <button type="button" className="btn-secondary" onClick={pdf} disabled={pdfBusy}><IconFileTypePdf size={18} stroke={1.5} aria-hidden="true" />{pdfBusy ? t('rs.pdfBusy') : t('rs.pdf')}</button>
          <button type="button" className="btn-secondary" onClick={() => { void actions.duplicate(); }}><IconCopy size={18} stroke={1.5} aria-hidden="true" />{t('rs.dup')}</button>
          <button type="button" className="btn-secondary" onClick={actions.reset}><IconPlus size={18} stroke={1.5} aria-hidden="true" />{t('rs.new')}</button>
        </div>
      </div>
      {(pdfMsg || st.notice) && (
        <div className="pay-status" role="status" style={{ flexWrap: 'wrap' }}>
          <span style={{ flex: 1, minWidth: 220 }}>{pdfMsg ?? st.notice}</span>
          <button type="button" className="pc-icon-btn" aria-label={t('ps.closeMsg')} onClick={() => { setPdfMsg(null); actions.setNotice(null); }}><IconX size={16} stroke={1.5} aria-hidden="true" /></button>
        </div>
      )}
      {st.builtError && editIdx === null && (
        <div className="pay-status is-error" role="alert" style={{ flexWrap: 'wrap' }}>
          <span style={{ flex: 1, minWidth: 220 }}>{st.builtError}</span>
          {lastAsk && <button type="button" className="btn-secondary" onClick={() => { actions.clearBuiltError(); void send(lastAsk); }}>{t('common.retry')}</button>}
          <button type="button" className="pc-icon-btn" aria-label={t('ps.closeMsg')} onClick={actions.clearBuiltError}><IconX size={16} stroke={1.5} aria-hidden="true" /></button>
        </div>
      )}

      <div className="rs-layout">
        <div className="rs-main">
          {b.groups.length === 0 ? (
            <div className="pc-empty"><p>{t('rs.noPreview')}</p></div>
          ) : (
            <ol className="rs-grid" aria-busy={busy}>
              {b.groups.map((g, gi) => {
                const grey = st.pending.includes(gi) || g.length === 0;
                const title = String(b.plan.slides[gi]?.titre ?? '');
                if (grey) {
                  return (
                    <li key={`g${gi}`} className="rs-item" aria-label={t('rs.updating', { i: gi + 1 })}>
                      <div className="rs-thumb is-grey" />
                      <p className="rs-cap"><b>{gi + 1}</b><span>{title}</span></p>
                    </li>
                  );
                }
                return g.map((m, j) => {
                  const fi = flat.findIndex(f => f.model === m);
                  return (
                    <li key={`g${gi}-${j}`} className="rs-item is-filled">
                      <div className="rs-wrap">
                        <button type="button" className="rs-thumb is-btn" onClick={() => setOpen(fi)} aria-label={`${t('rs.fullscreen', { i: gi + 1 })}${title ? ` : ${title}` : ''}`}>
                          <SlideThumb model={m} label={t('rs.slide', { i: gi + 1 })} />
                        </button>
                        {j === 0 && (
                          <div className="rs-hover" role="group" aria-label={t('ps.actions', { n: gi + 1 })}>
                            <button type="button" disabled={busy} onClick={() => setEditIdx(gi)}><IconPencil size={16} stroke={1.5} aria-hidden="true" />{t('rs.edit')}</button>
                            <button type="button" disabled={busy} onClick={() => { setRegen(gi); setRegenText(''); setDel(null); }} aria-label={t('rs.regenAria', { i: gi + 1 })}><IconRefresh size={16} stroke={1.5} aria-hidden="true" />{t('rs.regen')}</button>
                            <button type="button" disabled={busy || b.groups.length <= 1} onClick={() => { setDel(gi); setRegen(null); }} aria-label={t('rs.delAria', { i: gi + 1 })}><IconTrash size={16} stroke={1.5} aria-hidden="true" />{t('ps.remove')}</button>
                          </div>
                        )}
                      </div>
                      <p className="rs-cap"><b>{gi + 1}</b><span>{m.title || title}</span></p>
                      {j === 0 && regen === gi && (
                        <form className="rs-inline" onSubmit={e => { e.preventDefault(); const text = regenText.trim(); if (text.length < 3) return; setRegen(null); void actions.editSlide(gi, { instruction: text }); }}>
                          <label htmlFor={`rg-${gi}`}>{t('ps.instrFor', { n: gi + 1 })}</label>
                          <input id={`rg-${gi}`} autoFocus value={regenText} maxLength={400} onChange={e => setRegenText(e.target.value)} placeholder={t('rs.regenPh')} />
                          <button type="submit" className="btn-secondary" disabled={regenText.trim().length < 3}>{t('rs.regen')}</button>
                          <button type="button" className="pc-icon-btn" aria-label={t('ps.close')} onClick={() => setRegen(null)}><IconX size={16} stroke={1.5} aria-hidden="true" /></button>
                        </form>
                      )}
                      {j === 0 && del === gi && (
                        <div className="rs-inline" role="alert">
                          <span>{t('rs.delConfirm', { i: gi + 1 })}</span>
                          <button type="button" className="btn-secondary" onClick={() => { setDel(null); void actions.editSlide(gi, { op: 'delete' }); }}>{t('ps.remove')}</button>
                          <button type="button" className="btn-secondary" onClick={() => setDel(null)}>{t('rs.keep')}</button>
                        </div>
                      )}
                    </li>
                  );
                });
              })}
            </ol>
          )}

          <form className="rs-ask" onSubmit={e => { e.preventDefault(); const text = ask.trim(); if (text.length >= 3 && !busy) void send(text); }}>
            <label htmlFor="rs-ask-field">{t('rs.askLabel')}</label>
            <div className="rs-ask-row">
              <input id="rs-ask-field" value={ask} disabled={busy} maxLength={600} onChange={e => setAsk(e.target.value)} placeholder={t('rs.askPh')} />
              <button type="submit" className="btn-secondary" disabled={busy || ask.trim().length < 3}><IconSend size={16} stroke={1.5} aria-hidden="true" />{busy ? t('rs.askBusy') : t('prompt.send')}</button>
            </div>
            <small>{t('rs.askHelp')}</small>
          </form>
        </div>

        <aside className="rs-rail" aria-label={t('rs.rail')}>
          <h3>{t('rs.railTitle')}</h3>
          {b.history.length === 0 ? (
            <p className="rs-rail-empty">{t('rs.railEmpty')}</p>
          ) : (
            <ol className="rs-log">
              {[...b.history].reverse().map(h => (
                <li key={h.id}><time dateTime={h.at}>{when(h.at, locale)}</time><span>{h.label}</span></li>
              ))}
            </ol>
          )}
          <button type="button" className="btn-secondary" disabled={busy || b.history.length === 0} onClick={() => { void actions.undoLast(); }}>
            <IconArrowBackUp size={16} stroke={1.5} aria-hidden="true" />{t('rs.undo')}
          </button>
        </aside>
      </div>

      {open !== null && <SlidePreview models={previewModels} index={open} onIndex={setOpen} onClose={() => setOpen(null)} />}
      {editIdx !== null && b.plan.slides[editIdx] && (
        <SlideEditPanel
          index={editIdx} slide={b.plan.slides[editIdx]} busy={busy} error={st.builtError}
          onApply={async s => { if (await actions.editSlide(editIdx, { content: s })) setEditIdx(null); }}
          onClose={() => { actions.clearBuiltError(); setEditIdx(null); }}
        />
      )}
    </section>
  );
}
