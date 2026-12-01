import { useEffect, useId, useRef, useState, type DragEvent, type KeyboardEvent } from 'react';
import { IconCopy, IconDots, IconGripVertical, IconListDetails, IconPlus, IconPresentation, IconRefresh, IconSend, IconTrash, IconX } from '@tabler/icons-react';
import { actions, usePresentation, type Card } from '../../lib/presentationStore';
import { countLabel, speakingTime, summarize, typeLabel } from '../../lib/presentationPlan';
import { useI18n } from '../../lib/i18n';
import { useProfile } from '../../lib/profile';

function Elapsed({ since }: { since: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  const { t } = useI18n();
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const sec = since ? Math.max(0, Math.round((now - since) / 1000)) : 0;
  return <>{sec >= 60 ? t('time.minsec', { m: Math.floor(sec / 60), s: sec % 60 }) : t('time.sec', { s: sec })}</>;
}

/** Title shown as text; a click turns it into a field (Entrée or leaving the field keeps it, Échap cancels). */
function EditableTitle({ n, value, onCommit }: { n: number; value: string; onCommit: (v: string) => void }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const done = useRef(false);
  if (!editing) {
    return (
      <button type="button" className="pc-card-title" onClick={() => { done.current = false; setDraft(value); setEditing(true); }} title={t('ps.cardTitleTip')} aria-label={t('ps.cardTitleAria', { n, title: value })}>
        {value}
      </button>
    );
  }
  const finish = (keep: boolean) => {
    if (done.current) return;
    done.current = true;
    setEditing(false);
    if (keep && draft.trim() && draft.trim() !== value) onCommit(draft.trim());
  };
  return (
    <input
      className="pc-card-input" autoFocus value={draft} maxLength={60} aria-label={t('ps.titleField', { n })}
      onChange={e => setDraft(e.target.value)} onBlur={() => finish(true)}
      onKeyDown={(e: KeyboardEvent) => { if (e.key === 'Enter') finish(true); if (e.key === 'Escape') finish(false); }}
    />
  );
}

function CardMenu({ n, onDuplicate, onRegenerate, onRemove }: { n: number; onDuplicate: () => void; onRegenerate: () => void; onRemove: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', down); document.addEventListener('keydown', key);
    return () => { document.removeEventListener('mousedown', down); document.removeEventListener('keydown', key); };
  }, [open]);
  const item = (fn: () => void) => () => { setOpen(false); fn(); };
  return (
    <div className="pc-menu" ref={box}>
      <button type="button" className="pc-icon-btn" aria-haspopup="menu" aria-expanded={open} aria-label={t('ps.actions', { n })} onClick={() => setOpen(o => !o)}>
        <IconDots size={18} stroke={1.5} aria-hidden="true" />
      </button>
      {open && (
        <div className="pc-menu-pop" role="menu" aria-label={t('ps.actions', { n })}>
          <button type="button" role="menuitem" onClick={item(onDuplicate)}><IconCopy size={16} stroke={1.5} aria-hidden="true" />{t('ps.duplicate')}</button>
          <button type="button" role="menuitem" onClick={item(onRegenerate)}><IconRefresh size={16} stroke={1.5} aria-hidden="true" />{t('ps.regenerate')}</button>
          <button type="button" role="menuitem" className="is-danger" onClick={item(onRemove)}><IconTrash size={16} stroke={1.5} aria-hidden="true" />{t('ps.remove')}</button>
        </div>
      )}
    </div>
  );
}

type DragState = { from: number; slot: number | null } | null;

