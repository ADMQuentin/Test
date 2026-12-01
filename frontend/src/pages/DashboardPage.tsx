import { useCallback, useEffect, useRef, useState } from 'react';
import { SkeletonList } from '../components/Skeleton';
import { useNavigate } from 'react-router-dom';
import { useI18n } from '../lib/i18n';
import {
  IconArrowRight,
  IconCheck,
  IconChevronDown,
  IconFileText,
  IconLoader2,
  IconPlugConnected,
  IconSearch,
  IconX,
} from '@tabler/icons-react';

// ── Types ──────────────────────────────────────────────────────────────────

type Document = {
  id: string;
  filename: string;
  status: string;
  current_step: string;
  doc_status?: string | null;
  doc_status_reason?: string | null;
  read_confidence?: number | null;
  mode_saisie?: string | null;
  salarie?: string | null;
  nir?: string | null;
  date_debut?: string | null;
  date_fin?: string | null;
  type_avis?: string | null;
};

type Stats = {
  total: number;
  valide: number;
  a_verifier: number;
  bloquant: number;
  imprime: number;
  manuscrit: number;
  avg_read_seconds: number | null;
  pages_per_min: number | null;
};

type FilterKey = 'a_traiter' | 'a_verifier' | 'bloquant' | 'valide' | 'all';
type TypeKey = 'all' | 'initial' | 'prolongation';
type ModeKey = 'all' | 'imprime' | 'manuscrit';

// The reason sent to the server stays the French wording (it is stored with the rejection); only its display changes.
const REJECT_REASONS = [
  { value: 'Illisible', key: 'dq.r.unreadable' }, { value: 'Incomplet', key: 'dq.r.incomplete' },
  { value: 'Pas un arrêt', key: 'dq.r.notLeave' }, { value: "Demander l'original", key: 'dq.r.original' },
];

// ── Helpers ────────────────────────────────────────────────────────────────

function fold(t: string): string {
  return t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
}

function matchesSearch(doc: Document, q: string): boolean {
  const tokens = fold(q).split(/\s+/).filter(Boolean);
  if (tokens.length === 0) return true;
  const hay = fold(`${doc.salarie || ''} ${doc.filename || ''}`);
  return tokens.every(t => hay.includes(t));
}

function matchesFilter(doc: Document, f: FilterKey): boolean {
  if (f === 'all') return true;
  if (doc.status !== 'done') return false;
  if (f === 'a_traiter') return doc.doc_status === 'bloquant' || doc.doc_status === 'a_verifier';
  return doc.doc_status === f;
}

/** NIR must never appear in clear: mask formatted NIRs, hide any other long digit run. */
function maskText(text: string): string {
  return text
    .replace(/(\d) (\d{2}) (\d{2}) \d{2} \d{3} \d{3} (\d{2})/g, (_m, a, b, c, d) => `${a} ${b} ${c} •• ••• ••• ${d}`)
    .replace(/\b\d(?:[ ]?\d){8,}\b/g, '••••••••••');
}

function nameParts(raw: string | null | undefined): { display: string; initials: string } {
  if (!raw) return { display: '—', initials: '?' };
  const parts = raw.trim().split(/\s+/);
  if (parts.length === 1) return { display: parts[0].toUpperCase(), initials: parts[0][0].toUpperCase() };
  const nom = parts[parts.length - 1].toUpperCase();
  const prenom = parts
    .slice(0, -1)
    .map(p => p.charAt(0).toUpperCase() + p.slice(1).toLowerCase())
    .join(' ');
  return { display: `${nom} ${prenom}`, initials: (parts[0][0] + parts[parts.length - 1][0]).toUpperCase() };
}

function parseISO(d: string | null | undefined): { y: number; m: number; d: number } | null {
  const m = d?.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? { y: +m[1], m: +m[2], d: +m[3] } : null;
}

const p2 = (n: number) => String(n).padStart(2, '0');

