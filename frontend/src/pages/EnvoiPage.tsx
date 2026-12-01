import { useCallback, useEffect, useRef, useState } from 'react';
import { SkeletonList } from '../components/Skeleton';
import { useNavigate } from 'react-router-dom';
import { useI18n } from '../lib/i18n';
import {
  IconCheck,
  IconChevronDown,
  IconCircleCheck,
  IconDownload,
  IconFileSpreadsheet,
  IconLoader2,
} from '@tabler/icons-react';

type Summary = {
  periods: { value: string; label: string; count: number }[];
  period: string | null;
  ready: number;
  nir_alerts: number;
  auto: number;
  days: number;
  not_ready: { a_verifier: number; bloquant: number };
  sent_in_period: number;
  filenames: { xlsx: string; csv: string };
  preview: { nir: string; salarie: string; nature: string; debut: string; fin: string; days: number | null; by: string; alert: string | null }[];
};

type Format = 'xlsx' | 'csv';

function PeriodSelect({ value, options, onChange }: {
  value: string | null;
  options: { value: string; label: string }[];
  onChange: (v: string) => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, []);
  const current = options.find(o => o.value === value)?.label ?? t('ev.noPeriod');
  return (
    <div className="mini-select" ref={ref}>
      <button
        type="button"
        className="mini-select-btn"
        style={{ height: 44, minWidth: 190, justifyContent: 'space-between', borderRadius: 12, fontSize: 15 }}
        disabled={options.length === 0}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen(o => !o)}
      >
        {current}
        <IconChevronDown size={18} stroke={1.5} />
      </button>
      {open && (
        <div className="mini-select-menu" style={{ left: 0, right: 'auto', top: 48 }} role="listbox">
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

export default function EnvoiPage() {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const [period, setPeriod] = useState<string | null>(null);
  const [format, setFormat] = useState<Format>('xlsx');
  const [onlyUnsent, setOnlyUnsent] = useState(false);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState<{ filename: string; rows: number } | null>(null);

  const load = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (period) qs.set('period', period);
      if (onlyUnsent) qs.set('only_unsent', 'true');
      const r = await fetch(`/api/export/summary?${qs}`);
      if (r.ok) setSummary(await r.json());
    } catch (_) { /* ignore */ }
    setLoading(false);
  }, [period, onlyUnsent]);

  useEffect(() => { load(); }, [load]);

  const activePeriod = summary?.period ?? period;
  const monthLabel = (() => {
    const p = summary?.periods.find(x => x.value === activePeriod);
    return p ? p.label.toLowerCase() : new Date().toLocaleDateString(locale, { month: 'long', year: 'numeric' });
  })();

  async function download() {
    if (!summary || summary.ready === 0 || downloading) return;
    setDownloading(true);
    setError('');
    try {
      const r = await fetch('/api/export/download', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ period: activePeriod, format, only_unsent: onlyUnsent }),
      });
      if (!r.ok) {
        const data = await r.json().catch(() => ({}));
        throw new Error(typeof data.detail === 'string' ? data.detail : t('ev.err', { status: r.status }));
      }
      const filename = r.headers.get('X-Export-Filename') || summary.filenames[format];
      const rows = Number(r.headers.get('X-Export-Rows') || summary.ready);
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      setDone({ filename, rows });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    setDownloading(false);
  }

  const notReady = summary ? summary.not_ready.a_verifier + summary.not_ready.bloquant : 0;
  const filename = summary ? summary.filenames[format] : '';

  return (
    <div style={{ paddingBottom: 60 }}>
      {/* ── En-tête ─────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap', marginBottom: 24 }}>
        <div className="screen-title" style={{ marginBottom: 0 }}>
          <span className="hrp-surtitre">{t('ev.eyebrow', { month: monthLabel })}</span>
          <h1>{t('ev.h1.a')}<strong>{t('ev.h1.b')}</strong></h1>
        </div>
        <button className="btn-gradient" onClick={download} disabled={!summary || summary.ready === 0 || downloading}>
          {downloading
            ? <IconLoader2 size={20} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite' }} />
            : <IconDownload size={20} stroke={1.5} />}
          {format === 'xlsx' ? t('ev.dlXlsx') : t('ev.dlCsv')}
        </button>
      </div>

      {error && <p style={{ marginBottom: 16, color: 'var(--st-bloquant-fg)', fontWeight: 600, fontSize: 14 }}>{error}</p>}

      {done && (
        <div role="status" style={{ background: 'var(--navy-900)', color: '#fff', borderRadius: 12, padding: '14px 20px', display: 'flex', alignItems: 'center', gap: 14, marginBottom: 20, flexWrap: 'wrap' }}>
          <IconCircleCheck size={24} stroke={1.5} style={{ color: 'var(--success-on-dark)', flex: '0 0 auto' }} />
          <p style={{ flex: 1, minWidth: 220, fontSize: 15 }}>
            {t(done.rows > 1 ? 'ev.done.many' : 'ev.done.one', { file: done.filename, n: done.rows })}
          </p>
          <button type="button" onClick={() => setDone(null)} style={{ background: 'none', border: 'none', color: 'var(--violet-200)', fontWeight: 700, fontSize: 15, cursor: 'pointer' }}>
            {t('ev.close')}
          </button>
        </div>
      )}

      {/* ── Réglages ────────────────────────────────────────────────── */}
      <div className="card-white" style={{ padding: '20px 24px', marginBottom: 20 }}>
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 28, flexWrap: 'wrap' }}>
          <div>
            <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--navy-500)', marginBottom: 8 }}>{t('ev.period')}</p>
            <PeriodSelect
              value={activePeriod}
              options={(summary?.periods ?? []).map(p => ({ value: p.value, label: p.label }))}
              onChange={setPeriod}
            />
          </div>

          <div>
            <p style={{ fontSize: 13, fontWeight: 700, color: 'var(--navy-500)', marginBottom: 8 }}>{t('ev.format')}</p>
            <div className="format-seg" role="radiogroup" aria-label={t('ev.format')}>
              <button type="button" role="radio" aria-checked={format === 'xlsx'} className={format === 'xlsx' ? 'is-on' : ''} onClick={() => setFormat('xlsx')}>Excel (.xlsx)</button>
              <button type="button" role="radio" aria-checked={format === 'csv'} className={format === 'csv' ? 'is-on' : ''} onClick={() => setFormat('csv')}>CSV</button>
              <button type="button" role="radio" aria-checked={false} disabled title={t('ev.dsnTip')}>{t('ev.dsn')}</button>
            </div>
          </div>

          <label style={{ display: 'flex', alignItems: 'center', gap: 4, height: 44, cursor: 'pointer', fontSize: 15, color: 'var(--navy-900)' }}>
            <button type="button" role="checkbox" aria-checked={onlyUnsent} aria-label={t('ev.onlyUnsent')} className="check-zone" onClick={() => setOnlyUnsent(v => !v)}>
              <span className={`check-box${onlyUnsent ? ' is-on' : ''}`}>{onlyUnsent && <IconCheck size={13} stroke={1.5} />}</span>
            </button>
            {t('ev.onlyUnsent')}
          </label>
        </div>
        <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 14 }}>
          {t('ev.dsnNote')}
        </p>
      </div>

      {/* ── Trois cartes ────────────────────────────────────────────── */}
      <div className="envoi-cards">
        <div className="card-white" style={{ padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('ev.c.ready')}</p>
          <p className="file-card-value">{summary ? summary.ready : '—'}</p>
          {summary && (
            <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>
              {t(summary.auto > 1 ? 'ev.auto.many' : 'ev.auto.one', { n: summary.auto })}
            </p>
          )}
        </div>
        <div className="card-white" style={{ padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('ev.c.days')}</p>
          <p className="file-card-value">{summary ? summary.days : '—'}</p>
          <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>{t('ev.c.sum')}</p>
        </div>
        <div style={{ background: 'var(--amber-bg)', border: '1px solid var(--amber-border)', borderRadius: 12, padding: 22 }}>
          <p style={{ fontSize: 14, color: 'var(--st-verifier-fg)', marginBottom: 6 }}>{t('ev.c.notReady')}</p>
          <p className="file-card-value" style={{ color: 'var(--st-verifier-fg)' }}>{summary ? notReady : '—'}</p>
          {summary && (
            <button
              type="button"
              onClick={() => navigate('/file')}
              style={{ marginTop: 8, background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--st-verifier-fg)', fontWeight: 700, fontSize: 14 }}
            >
              {t(summary.not_ready.bloquant > 1 ? 'ev.notReadyLink.many' : 'ev.notReadyLink.one', { a: summary.not_ready.a_verifier, b: summary.not_ready.bloquant })}
            </button>
          )}
        </div>
      </div>

      {summary && summary.nir_alerts > 0 && (
        <div role="alert" style={{ background: 'var(--amber-bg)', border: '1px solid var(--amber-border)', borderRadius: 12, padding: '14px 20px', marginBottom: 20 }}>
          <p style={{ fontSize: 15, fontWeight: 700, color: 'var(--st-verifier-fg)' }}>
            {t(summary.nir_alerts > 1 ? 'ev.nir.many' : 'ev.nir.one', { n: summary.nir_alerts })}
          </p>
          <p style={{ fontSize: 13, color: 'var(--navy-700)', marginTop: 2 }}>
            {t('ev.nir.text')}
          </p>
        </div>
      )}

      {/* ── Aperçu du fichier ───────────────────────────────────────── */}
      <div className="card-white" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ padding: '18px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <h3 className="card-title" style={{ margin: 0 }}>{t('ev.preview')}</h3>
          {summary && summary.ready > 0 && (
            <span style={{ fontSize: 13, color: 'var(--navy-500)' }}>
              <b style={{ color: 'var(--navy-900)', fontFamily: 'monospace' }}>{filename}</b>
              {' · '}{t(summary.ready > 1 ? 'ev.firstRows.many' : 'ev.firstRows.one', { n: Math.min(7, summary.ready), total: summary.ready })}
            </span>
          )}
        </div>

        {loading ? (
          <div style={{ padding: 24 }}><SkeletonList rows={5} label={t('ev.loading')} /></div>
        ) : !summary || summary.preview.length === 0 ? (
          <div style={{ borderTop: '1px solid var(--navy-200)', padding: '48px 24px', textAlign: 'center' }}>
            <div style={{ width: 64, height: 64, borderRadius: '50%', background: 'var(--violet-50)', color: 'var(--violet-600)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', marginBottom: 14 }}>
              <IconFileSpreadsheet size={28} stroke={1.5} />
            </div>
            <h3 style={{ marginBottom: 6 }}>{t('ev.nothing')}</h3>
            <p style={{ color: 'var(--navy-500)', marginBottom: 20, fontSize: 14 }}>
              {summary && summary.sent_in_period > 0
                ? t('ev.allSent')
                : t('ev.validateFirst')}
            </p>
            <button className="btn-primary" onClick={() => navigate('/file')}>{t('ev.goQueue')}</button>
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="file-table">
              <thead>
                <tr>
                  <th>{t('ev.th.nir')}</th>
                  <th>{t('ev.th.emp')}</th>
                  <th>{t('ev.th.nature')}</th>
                  <th>{t('ev.th.start')}</th>
                  <th>{t('ev.th.end')}</th>
                  <th>{t('ev.th.days')}</th>
                  <th>{t('ev.th.by')}</th>
                </tr>
              </thead>
              <tbody>
                {summary.preview.map((r, i) => (
                  <tr key={i}>
                    <td style={{ fontFamily: 'monospace', fontSize: 13, color: 'var(--navy-600)', whiteSpace: 'nowrap' }}>{r.nir}</td>
                    <td style={{ fontSize: 14, fontWeight: 600, whiteSpace: 'nowrap' }}>{r.salarie}</td>
                    <td style={{ fontSize: 14 }}>{r.nature}</td>
                    <td style={{ fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>{r.debut}</td>
                    <td style={{ fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>{r.fin}</td>
                    <td style={{ fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>{r.days ?? '—'}</td>
                    <td style={{ fontSize: 13, color: r.by === 'Automatique' ? 'var(--navy-500)' : 'var(--violet-700)', fontWeight: r.by === 'Automatique' ? 400 : 600 }}>{r.by === 'Automatique' ? t('ev.auto') : r.by}
                      {r.alert && <span className="status-a-verifier" style={{ marginLeft: 8 }}>{r.alert}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <p style={{ marginTop: 20, fontSize: 12, color: 'var(--navy-500)' }}>
        {t('ev.footnote')}
      </p>
    </div>
  );
}
