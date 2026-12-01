import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  IconCheck,
  IconCircleCheck,
  IconFolder,
  IconListDetails,
  IconMail,
  IconPlugConnected,
  IconRefresh,
  IconUpload,
  IconX,
} from '@tabler/icons-react';
import UploadPage from './UploadPage';
import { useI18n } from '../lib/i18n';

// ── Types ──────────────────────────────────────────────────────────────────

type Doc = {
  id: string;
  filename: string;
  status: string;
  current_step: string;
  doc_status?: string | null;
  doc_status_reason?: string | null;
  mode_saisie?: string | null;
  source?: string;
  received_at?: string | null;
};

type Source = {
  id: 'mail' | 'sharepoint' | 'api';
  name: string;
  detail: string;
  status: string;
  last_poll_at: string | null;
  next_poll_at: string | null;
  arrived_today: number;
  in_box: number;
};

type Phase = 'idle' | 'connecting' | 'found' | 'reading' | 'done';

type Summary = { n: number; valide: number; a_verifier: number; bloquant: number } | null;

const MAIL = 'arrets-travail@client-demo.fr';

const RESULT_KEY = 'import-sync-result';

function loadSavedResult(): { summary: Summary; emptyMsg: boolean } {
  try {
    const raw = sessionStorage.getItem(RESULT_KEY);
    if (raw) {
      const d = JSON.parse(raw);
      return { summary: d.summary ?? null, emptyMsg: !!d.emptyMsg };
    }
  } catch (_) { /* ignore */ }
  return { summary: null, emptyMsg: false };
}

// ── Helpers ────────────────────────────────────────────────────────────────

const fmtTime = (iso: string | null | undefined, locale: string): string =>
  iso ? new Date(iso).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' }) : '—';

/** Never show a NIR: formatted ones are partially masked, any other long digit run is hidden. */
function maskDigits(text: string): string {
  return text
    .replace(/(\d) (\d{2}) (\d{2}) \d{2} \d{3} \d{3} (\d{2})/g, (_m, a, b, c, d) => `${a} ${b} ${c} •• ••• ••• ${d}`)
    .replace(/\b\d(?:[ ]?\d){8,}\b/g, '•••••••••');
}

type T = (key: string, vars?: Record<string, string | number>) => string;

function stepLabel(step: string, t: T): string {
  if (/lecture|extraction/i.test(step)) return t('im.step.read');
  if (/contrôle/i.test(step)) return t('im.step.checks');
  return step || t('im.step.waiting');
}

function rowOutcome(d: Doc, t: T): { text: string; pill: JSX.Element } {
  if (d.status === 'pending' || d.status === 'en_boite') {
    return { text: t('im.queue'), pill: <span className="status-attente">{t('im.pill.waiting')}</span> };
  }
  if (d.status === 'processing') {
    return { text: stepLabel(d.current_step, t), pill: <span className="status-en-cours">{t('im.pill.reading')}</span> };
  }
  if (d.status === 'error') {
    return { text: t('im.unreadable'), pill: <span className="status-bloquant">{t('im.pill.error')}</span> };
  }
  const first = d.doc_status_reason ? maskDigits(d.doc_status_reason.split('|')[0].trim()) : '';
  if (d.doc_status === 'valide') {
    return { text: first || t('im.checksOk'), pill: <span className="status-valide">{t('im.pill.valid')}</span> };
  }
  if (d.doc_status === 'a_verifier') {
    return { text: first || t('im.reread'), pill: <span className="status-a-verifier">{t('im.pill.check')}</span> };
  }
  if (d.doc_status === 'bloquant') {
    return { text: first || t('im.blockingAnomaly'), pill: <span className="status-bloquant">{t('im.pill.blocking')}</span> };
  }
  return { text: '', pill: <span className="status-attente">{t('im.pill.waiting')}</span> };
}

function SourceBadge({ source }: { source: string }) {
  if (source === 'mail')
    return <div className="arrival-badge" style={{ background: 'var(--violet-50)', color: 'var(--violet-600)' }}>@</div>;
  if (source === 'sharepoint')
    return <div className="arrival-badge" style={{ background: 'var(--st-encours-bg)', color: 'var(--st-encours-fg)' }}>SP</div>;
  return (
    <div className="arrival-badge" style={{ background: 'var(--navy-100)', color: 'var(--navy-500)' }}>
      <IconUpload size={16} stroke={1.5} />
    </div>
  );
}