function fmtPeriod(debut?: string | null, fin?: string | null): string {
  const a = parseISO(debut);
  const b = parseISO(fin);
  if (!a || !b) return '—';
  const left = a.y === b.y ? `${p2(a.d)}/${p2(a.m)}` : `${p2(a.d)}/${p2(a.m)}/${a.y}`;
  return `${left} → ${p2(b.d)}/${p2(b.m)}/${b.y}`;
}

function durationDays(debut?: string | null, fin?: string | null): number | null {
  const a = parseISO(debut);
  const b = parseISO(fin);
  if (!a || !b) return null;
  const t1 = Date.UTC(a.y, a.m - 1, a.d);
  const t2 = Date.UTC(b.y, b.m - 1, b.d);
  return Math.round((t2 - t1) / 86400000) + 1;
}

function readColor(c: number): string {
  if (c >= 0.9) return 'var(--st-valide-fg)';
  if (c >= 0.6) return 'var(--read-mid)';
  return 'var(--st-bloquant-fg)';
}

function docPriority(d: Document): number {
  if (d.status !== 'done') return 3;
  if (d.doc_status === 'bloquant') return 0;
  if (d.doc_status === 'a_verifier') return 1;
  if (d.doc_status === 'valide') return 2;
  return 3;
}

function StatusPill({ doc }: { doc: Document }) {
  const { t } = useI18n();
  if (doc.status === 'error') return <span className="status-bloquant">{t('dq.s.error')}</span>;
  if (doc.status === 'processing') return <span className="status-en-cours">{t('dq.s.reading')}</span>;
  if (doc.status !== 'done') return <span className="status-attente">{t('dq.s.waiting')}</span>;
  if (doc.doc_status === 'valide') return <span className="status-valide">{t('dq.s.valid')}</span>;
  if (doc.doc_status === 'a_verifier') return <span className="status-a-verifier">{t('dq.s.check')}</span>;
  if (doc.doc_status === 'bloquant') return <span className="status-bloquant">{t('dq.s.blocking')}</span>;
  if (doc.doc_status === 'rejete') return <span className="status-attente">{t('dq.s.rejected')}</span>;
  return <span className="status-attente">—</span>;
}

// ── Small custom select ────────────────────────────────────────────────────