export default function PlanScreen() {
  const { t } = useI18n();
  const { profile } = useProfile();
  const st = usePresentation();
  const uidBase = useId();
  const plan = st.plan;
  const [drag, setDrag] = useState<DragState>(null);
  const [regen, setRegen] = useState<number | null>(null);
  const [regenText, setRegenText] = useState('');
  const [adding, setAdding] = useState(false);
  const [addText, setAddText] = useState('');
  const [adjust, setAdjust] = useState('');
  const [retry, setRetry] = useState<(() => void) | null>(null);
  const [announce, setAnnounce] = useState('');
  const focusUid = useRef<number | null>(null);
  const handles = useRef(new Map<number, HTMLButtonElement>());

  useEffect(() => {                                       // keyboard moves keep the focus on the moved card's handle
    if (focusUid.current !== null) { handles.current.get(focusUid.current)?.focus(); focusUid.current = null; }
  }, [plan?.cards]);

  // ── Planning in progress: six skeleton cards, status line, Annuler ──
  if (st.status === 'running') {
    return (
      <section aria-label={t('ps.planning')} aria-busy="true">
        <ol className="pc-cards" aria-hidden="true">
          {Array.from({ length: 6 }, (_, i) => (
            <li key={i} className="pc-card is-skel" style={{ animationDelay: `${i * 80}ms` }}>
              <span className="pc-skel pc-skel-n" /><div className="pc-skel-col"><span className="pc-skel pc-skel-line w60" /><span className="pc-skel pc-skel-line w90" /></div><span className="pc-skel pc-skel-badge" />
            </li>
          ))}
        </ol>
        <div className="pc-status" role="status" aria-live="polite">
          <span className="pc-status-dot" aria-hidden="true" />
          <span>{t('ps.writing')}{st.progress ? <small> · {st.progress}</small> : null}</span>
          <small className="pc-status-time"><Elapsed since={st.startedAt} /></small>
          <button type="button" className="btn-secondary" onClick={actions.cancel}>{t('ps.cancel')}</button>
        </div>
      </section>
    );
  }
  if (st.status === 'error' || !plan) {
    return (
      <section className="pc-panel" aria-label="Plan">
        <p className="pay-status is-error" role="alert">{st.error ?? t('ps.none')}</p>
        <div className="pc-bar">
          <button type="button" className="btn-secondary" onClick={() => actions.go('composer')}>{t('ps.back')}</button>
          <button type="button" className="btn-secondary" onClick={() => actions.prepare(profile.id)}>{t('common.retry')}</button>
        </div>
      </section>
    );
  }

  const cards = plan.cards;
  const real = cards.filter(c => c.slide.type !== 'pending');
  const waiting = st.busyCards.length > 0 || st.adjusting;

  const run = (fn: () => Promise<unknown>) => { setRetry(() => () => { void run(fn); }); void fn(); };

  function slotFor(e: DragEvent, i: number): number {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    return e.clientY < r.top + r.height / 2 ? i : i + 1;
  }
  function drop() {
    if (drag && drag.slot !== null) {
      const to = drag.slot > drag.from ? drag.slot - 1 : drag.slot;
      if (to !== drag.from) { actions.moveCard(drag.from, to); setAnnounce(t('ps.moved', { n: to + 1 })); }
    }
    setDrag(null);
  }
  function keyMove(e: KeyboardEvent, i: number, uid: number) {
    const d = e.key === 'ArrowUp' ? -1 : e.key === 'ArrowDown' ? 1 : 0;
    if (!d || i + d < 0 || i + d >= cards.length) return;
    e.preventDefault();
    focusUid.current = uid;
    actions.moveCard(i, i + d);
    setAnnounce(t('ps.moved', { n: i + d + 1 }));
  }

  function renderCard(c: Card, i: number) {
    const s = c.slide;
    const busy = st.busyCards.includes(c.uid);
    if (s.type === 'pending') {
      return (
        <li key={c.uid} className="pc-card is-skel" aria-busy="true">
          <span className="pc-skel pc-skel-n" /><div className="pc-skel-col"><span className="pc-skel pc-skel-line w60" /><span className="pc-skel pc-skel-line w90" /></div>
          <small className="pc-card-wait">{t('ps.newWait')}</small>
        </li>
      );
    }
    const n = i + 1;
    return (
      <li
        key={c.uid}
        className={`pc-card${busy ? ' is-busy' : ''}${drag?.from === i ? ' is-dragging' : ''}${drag?.slot === i ? ' drop-before' : ''}${drag?.slot === cards.length && i === cards.length - 1 ? ' drop-after' : ''}`}
        onDragOver={e => { if (drag) { e.preventDefault(); const slot = slotFor(e, i); if (slot !== drag.slot) setDrag({ ...drag, slot }); } }}
        onDrop={e => { e.preventDefault(); drop(); }}
      >
        <div className="pc-card-main">
          <button
            type="button" className="pc-handle" draggable ref={el => { if (el) handles.current.set(c.uid, el); else handles.current.delete(c.uid); }}
            aria-label={t('ps.handle', { n })} title={t('ps.handleTip')}
            onDragStart={e => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(n)); const card = (e.currentTarget as HTMLElement).closest('li'); if (card) e.dataTransfer.setDragImage(card, 24, 24); setDrag({ from: i, slot: null }); }}
            onDragEnd={() => setDrag(null)} onKeyDown={e => keyMove(e, i, c.uid)}
          >
            <IconGripVertical size={18} stroke={1.5} aria-hidden="true" />
          </button>
          <span className="plan-n">{n}</span>
          <div className="pc-card-body">
            <div className="pc-card-head">
              <span className="pc-badge" data-type={s.type}>{typeLabel(t, s.type)}</span>
              {countLabel(s, t) && <small className="pc-card-count">{countLabel(s, t)}</small>}
            </div>
            <EditableTitle n={n} value={s.titre} onCommit={v => actions.renameCard(c.uid, v)} />
            <p className="pc-card-sum">{summarize(s, t)}</p>
          </div>
          <CardMenu
            n={n} onDuplicate={() => actions.duplicateCard(c.uid)} onRemove={() => actions.removeCard(c.uid)}
            onRegenerate={() => { setRegen(c.uid); setRegenText(''); }}
          />
        </div>
        {busy && <p className="pc-card-wait" role="status">{t('ps.regenWait')}</p>}
        {regen === c.uid && !busy && (
          <form className="pc-inline" onSubmit={e => { e.preventDefault(); const text = regenText; setRegen(null); run(() => actions.regenerateCard(c.uid, text, profile.id)); }}>
            <label htmlFor={`${uidBase}-r${c.uid}`}>{t('ps.instrFor', { n })} <small>{t('rec.optional')}</small></label>
            <input id={`${uidBase}-r${c.uid}`} autoFocus value={regenText} maxLength={400} onChange={e => setRegenText(e.target.value)} placeholder={t('ps.instrPh')} />
            <button type="submit" className="btn-secondary">{t('tb.regenerate')}</button>
            <button type="button" className="pc-icon-btn" aria-label={t('ps.close')} onClick={() => setRegen(null)}><IconX size={16} stroke={1.5} aria-hidden="true" /></button>
          </form>
        )}
      </li>
    );
  }

  return (
    <section aria-label={t('ps.planned')}>
      <div className="pc-plan-head">
        <div className="pc-plan-title">
          <IconListDetails size={20} stroke={1.5} aria-hidden="true" />
          <h2>{t(real.length > 1 ? 'ps.count.many' : 'ps.count.one', { n: real.length })}</h2>
          <small>{plan.client}{plan.date ? ` · ${plan.date}` : ''}</small>
        </div>
        <form className="pc-adjust" onSubmit={e => { e.preventDefault(); const text = adjust.trim(); if (text.length < 3 || waiting) return; run(async () => { if (await actions.adjustPlan(text, profile.id)) setAdjust(''); }); }}>
          <label htmlFor={`${uidBase}-adj`} className="sr-only">{t('ps.adjust')}</label>
          <input id={`${uidBase}-adj`} value={adjust} maxLength={400} disabled={st.adjusting} onChange={e => setAdjust(e.target.value)} placeholder={t('ps.adjustPh')} />
          <button type="submit" className="pc-icon-btn is-solid" disabled={adjust.trim().length < 3 || waiting} aria-label={t('ps.adjustApply')}><IconSend size={16} stroke={1.5} aria-hidden="true" /></button>
        </form>
      </div>
      {st.adjusting && <p className="pc-status-line" role="status">{t('ps.adjusting')}</p>}

      {st.editError && (
        <div className="pay-status is-error" role="alert" style={{ flexWrap: 'wrap' }}>
          <span style={{ flex: 1, minWidth: 220 }}>{st.editError}</span>
          {retry && <button type="button" className="btn-secondary" onClick={() => { actions.clearEditError(); retry(); }}>{t('common.retry')}</button>}
          <button type="button" className="pc-icon-btn" aria-label={t('ps.closeMsg')} onClick={actions.clearEditError}><IconX size={16} stroke={1.5} aria-hidden="true" /></button>
        </div>
      )}

      {cards.length === 0 ? (
        <div className="pc-empty">
          <IconPresentation size={32} stroke={1.5} aria-hidden="true" />
          <p>{t('ps.empty')}</p>
        </div>
      ) : (
        <ol className="pc-cards" onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(d => (d ? { ...d, slot: null } : d)); }}>
          {cards.map(renderCard)}
        </ol>
      )}
      <p className="sr-only" aria-live="polite">{announce}</p>

      <div className="pc-add">
        {adding ? (
          <form className="pc-inline" onSubmit={e => { e.preventDefault(); const text = addText.trim(); if (text.length < 3) return; setAdding(false); setAddText(''); run(() => actions.addSlide(text, profile.id)); }}>
            <label htmlFor={`${uidBase}-add`}>{t('ps.addQ')}</label>
            <input id={`${uidBase}-add`} autoFocus value={addText} maxLength={400} onChange={e => setAddText(e.target.value)} placeholder={t('ps.addPh')} />
            <button type="submit" className="btn-secondary" disabled={addText.trim().length < 3}>{t('ps.add')}</button>
            <button type="button" className="pc-icon-btn" aria-label={t('ps.close')} onClick={() => setAdding(false)}><IconX size={16} stroke={1.5} aria-hidden="true" /></button>
          </form>
        ) : (
          <button type="button" className="btn-tonal" onClick={() => setAdding(true)}><IconPlus size={18} stroke={1.5} aria-hidden="true" />{t('ps.addBtn')}</button>
        )}
      </div>

      {st.buildError && <p className="pay-status is-error" role="alert" style={{ marginTop: 12 }}>{st.buildError}</p>}
      <div className="pc-actionbar">
        <span className="pc-actionbar-info"><b>{t(real.length > 1 ? 'ps.n.many' : 'ps.n.one', { n: real.length })}</b><small>{t('ps.duration', { time: speakingTime(real.length, t) })}</small></span>
        <button type="button" className="btn-secondary" onClick={() => actions.go('composer')}>{t('ps.back')}</button>
        <button type="button" className="btn-gradient" disabled={st.building || waiting || real.length === 0} onClick={() => actions.build(profile.id)}>
          <IconPresentation size={18} stroke={1.5} aria-hidden="true" />{st.building ? t('ps.building') : t('ps.generate')}
        </button>
      </div>
    </section>
  );
}