// ── Page ───────────────────────────────────────────────────────────────────

export default function ImportPage() {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [threshold, setThreshold] = useState(0.9);
  const [phase, setPhase] = useState<Phase>('idle');
  const [batch, setBatch] = useState<string[]>([]);
  const [batchStart, setBatchStart] = useState<number>(0);
  const [syncDoneAt, setSyncDoneAt] = useState<string>('');
  const saved = useRef(loadSavedResult()).current;
  const [summary, setSummary] = useState<Summary>(saved.summary);
  const [emptyMsg, setEmptyMsg] = useState(saved.emptyMsg);
  const [error, setError] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const everSynced = useRef<Set<string>>(new Set());

  // The result banner stays until the next sync, even after leaving the page.
  useEffect(() => {
    if (summary || emptyMsg) sessionStorage.setItem(RESULT_KEY, JSON.stringify({ summary, emptyMsg }));
    else sessionStorage.removeItem(RESULT_KEY);
  }, [summary, emptyMsg]);

  const syncing = phase === 'connecting' || phase === 'found' || phase === 'reading';

  const loadDocs = useCallback(async () => {
    try {
      const r = await fetch('/api/documents');
      if (r.ok) setDocs((await r.json()).documents || []);
    } catch (_) { /* ignore */ }
  }, []);

  const loadSources = useCallback(async () => {
    try {
      const r = await fetch('/api/sources');
      if (r.ok) {
        const d = await r.json();
        setSources(d.sources || []);
        if (typeof d.threshold === 'number') setThreshold(d.threshold);
      }
    } catch (_) { /* ignore */ }
  }, []);

  // Live updates
  useEffect(() => {
    loadDocs();
    loadSources();
    const timer = setInterval(() => { loadDocs(); loadSources(); }, 2000);
    return () => clearInterval(timer);
  }, [loadDocs, loadSources]);

  // Reading progress of the current batch
  const batchDocs = useMemo(() => docs.filter(d => batch.includes(d.id)), [docs, batch]);
  const finished = batchDocs.filter(d => d.status === 'done' || d.status === 'error').length;

  useEffect(() => {
    if (phase !== 'reading' || batch.length === 0) return;
    if (finished >= batch.length) {
      const count = (s: string) => batchDocs.filter(d => d.doc_status === s).length;
      setSummary({
        n: batch.length,
        valide: count('valide'),
        a_verifier: count('a_verifier'),
        bloquant: count('bloquant'),
      });
      setSyncDoneAt(new Date().toISOString());
      setPhase('done');
    }
  }, [phase, batch, finished, batchDocs]);

  const pagesPerMin = useMemo(() => {
    const mins = (Date.now() - batchStart) / 60000;
    return finished > 0 && batchStart ? Math.round(finished / Math.max(mins, 0.05)) : 0;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finished, docs]);

  const wait = (ms: number) => new Promise(res => setTimeout(res, ms));

  async function handleSync() {
    if (syncing) return;
    setError('');
    setSummary(null);
    setEmptyMsg(false);
    setBatch([]);
    setPhase('connecting');
    try {
      await wait(1000);
      const r = await fetch('/api/sources/sync', { method: 'POST' });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const data = await r.json();
      const added: { id: string }[] = data.documents || [];
      if (added.length === 0) {
        setEmptyMsg(true);
        setSyncDoneAt(new Date().toISOString());
        setPhase('done');
        loadSources();
        return;
      }
      added.forEach(d => everSynced.current.add(d.id));
      setPhase('found');
      setBatch(added.map(d => d.id));
      loadDocs();
      loadSources();
      await wait(1100);
      setBatchStart(Date.now());
      setPhase('reading');
    } catch (e) {
      setError(t('im.syncFailed', { err: String(e) }));
      setPhase('idle');
    }
  }

  // ── Derived data ─────────────────────────────────────────────────────────
  const todayStart = useMemo(() => { const d = new Date(); d.setHours(0, 0, 0, 0); return d.getTime(); }, []);
  const arrivals = useMemo(
    () =>
      docs
        .filter(d => d.received_at && new Date(d.received_at).getTime() >= todayStart)
        .sort((a, b) => new Date(b.received_at!).getTime() - new Date(a.received_at!).getTime()),
    [docs, todayStart],
  );

  const mail = sources.find(s => s.id === 'mail');
  const sp = sources.find(s => s.id === 'sharepoint');

  const dateLabel = new Date().toLocaleDateString(locale, { weekday: 'long', day: 'numeric', month: 'long' });

  const statusLine = (() => {
    const n = batch.length;
    if (phase === 'connecting') return t('im.connecting', { mail: MAIL });
    if (phase === 'found') return t(n > 1 ? 'im.found.many' : 'im.found.one', { n });
    if (phase === 'reading')
      return `${t('im.readingLine', { done: finished, n })}${pagesPerMin > 0 ? t('im.ppm', { n: pagesPerMin }) : ''}`;
    if (phase === 'done')
      return t((summary?.n ?? 0) > 1 ? 'im.doneLine.many' : 'im.doneLine.one', { time: fmtTime(syncDoneAt, locale), n: summary?.n ?? 0 });
    return t('im.nextPoll', { time: fmtTime(mail?.next_poll_at, locale) });
  })();

  const progress = (() => {
    if (phase === 'connecting') return 8;
    if (phase === 'found') return 18;
    if (phase === 'reading') return 18 + (batch.length ? (finished / batch.length) * 82 : 0);
    return 100;
  })();

  const pct = Math.round(threshold * 100);

  return (
    <div style={{ paddingBottom: 60 }}>
      {/* ── En-tête ─────────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap', marginBottom: 28 }}>
        <div className="screen-title" style={{ marginBottom: 0 }}>
          <span className="hrp-surtitre">{t('im.eyebrow', { date: dateLabel })}</span>
          <h1>{t('im.h1.a')}<strong>{t('im.h1.b')}</strong></h1>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <button className="btn-secondary" onClick={() => navigate('/file')}>
            <IconListDetails size={20} stroke={1.5} />
            {t('im.viewQueue')}
          </button>
          <button
            className="btn-gradient"
            onClick={handleSync}
            disabled={syncing}
            style={syncing ? { opacity: 0.7 } : undefined}
          >
            <IconRefresh size={20} stroke={1.5} style={syncing ? { animation: 'spin 0.9s linear infinite' } : undefined} />
            {syncing ? t('im.syncing') : t('im.syncNow')}
          </button>
        </div>
      </div>

      {error && (
        <p style={{ marginBottom: 16, color: 'var(--st-bloquant-fg)', fontWeight: 600, fontSize: 14 }}>{error}</p>
      )}

      {/* ── Bandeau de résultat (sous le titre, gardé jusqu'à la prochaine synchro) ─────────────────────────────────────────── */}
      {!syncing && (summary || emptyMsg) && (
        <div
          role="status"
          style={{ marginBottom: 24, background: 'var(--navy-900)', color: '#fff', borderRadius: 12, padding: '16px 20px', display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}
        >
          <IconCircleCheck size={24} stroke={1.5} style={{ color: 'var(--success-on-dark)', flex: '0 0 auto' }} />
          <p style={{ flex: 1, fontSize: 15, minWidth: 220 }}>
            {summary
              ? <>
                  {t(summary.n > 1 ? 'im.imported.many' : 'im.imported.one', { n: summary.n })}{' '}
                  {[
                    t(summary.valide > 1 ? 'im.n.valid.many' : 'im.n.valid.one', { n: summary.valide }),
                    t('im.n.check', { n: summary.a_verifier }),
                    summary.bloquant > 0 ? t(summary.bloquant > 1 ? 'im.n.blocking.many' : 'im.n.blocking.one', { n: summary.bloquant }) : null,
                  ].filter(Boolean).join(', ')}.
                </>
              : t('im.noMail')}
          </p>
          {summary && (
            <button
              type="button"
              onClick={() => navigate('/file')}
              style={{ background: 'none', border: 'none', color: '#fff', fontWeight: 700, fontSize: 15, cursor: 'pointer', textDecoration: 'underline' }}
            >
              {t('im.openQueue')}
            </button>
          )}
        </div>
      )}

      {/* ── Cartes sources ──────────────────────────────────────────────── */}
      <div className="import-sources">
        {/* Mail */}
        <div className={`card-white source-card${syncing ? ' is-active' : ''}`}>
          <div style={{ display: 'flex', gap: 14, alignItems: 'center', marginBottom: 16 }}>
            <div className="source-icon" style={{ background: 'var(--violet-50)', color: 'var(--violet-600)' }}>
              <IconMail size={24} stroke={1.5} />
            </div>
            <div style={{ minWidth: 0 }}>
              <p className="card-title" style={{ fontSize: 17 }}>{t('im.mailbox')}</p>
              <p style={{ fontSize: 13, color: 'var(--navy-500)', overflow: 'hidden', textOverflow: 'ellipsis' }}>{MAIL}</p>
            </div>
          </div>
          <div style={{ marginBottom: 8 }}>
            {syncing
              ? <span className="status-en-cours">{t('im.polling')}</span>
              : <span className="status-valide">{t('im.connected')}</span>}
          </div>
          <div className="source-row"><span>{t('im.lastPoll')}</span><b>{fmtTime(mail?.last_poll_at, locale)}</b></div>
          <div className="source-row"><span>{t('im.todayCount')}</span><b>{mail?.arrived_today ?? '—'}</b></div>
          <p style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 10 }}>
            {t('im.mailNote')}
          </p>
        </div>

        {/* SharePoint */}
        <div className="card-white source-card">
          <div style={{ display: 'flex', gap: 14, alignItems: 'center', marginBottom: 16 }}>
            <div className="source-icon" style={{ background: 'var(--st-encours-bg)', color: 'var(--st-encours-fg)' }}>
              <IconFolder size={24} stroke={1.5} />
            </div>
            <div style={{ minWidth: 0 }}>
              <p className="card-title" style={{ fontSize: 17 }}>{t('im.sp.name')}</p>
              <p style={{ fontSize: 13, color: 'var(--navy-500)' }}>{t('im.sp.path')}</p>
            </div>
          </div>
          <div style={{ marginBottom: 8 }}><span className="status-valide">{t('im.connected')}</span></div>
          <div className="source-row"><span>{t('im.lastPoll')}</span><b>{fmtTime(sp?.last_poll_at, locale)}</b></div>
          <div className="source-row"><span>{t('im.todayCount')}</span><b>{sp?.arrived_today ?? '—'}</b></div>
          <p style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 10 }}>
            {t('im.sp.note')}
          </p>
        </div>

        {/* API paie */}
        <div className="card-white source-card is-dashed">
          <div style={{ display: 'flex', gap: 14, alignItems: 'center', marginBottom: 16 }}>
            <div className="source-icon" style={{ background: 'var(--navy-100)', color: 'var(--navy-500)' }}>
              <IconPlugConnected size={24} stroke={1.5} />
            </div>
            <div style={{ minWidth: 0 }}>
              <p className="card-title" style={{ fontSize: 17 }}>{t('im.api.name')}</p>
              <p style={{ fontSize: 13, color: 'var(--navy-500)' }}>{t('im.api.detail')}</p>
            </div>
          </div>
          <div style={{ marginBottom: 12 }}><span className="status-attente">{t('im.api.status')}</span></div>
          <p style={{ fontSize: 14, color: 'var(--navy-500)', lineHeight: 1.5 }}>
            {t('im.api.text')}
          </p>
          <button
            type="button"
            style={{ marginTop: 12, background: 'none', border: 'none', padding: 0, cursor: 'default', color: 'var(--violet-600)', fontWeight: 600, fontSize: 14 }}
          >
            {t('im.api.link')}
          </button>
        </div>
      </div>

      {/* ── Colonnes principales ────────────────────────────────────────── */}
      <div className="import-main">
        {/* Flux d'arrivée */}
        <div className="card-white" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '18px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <h3 className="card-title" style={{ margin: 0 }}>{t('im.flow')}</h3>
            <span style={{ fontSize: 13, color: 'var(--navy-500)', fontVariantNumeric: 'tabular-nums' }}>{statusLine}</span>
          </div>
          {syncing && (
            <div style={{ height: 6, background: 'var(--navy-100)' }}>
              <div style={{ height: '100%', width: `${progress}%`, background: 'var(--violet-600)', transition: 'width 400ms var(--ease)' }} />
            </div>
          )}

          {arrivals.length === 0 ? (
            <div style={{ borderTop: '1px solid var(--navy-200)', padding: '40px 20px', textAlign: 'center', color: 'var(--navy-500)', fontSize: 14 }}>
              {t('im.noneToday')}
            </div>
          ) : (
            <div style={{ maxHeight: 560, overflowY: 'auto' }}>
              {arrivals.map(d => {
                const out = rowOutcome(d, t);
                const isNew = everSynced.current.has(d.id);
                const clickable = d.status === 'done';
                const meta = [
                  t('im.receivedAt', { time: fmtTime(d.received_at, locale) }),
                  t(`im.src.${d.source || 'manuel'}`),
                  d.mode_saisie ? t(`im.mode.${d.mode_saisie}`) : null,
                ].filter(Boolean).join(' · ');
                return (
                  <div
                    key={d.id}
                    className={`arrival-row${isNew ? ' is-new' : ''}${clickable ? ' is-link' : ''}`}
                    onClick={clickable ? () => navigate(`/revue/${d.id}`) : undefined}
                  >
                    <SourceBadge source={d.source || 'manuel'} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <p style={{ fontSize: 14, fontWeight: 600, color: 'var(--navy-900)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {d.filename}
                      </p>
                      <p style={{ fontSize: 12, color: 'var(--navy-500)' }}>{meta}</p>
                    </div>
                    <span
                      title={out.text}
                      style={{ fontSize: 13, color: 'var(--navy-600)', maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                    >
                      {out.text}
                    </span>
                    <div style={{ flex: '0 0 auto' }}>{out.pill}</div>
                  </div>
                );
              })}
            </div>
          )}

          <div style={{ borderTop: '1px solid var(--navy-200)', padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 13, color: 'var(--navy-500)' }}>{t('im.outside')}</span>
            <button className="btn-tonal" style={{ minHeight: 36, fontSize: 14 }} onClick={() => setModalOpen(true)}>
              <IconUpload size={16} stroke={1.5} />
              {t('im.manual')}
            </button>
          </div>
        </div>

        {/* Colonne droite */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div className="card-white">
            <h3 className="card-title" style={{ marginBottom: 16 }}>{t('im.checks.title')}</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              {[1, 2, 3, 4, 5, 6].map(i => (
                <div key={i} style={{ display: 'flex', gap: 12 }}>
                  <div style={{ width: 24, height: 24, flex: '0 0 24px', borderRadius: '50%', background: 'var(--violet-50)', color: 'var(--violet-600)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <IconCheck size={14} stroke={1.5} />
                  </div>
                  <div>
                    <p style={{ fontSize: 15, fontWeight: 600, color: 'var(--navy-900)', lineHeight: 1.3 }}>{t(`im.c${i}.t`)}</p>
                    <p style={{ fontSize: 13, color: 'var(--navy-500)', lineHeight: 1.4 }}>{t(`im.c${i}.h`)}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div style={{ background: 'var(--navy-900)', color: '#fff', borderRadius: 12, padding: 24 }}>
            <p className="hrp-surtitre" style={{ color: 'var(--violet-200)', marginBottom: 10 }}>{t('im.rule')}</p>
            <p style={{ fontSize: 16, lineHeight: 1.5 }}>
              {t('im.rule.a')}<b>{pct} %</b>{t('im.rule.b')}
            </p>
          </div>
        </div>
      </div>

      <p style={{ marginTop: 32, fontSize: 12, color: 'var(--navy-500)' }}>
        {t('im.demo')}
      </p>

      {/* ── Modale de dépôt manuel ──────────────────────────────────────── */}
      {modalOpen && <ManualModal onClose={() => setModalOpen(false)} />}
    </div>
  );
}

function ManualModal({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal-card" role="dialog" aria-modal="true" aria-label={t('im.manual')}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
          <div>
            <p className="hrp-surtitre" style={{ marginBottom: 6 }}>{t('im.modal.eyebrow')}</p>
            <h2 style={{ margin: 0 }}>{t('im.modal.h.a')}<strong>{t('im.modal.h.b')}</strong></h2>
          </div>
          <button type="button" className="app-round-btn" style={{ background: 'var(--navy-100)', color: 'var(--navy-900)' }} onClick={onClose} aria-label={t('dq.close')}>
            <IconX size={20} stroke={1.5} />
          </button>
        </div>
        <UploadPage embedded />
      </div>
    </div>
  );
}