function MiniSelect<T extends string>({ label, value, options, onChange }: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  const current = options.find(o => o.value === value)?.label ?? '';
  return (
    <div className="mini-select" ref={ref}>
      <button type="button" className="mini-select-btn" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <span style={{ color: 'var(--navy-500)', fontWeight: 500 }}>{label}</span>
        {current}
        <IconChevronDown size={16} stroke={1.5} />
      </button>
      {open && (
        <div className="mini-select-menu" role="listbox">
          {options.map(o => (
            <button
              key={o.value}
              type="button"
              role="option"
              aria-selected={o.value === value}
              className={`mini-select-opt${o.value === value ? ' is-on' : ''}`}
              onClick={() => { onChange(o.value); setOpen(false); }}
            >
              {o.label}
              {o.value === value && <IconCheck size={16} stroke={1.5} />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Checkbox({ checked, onChange, label }: { checked: boolean; onChange: () => void; label: string }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={checked}
      aria-label={label}
      className="check-zone"
      onClick={e => { e.stopPropagation(); onChange(); }}
    >
      <span className={`check-box${checked ? ' is-on' : ''}`}>
        {checked && <IconCheck size={13} stroke={1.5} />}
      </span>
    </button>
  );
}

// ── Filters survive a round trip to the review screen ──────────────────────

const FILTER_STORAGE_KEY = 'file-filters';

function loadSavedFilters(): { filter: FilterKey; type: TypeKey; mode: ModeKey; search: string } {
  const fallback = { filter: 'a_traiter' as FilterKey, type: 'all' as TypeKey, mode: 'all' as ModeKey, search: '' };
  try {
    const raw = sessionStorage.getItem(FILTER_STORAGE_KEY);
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback;
  } catch (_) {
    return fallback;
  }
}

// ── Page ───────────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const [docs, setDocs] = useState<Document[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(true);
  const saved = useRef(loadSavedFilters()).current;
  const [filter, setFilter] = useState<FilterKey>(saved.filter);
  const [typeFilter, setTypeFilter] = useState<TypeKey>(saved.type);
  const [modeFilter, setModeFilter] = useState<ModeKey>(saved.mode);
  const [search, setSearch] = useState(saved.search);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState(REJECT_REASONS[0].value);
  const [rejecting, setRejecting] = useState(false);
  const [threshold, setThreshold] = useState(90);
  const [savingThreshold, setSavingThreshold] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const fetchData = useCallback(async () => {
    try {
      const [docsRes, statsRes] = await Promise.all([fetch('/api/documents'), fetch('/api/dashboard/stats')]);
      if (docsRes.ok) setDocs((await docsRes.json()).documents || []);
      if (statsRes.ok) setStats(await statsRes.json());
    } catch (_) { /* ignore */ }
    setLoading(false);
  }, []);

  useEffect(() => {
    fetchData();
    fetch('/api/settings')
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (d && typeof d.threshold === 'number') setThreshold(Math.round(d.threshold * 100)); })
      .catch(() => {});
    pollRef.current = setInterval(fetchData, 3000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (saveTimer.current) clearTimeout(saveTimer.current);
    };
  }, [fetchData]);

  useEffect(() => {
    const busy = docs.some(d => d.status === 'pending' || d.status === 'processing');
    if (!busy && pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, [docs]);

  useEffect(() => {
    sessionStorage.setItem(
      FILTER_STORAGE_KEY,
      JSON.stringify({ filter, type: typeFilter, mode: modeFilter, search }),
    );
  }, [filter, typeFilter, modeFilter, search]);

  // Drop selected ids that no longer exist
  useEffect(() => {
    setSelected(prev => {
      const ids = new Set(docs.map(d => d.id));
      const next = new Set([...prev].filter(id => ids.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [docs]);

  // ── Threshold slider: instant display, debounced save + recompute ───────
  function onThresholdChange(value: number) {
    setThreshold(value);
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(async () => {
      setSavingThreshold(true);
      try {
        await fetch('/api/settings/threshold', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ threshold: value / 100 }),
        });
        await fetchData();
      } catch (_) { /* ignore */ }
      setSavingThreshold(false);
    }, 300);
  }

  // ── Derived data ─────────────────────────────────────────────────────────
  const counts: Record<FilterKey, number> = {
    a_traiter:  docs.filter(d => matchesFilter(d, 'a_traiter')).length,
    a_verifier: docs.filter(d => matchesFilter(d, 'a_verifier')).length,
    bloquant:   docs.filter(d => matchesFilter(d, 'bloquant')).length,
    valide:     docs.filter(d => matchesFilter(d, 'valide')).length,
    all:        docs.length,
  };

  const FILTERS: { key: FilterKey; label: string }[] = [
    { key: 'a_traiter', label: t('dq.f.todo') },
    { key: 'a_verifier', label: t('dq.f.check') },
    { key: 'bloquant', label: t('dq.f.blocking') },
    { key: 'valide', label: t('dq.f.valid') },
    { key: 'all', label: t('dq.f.all') },
  ];

  const shown = docs
    .filter(d =>
      matchesFilter(d, filter) &&
      matchesSearch(d, search) &&
      (typeFilter === 'all' || d.type_avis === typeFilter) &&
      (modeFilter === 'all' || d.mode_saisie === modeFilter),
    )
    .sort((a, b) => docPriority(a) - docPriority(b) || (a.filename || '').localeCompare(b.filename || ''));

  const shownIds = shown.map(d => d.id);
  const allShownSelected = shownIds.length > 0 && shownIds.every(id => selected.has(id));
  const selectedInOrder = docs
    .filter(d => selected.has(d.id))
    .sort((a, b) => docPriority(a) - docPriority(b) || (a.filename || '').localeCompare(b.filename || ''))
    .map(d => d.id);

  const processingCount = docs.filter(d => d.status === 'pending' || d.status === 'processing').length;
  // Same order as the review queue: blocking first, then to verify, then by file name.
  const reviewQueue = docs
    .filter(d => d.status === 'done' && (d.doc_status === 'bloquant' || d.doc_status === 'a_verifier'))
    .sort((a, b) => docPriority(a) - docPriority(b) || (a.filename || '').localeCompare(b.filename || ''));
  const firstToVerify = reviewQueue[0];
  const monthLabel = new Date().toLocaleDateString(locale, { month: 'long', year: 'numeric' });
  const received = stats?.total ?? docs.length;
  const validShare = received > 0 && stats ? (stats.valide / received) * 100 : 0;

  function toggleOne(id: string) {
    setSelected(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  function toggleAll() {
    setSelected(prev => {
      const next = new Set(prev);
      if (allShownSelected) shownIds.forEach(id => next.delete(id));
      else shownIds.forEach(id => next.add(id));
      return next;
    });
  }

  function reviewSelection() {
    if (selectedInOrder.length === 0) return;
    navigate(`/revue/${selectedInOrder[0]}`, { state: { ids: selectedInOrder, source: 'selection' } });
  }

  async function confirmReject() {
    setRejecting(true);
    try {
      const r = await fetch('/api/documents/reject', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: [...selected], reason: rejectReason.toLowerCase() }),
      });
      if (r.ok) {
        setSelected(new Set());
        setRejectOpen(false);
        await fetchData();
      }
    } catch (_) { /* ignore */ }
    setRejecting(false);
  }

  return (
    <div style={{ paddingBottom: 100 }}>
      {/* ── En-tête ───────────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 28, flexWrap: 'wrap', gap: 16 }}>
        <div className="screen-title" style={{ marginBottom: 0 }}>
          <span className="hrp-surtitre">{t('dq.eyebrow', { month: monthLabel })}</span>
          <h1>{t('dq.h1.a')}<strong>{t('dq.h1.b')}</strong></h1>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <button className="btn-secondary" onClick={() => navigate('/import')}>
            <IconPlugConnected size={20} stroke={1.5} />
            {t('dq.import')}
          </button>
          <button className="btn-gradient" onClick={() => navigate('/envoi')}>
            {t('dq.send')}
            <IconArrowRight size={20} stroke={1.5} />
          </button>
        </div>
      </div>

      {processingCount > 0 && (
        <div className="card-violet" style={{ marginBottom: 20, display: 'flex', alignItems: 'center', gap: 10 }}>
          <IconLoader2 size={18} stroke={1.5} style={{ color: 'var(--violet-600)', animation: 'spin 0.7s linear infinite', flexShrink: 0 }} />
          <span style={{ fontWeight: 600, color: 'var(--navy-900)' }}>
            {t(processingCount > 1 ? 'dq.processing.many' : 'dq.processing.one', { n: processingCount })}
          </span>
        </div>
      )}

      {/* ── Quatre cartes de synthèse ─────────────────────────────── */}
      <div className="file-cards">
        <div className="card-white" style={{ padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('dq.card.received')}</p>
          <p className="file-card-value">{stats ? stats.total : '—'}</p>
          {stats && (
            <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>
              {t(stats.imprime > 1 ? 'dq.printed.many' : 'dq.printed.one', { n: stats.imprime })} · {t(stats.manuscrit > 1 ? 'dq.hand.many' : 'dq.hand.one', { n: stats.manuscrit })}
            </p>
          )}
        </div>

        <div className="card-white" style={{ padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('dq.card.valid')}</p>
          <p className="file-card-value">{stats ? stats.valide : '—'}</p>
          <div style={{ height: 6, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden', marginTop: 14 }}>
            <div style={{ height: '100%', width: `${validShare}%`, background: 'var(--st-valide-fg)', borderRadius: 999, transition: 'width 400ms var(--ease)' }} />
          </div>
        </div>

        <div className="card-white" style={{ padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('dq.card.check')}</p>
          <p className="file-card-value" style={{ color: 'var(--st-verifier-fg)' }}>{stats ? stats.a_verifier : '—'}</p>
          {firstToVerify && (
            <button
              type="button"
              onClick={() => navigate(`/revue/${firstToVerify.id}`, { state: { ids: reviewQueue.map(d => d.id), source: 'queue' } })}
              style={{ marginTop: 8, background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--violet-600)', fontWeight: 700, fontSize: 14 }}
            >
              {t('dq.startReview')}
            </button>
          )}
        </div>

        <div style={{ background: 'var(--navy-900)', color: '#fff', borderRadius: 12, padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--violet-200)', marginBottom: 6 }}>{t('dq.card.time')}</p>
          <p className="file-card-value" style={{ color: '#fff' }}>
            {stats?.avg_read_seconds != null ? Math.round(stats.avg_read_seconds) : '—'}
            <b style={{ fontSize: 18, fontWeight: 700, marginLeft: 6 }}>{t('dq.sPerLeave')}</b>
          </p>
          <p style={{ fontSize: 13, color: 'var(--on-dark-muted)', marginTop: 6 }}>
            {t('dq.throughput', { n: stats?.pages_per_min != null ? stats.pages_per_min : '—' })}
          </p>
        </div>
      </div>

      {/* ── Carte tableau ─────────────────────────────────────────── */}
      {loading ? (
        <div className="card-white"><SkeletonList rows={6} label={t('dq.loading')} /></div>
      ) : docs.length === 0 ? (
        /* ── État vide ───────────────────────────────────────────── */
        <div className="card-white" style={{ textAlign: 'center', padding: '64px 24px' }}>
          <div style={{ width: 72, height: 72, borderRadius: '50%', background: 'var(--violet-50)', color: 'var(--violet-600)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', marginBottom: 20 }}>
            <IconFileText size={32} stroke={1.5} />
          </div>
          <h2 style={{ marginBottom: 8 }}>{t('dq.empty.a')}<strong>{t('dq.empty.b')}</strong></h2>
          <p style={{ color: 'var(--navy-500)', marginBottom: 24 }}>
            {t('dq.empty.text')}
          </p>
          <button className="btn-primary" onClick={() => navigate('/import')}>
            {t('dq.goImport')}
            <IconArrowRight size={20} stroke={1.5} />
          </button>
        </div>
      ) : (
        <div className="card-white" style={{ padding: 0, overflow: 'visible' }}>
          {/* Recherche */}
          <div style={{ padding: '20px 20px 0' }}>
            <div style={{ position: 'relative', maxWidth: 520 }}>
              <IconSearch size={20} stroke={1.5} style={{ position: 'absolute', left: 14, top: 12, color: 'var(--navy-500)', pointerEvents: 'none' }} />
              <input
                type="search"
                value={search}
                onChange={e => setSearch(e.target.value)}
                placeholder={t('dq.search')}
                aria-label={t('dq.search.aria')}
                style={{
                  width: '100%', height: 44, fontSize: 16, padding: '0 14px 0 44px',
                  border: '1.5px solid var(--violet-200)', borderRadius: 12,
                  background: '#fff', color: 'var(--navy-900)',
                }}
              />
            </div>
          </div>

          {/* Filtres + sélecteurs / actions de sélection */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', padding: '16px 20px' }}>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {FILTERS.map(f => (
                <button
                  key={f.key}
                  type="button"
                  className={`pill-filter${filter === f.key ? ' is-active' : ''}`}
                  onClick={() => setFilter(f.key)}
                >
                  {f.label}
                  <span className="pill-count">{counts[f.key]}</span>
                </button>
              ))}
            </div>

            {selected.size > 0 ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 14, fontWeight: 700, color: 'var(--navy-900)', fontVariantNumeric: 'tabular-nums' }}>
                  {t(selected.size > 1 ? 'dq.selected.many' : 'dq.selected.one', { n: selected.size })}
                </span>
                <button type="button" className="btn-tonal" style={{ minHeight: 40 }} onClick={reviewSelection}>
                  {t('dq.reviewSel')}
                </button>
                <button type="button" className="btn-text-danger" onClick={() => setRejectOpen(true)}>
                  {t('dq.reject')}
                </button>
              </div>
            ) : (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <MiniSelect<TypeKey>
                  label={t('dq.type')}
                  value={typeFilter}
                  onChange={setTypeFilter}
                  options={[
                    { value: 'all', label: t('dq.all.m') },
                    { value: 'initial', label: t('dq.initial') },
                    { value: 'prolongation', label: t('dq.prolong') },
                  ]}
                />
                <MiniSelect<ModeKey>
                  label={t('dq.mode')}
                  value={modeFilter}
                  onChange={setModeFilter}
                  options={[
                    { value: 'all', label: t('dq.all.f') },
                    { value: 'imprime', label: t('dq.printed') },
                    { value: 'manuscrit', label: t('dq.handwritten') },
                  ]}
                />
              </div>
            )}
          </div>

          {/* Tableau */}
          <div style={{ overflowX: 'auto' }}>
            <table className="file-table">
              <thead>
                <tr>
                  <th style={{ width: 56, padding: '0 6px' }}>
                    <Checkbox checked={allShownSelected} onChange={toggleAll} label={t('dq.selectAll')} />
                  </th>
                  <th>{t('dq.th.emp')}</th>
                  <th>{t('dq.th.nature')}</th>
                  <th>{t('dq.th.period')}</th>
                  <th>{t('dq.th.days')}</th>
                  <th>{t('dq.th.read')}</th>
                  <th>{t('dq.th.status')}</th>
                  <th style={{ width: 120 }} />
                </tr>
              </thead>
              <tbody>
                {shown.length === 0 ? (
                  <tr>
                    <td colSpan={8} style={{ textAlign: 'center', color: 'var(--navy-500)', height: 120 }}>
                      {t('dq.noMatch')}
                    </td>
                  </tr>
                ) : shown.map(doc => {
                  const nm = nameParts(doc.salarie);
                  const days = durationDays(doc.date_debut, doc.date_fin);
                  const done = doc.status === 'done';
                  const conf = doc.read_confidence;
                  const motif = doc.doc_status_reason ? maskText(doc.doc_status_reason.split('|')[0].trim()) : '';
                  const isSel = selected.has(doc.id);
                  const toVerify = doc.doc_status === 'a_verifier' || doc.doc_status === 'bloquant';
                  return (
                    <tr
                      key={doc.id}
                      className={`${done ? 'is-open' : ''}${isSel ? ' is-selected' : ''}`}
                      onClick={done ? () => navigate(`/revue/${doc.id}`) : undefined}
                    >
                      <td style={{ width: 56, padding: '0 6px' }}>
                        <Checkbox checked={isSel} onChange={() => toggleOne(doc.id)} label={t('dq.select', { name: nm.display })} />
                      </td>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
                          <div className="avatar-initials">{nm.initials}</div>
                          <div style={{ minWidth: 0 }}>
                            <p style={{ fontSize: 14, fontWeight: 600, color: 'var(--navy-900)', whiteSpace: 'nowrap' }}>{nm.display}</p>
                            <p title={doc.filename} style={{ fontSize: 12, color: 'var(--navy-500)', maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {doc.filename}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td style={{ fontSize: 14, whiteSpace: 'nowrap' }}>
                        {doc.type_avis === 'initial' ? t('dq.initial') : doc.type_avis === 'prolongation' ? t('dq.prolong') : '—'}
                      </td>
                      <td style={{ fontSize: 14, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                        {fmtPeriod(doc.date_debut, doc.date_fin)}
                      </td>
                      <td style={{ fontSize: 14, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                        {days === null
                          ? '—'
                          : days < 0
                            ? <span style={{ color: 'var(--st-bloquant-fg)', fontWeight: 700 }}>{t('dq.endBeforeStart')}</span>
                            : t('dq.days', { n: days })}
                      </td>
                      <td>
                        {conf != null ? (
                          <div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <div style={{ width: 56, height: 6, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden' }}>
                                <div style={{ height: '100%', width: `${Math.round(conf * 100)}%`, background: readColor(conf), borderRadius: 999 }} />
                              </div>
                              <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--navy-900)', fontVariantNumeric: 'tabular-nums' }}>
                                {Math.round(conf * 100)} %
                              </span>
                            </div>
                            <p style={{ fontSize: 12, color: 'var(--navy-500)' }}>
                              {doc.mode_saisie === 'manuscrit' ? t('dq.handwritten') : doc.mode_saisie === 'imprime' ? t('dq.printed') : ''}
                            </p>
                          </div>
                        ) : <span style={{ color: 'var(--navy-300)' }}>—</span>}
                      </td>
                      <td>
                        <StatusPill doc={doc} />
                        {motif && (
                          <p title={motif} style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 3, maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {motif}
                          </p>
                        )}
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        {done && doc.doc_status !== 'rejete' && (
                          <span className="row-link">{toVerify ? t('dq.verify') : t('dq.open')}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Pied de carte */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 16, flexWrap: 'wrap', padding: '14px 20px' }}>
            <span style={{ fontSize: 13, color: 'var(--navy-500)', fontVariantNumeric: 'tabular-nums' }}>
              {t(shown.length > 1 ? 'dq.shown.many' : 'dq.shown.one', { n: shown.length, total: docs.length })}
            </span>
            <label style={{ display: 'flex', alignItems: 'center', gap: 12, fontSize: 14, color: 'var(--navy-700)' }}>
              <span style={{ fontWeight: 600 }}>{t('dq.threshold')}</span>
              <input
                type="range"
                className="threshold-range"
                min={80}
                max={99}
                step={1}
                value={threshold}
                onChange={e => onThresholdChange(Number(e.target.value))}
                aria-label={t('dq.threshold')}
              />
              <b style={{ minWidth: 44, fontVariantNumeric: 'tabular-nums', color: 'var(--navy-900)' }}>{threshold} %</b>
              {savingThreshold && <IconLoader2 size={16} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite', color: 'var(--violet-600)' }} />}
            </label>
          </div>
        </div>
      )}

      {/* ── Modale de rejet ───────────────────────────────────────── */}
      {rejectOpen && (
        <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setRejectOpen(false); }}>
          <div className="modal-card" style={{ maxWidth: 460 }} role="dialog" aria-modal="true" aria-label={t('dq.modal.title')}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h3 style={{ margin: 0 }}>{t(selected.size > 1 ? 'dq.modal.head.many' : 'dq.modal.head.one', { n: selected.size })}</h3>
              <button type="button" className="app-round-btn" style={{ background: 'var(--navy-100)', color: 'var(--navy-900)' }} onClick={() => setRejectOpen(false)} aria-label={t('dq.close')}>
                <IconX size={20} stroke={1.5} />
              </button>
            </div>
            <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 12 }}>{t('dq.modal.reason')}</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 20 }}>
              {REJECT_REASONS.map(rr => (
                <label
                  key={rr.value}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 10, height: 44, padding: '0 14px', cursor: 'pointer',
                    borderRadius: 12, fontSize: 15, fontWeight: 600, color: 'var(--navy-900)',
                    border: `1.5px solid ${rejectReason === rr.value ? 'var(--violet-600)' : 'var(--navy-200)'}`,
                    background: rejectReason === rr.value ? 'var(--violet-50)' : '#fff',
                  }}
                >
                  <input type="radio" name="reject-reason" checked={rejectReason === rr.value} onChange={() => setRejectReason(rr.value)} style={{ accentColor: 'var(--violet-600)' }} />
                  {t(rr.key)}
                </label>
              ))}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <button type="button" className="btn-secondary" onClick={() => setRejectOpen(false)}>{t('dq.cancel')}</button>
              <button type="button" className="btn-danger" onClick={confirmReject} disabled={rejecting}>
                {rejecting ? t('dq.rejecting') : t('dq.reject')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
