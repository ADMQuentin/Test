import { useCallback, useEffect, useRef, useState } from 'react';
import { SkeletonList } from '../components/Skeleton';
import { useNavigate } from 'react-router-dom';
import { useI18n } from '../lib/i18n';
import { IconAlertTriangle, IconCheck, IconDownload, IconFileText, IconLoader2, IconUpload, IconX } from '@tabler/icons-react';

type Rate = { field: string; label: string; imprime: number | null; manuscrit: number | null; all: number | null };
type ErrorRow = {
  field: string; label: string; file: string; mode: string; confidence: number | null;
  truth: string; read: string; outcome: 'revue' | 'bloquant' | 'passee';
};
type Anomaly = { ref: string; anomaly: string; obtained: string | null; expected: string; ok: boolean };
type Data = {
  docs: number; imprime: number; manuscrit: number; threshold: number; has_truth: boolean;
  avg_read_seconds: number | null; pages_per_min: number | null; flagged: number;
  avg_confidence: { field: string; label: string; value: number }[];
  fields_read_ok?: number; fields_total?: number; rate?: number | null;
  rate_imprime?: number | null; rate_manuscrit?: number | null;
  rates?: Rate[]; errors?: ErrorRow[]; errors_passed?: number; errors_passed_fields?: string[]; anomalies?: Anomaly[];
};

type Seg = 'all' | 'imprime' | 'manuscrit';

function rateColor(v: number | null): string {
  if (v == null) return 'var(--navy-300)';
  return v >= 90 ? 'var(--st-valide-fg)' : v >= 75 ? 'var(--st-verifier-fg)' : 'var(--st-bloquant-fg)';
}

const fmt = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v)} %`);

function StatusLabel({ s }: { s: string | null }) {
  const { t } = useI18n();
  if (s === 'valide') return <span className="status-valide">{t('rl.s.valid')}</span>;
  if (s === 'a_verifier') return <span className="status-a-verifier">{t('rl.s.check')}</span>;
  if (s === 'bloquant') return <span className="status-bloquant">{t('rl.s.blocking')}</span>;
  if (s === 'valide_ou_a_verifier') return <span className="status-attente">{t('rl.s.validOrCheck')}</span>;
  return <span className="status-attente">{t('rl.s.untreated')}</span>;
}

export default function FiabilitePage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [data, setData] = useState<Data | null>(null);
  const [loading, setLoading] = useState(true);
  const [seg, setSeg] = useState<Seg>('all');
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const r = await fetch('/api/reliability');
      if (r.ok) setData(await r.json());
    } catch (_) { /* ignore */ }
    setLoading(false);
  }, []);

  useEffect(() => { load(); }, [load]);

  async function onPick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setUploading(true);
    setError('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await fetch('/api/reliability/truth', { method: 'POST', body: fd });
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new Error(typeof d.detail === 'string' ? d.detail : t('rl.err', { status: r.status }));
      }
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
    setUploading(false);
  }

  if (loading) {
    return (
      <div style={{ padding: '24px 0' }}><SkeletonList rows={6} label={t('rl.loading')} /></div>
    );
  }

  const d = data;
  const hasTruth = !!d?.has_truth;
  const pct = Math.round((d?.threshold ?? 0.9) * 100);
  const nDocs = d?.docs ?? 0;
  const passed = d?.errors_passed ?? 0;
  const errors = d?.errors ?? [];

  return (
    <div style={{ paddingBottom: 60 }}>
      {/* ── En-tête ─────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap', marginBottom: 24 }}>
        <div className="screen-title" style={{ marginBottom: 0 }}>
          <span className="hrp-surtitre">
            {t('rl.eyebrow', { n: t(nDocs > 1 ? 'rl.docs.many' : 'rl.docs.one', { n: nDocs }), p: t((d?.imprime ?? 0) > 1 ? 'rl.printed.many' : 'rl.printed.one', { n: d?.imprime ?? 0 }), m: t((d?.manuscrit ?? 0) > 1 ? 'rl.hand.many' : 'rl.hand.one', { n: d?.manuscrit ?? 0 }) })}
          </span>
          <h1>{t('rl.h1.a')}<strong>{t('rl.h1.b')}</strong></h1>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          <input ref={fileRef} type="file" accept=".csv,text/csv" style={{ display: 'none' }} onChange={onPick} />
          <button className="btn-tonal" onClick={() => fileRef.current?.click()} disabled={uploading}>
            {uploading ? <IconLoader2 size={20} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite' }} /> : <IconUpload size={20} stroke={1.5} />}
            {t('rl.importTruth')}
          </button>
          <a className="btn-secondary" href="/api/reliability/report.csv" download="rapport_fiabilite.csv">
            <IconDownload size={20} stroke={1.5} />
            {t('rl.exportCsv')}
          </a>
        </div>
      </div>

      {error && <p style={{ marginBottom: 16, color: 'var(--st-bloquant-fg)', fontWeight: 600, fontSize: 14 }}>{error}</p>}

      {!hasTruth && (
        <div style={{ background: 'var(--amber-bg)', border: '1px solid var(--amber-border)', borderRadius: 12, padding: '14px 20px', display: 'flex', alignItems: 'center', gap: 12, marginBottom: 20 }}>
          <IconAlertTriangle size={22} stroke={1.5} style={{ color: 'var(--st-verifier-fg)', flex: '0 0 auto' }} />
          <p style={{ fontSize: 15, color: 'var(--st-verifier-fg)', fontWeight: 600 }}>
            {t('rl.needTruth')}
          </p>
        </div>
      )}

      {nDocs === 0 && (
        <div className="card-white" style={{ textAlign: 'center', padding: '56px 24px' }}>
          <div style={{ width: 72, height: 72, borderRadius: '50%', background: 'var(--violet-50)', color: 'var(--violet-600)', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', marginBottom: 18 }}>
            <IconFileText size={32} stroke={1.5} />
          </div>
          <h2 style={{ marginBottom: 8 }}>{t('rl.none.a')}<strong>{t('rl.none.b')}</strong></h2>
          <p style={{ color: 'var(--navy-500)', marginBottom: 22 }}>
            {t('rl.none.text')}
          </p>
          <button className="btn-primary" onClick={() => navigate('/import')}>{t('rl.goImport')}</button>
        </div>
      )}

      {nDocs > 0 && !hasTruth && d && (
        <>
          <div className="fiab-cards">
            <div className="card-white" style={{ padding: 22 }}>
              <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('rl.throughput')}</p>
              <p className="file-card-value">{d.pages_per_min ?? '—'}<b style={{ fontSize: 18, fontWeight: 700, marginLeft: 6 }}>{t('rl.pagesMin')}</b></p>
              <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>
                {d.avg_read_seconds != null ? t('rl.avgSeconds', { n: Math.round(d.avg_read_seconds) }) : '—'}
              </p>
            </div>
            <div className="card-white" style={{ padding: 22 }}>
              <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('rl.flagged')}</p>
              <p className="file-card-value" style={{ color: 'var(--st-verifier-fg)' }}>{d.flagged}<b style={{ fontSize: 18, fontWeight: 700, marginLeft: 6 }}>/ {nDocs}</b></p>
            </div>
          </div>

          <div className="card-white">
            <h3 className="card-title" style={{ marginBottom: 16 }}>{t('rl.avgConf')}</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {d.avg_confidence.map(c => {
                const v = c.value * 100;
                return (
                  <div key={c.field} style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                    <span style={{ width: 180, fontSize: 14, color: 'var(--navy-900)' }}>{c.label}</span>
                    <div style={{ flex: 1, height: 10, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden' }}>
                      <div style={{ height: '100%', width: `${v}%`, background: 'var(--navy-900)', borderRadius: 999 }} />
                    </div>
                    <b style={{ width: 52, textAlign: 'right', color: rateColor(v), fontVariantNumeric: 'tabular-nums' }}>{Math.round(v)} %</b>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}

      {nDocs > 0 && hasTruth && d && (
        <>
          {/* ── Quatre cartes ───────────────────────────────────────── */}
          <div className="fiab-cards">
            <div style={{ background: 'var(--navy-900)', color: '#fff', borderRadius: 12, padding: 22 }}>
              <p style={{ fontSize: 14, color: 'var(--violet-200)', marginBottom: 6 }}>{t('rl.c.ok')}</p>
              <p className="file-card-value" style={{ color: '#fff' }}>
                {d.rate != null ? Math.round(d.rate) : '—'}<b style={{ fontSize: 18, fontWeight: 700, marginLeft: 6 }}>%</b>
              </p>
              <p style={{ fontSize: 13, color: 'var(--on-dark-muted)', marginTop: 6 }}>
                {t('rl.fieldsOf', { ok: d.fields_read_ok ?? 0, total: d.fields_total ?? 0 })}
              </p>
            </div>

            <div className="card-white" style={{ padding: 22 }}>
              <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('rl.c.vs')}</p>
              <div style={{ display: 'flex', gap: 24 }}>
                <p className="file-card-value" style={{ color: 'var(--navy-900)' }}>{d.rate_imprime != null ? Math.round(d.rate_imprime) : '—'}<b style={{ fontSize: 16, fontWeight: 700 }}> %</b></p>
                <p className="file-card-value" style={{ color: 'var(--violet-500)' }}>{d.rate_manuscrit != null ? Math.round(d.rate_manuscrit) : '—'}<b style={{ fontSize: 16, fontWeight: 700 }}> %</b></p>
              </div>
              <div style={{ display: 'flex', gap: 16, marginTop: 8, fontSize: 12, color: 'var(--navy-500)' }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><i style={{ width: 10, height: 10, background: 'var(--navy-900)', display: 'inline-block', borderRadius: 2 }} />{t('rl.printed')}</span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><i style={{ width: 10, height: 10, background: 'var(--violet-300)', display: 'inline-block', borderRadius: 2 }} />{t('rl.handwritten')}</span>
              </div>
            </div>

            <div className="card-white" style={{ padding: 22 }}>
              <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('rl.throughput')}</p>
              <p className="file-card-value">{d.pages_per_min != null ? Math.round(d.pages_per_min) : '—'}<b style={{ fontSize: 18, fontWeight: 700, marginLeft: 6 }}>{t('rl.pagesMin')}</b></p>
              <p style={{ fontSize: 13, color: 'var(--navy-500)', marginTop: 6 }}>
                {d.avg_read_seconds != null ? t('rl.avgSeconds', { n: Math.round(d.avg_read_seconds) }) : '—'}
              </p>
            </div>

            <div className="card-white" style={{ padding: 22 }}>
              <p style={{ fontSize: 14, color: 'var(--navy-500)', marginBottom: 6 }}>{t('rl.flagged')}</p>
              <p className="file-card-value" style={{ color: 'var(--st-verifier-fg)' }}>{d.flagged}<b style={{ fontSize: 18, fontWeight: 700, marginLeft: 6 }}>/ {nDocs}</b></p>
              <p style={{ fontSize: 13, marginTop: 6, color: passed > 0 ? 'var(--st-bloquant-fg)' : 'var(--navy-500)', fontWeight: passed > 0 ? 700 : 400 }}>
                {t('rl.passed', { n: passed })}
              </p>
            </div>
          </div>

          <div className="fiab-main">
            {/* ── Taux par champ ──────────────────────────────────────── */}
            <div className="card-white">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 18 }}>
                <h3 className="card-title" style={{ margin: 0 }}>{t('rl.ratesTitle')}</h3>
                <div className="format-seg" role="radiogroup" aria-label={t('rl.mode')}>
                  {([['all', t('rl.all')], ['imprime', t('rl.printed')], ['manuscrit', t('rl.handwritten')]] as [Seg, string][]).map(([k, l]) => (
                    <button key={k} type="button" role="radio" aria-checked={seg === k} className={seg === k ? 'is-on' : ''} onClick={() => setSeg(k)}>{l}</button>
                  ))}
                </div>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                {(d.rates ?? []).map(r => {
                  const shown = seg === 'all' ? r.all : r[seg];
                  return (
                    <div key={r.field} style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                      <span style={{ width: 180, flex: '0 0 180px', fontSize: 14, color: 'var(--navy-900)' }}>{r.label}</span>
                      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 4 }}>
                        {(seg === 'all' || seg === 'imprime') && (
                          <div style={{ height: 10, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${r.imprime ?? 0}%`, background: 'var(--navy-900)', borderRadius: 999 }} />
                          </div>
                        )}
                        {(seg === 'all' || seg === 'manuscrit') && (
                          <div style={{ height: 10, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${r.manuscrit ?? 0}%`, background: 'var(--violet-300)', borderRadius: 999 }} />
                          </div>
                        )}
                      </div>
                      <b style={{ width: 52, textAlign: 'right', color: rateColor(shown), fontVariantNumeric: 'tabular-nums' }}>{fmt(shown)}</b>
                    </div>
                  );
                })}
              </div>
              <p style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 18 }}>
                {t('rl.rule')}
              </p>
            </div>

            {/* ── Erreurs relevées + À retenir ────────────────────────── */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div className="card-white">
                <h3 className="card-title" style={{ marginBottom: 14 }}>{t('rl.errors')}</h3>
                {errors.length === 0 ? (
                  <p style={{ fontSize: 14, color: 'var(--navy-500)' }}>{t('rl.noErrors')}</p>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 14, maxHeight: 420, overflowY: 'auto' }}>
                    {errors.map((e, i) => (
                      <div key={i} style={{ paddingBottom: 14, borderBottom: i < errors.length - 1 ? '1px solid var(--navy-200)' : 'none' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                          <b style={{ fontSize: 14 }}>{e.label}</b>
                          {e.outcome === 'revue' && <span className="status-a-verifier">{t('rl.o.review')}</span>}
                          {e.outcome === 'bloquant' && <span className="status-bloquant">{t('rl.o.blocking')}</span>}
                          {e.outcome === 'passee' && <span className="pill-solid-red">{t('rl.o.passed')}</span>}
                        </div>
                        <p style={{ fontSize: 14, color: 'var(--navy-900)' }}>{t('rl.truthRead', { truth: e.truth, read: e.read })}</p>
                        <p style={{ fontSize: 12, color: 'var(--navy-500)', marginTop: 2 }}>
                          {e.file} · {e.mode === 'manuscrit' ? t('rl.handwritten') : t('rl.printed')}
                          {e.confidence != null ? t('rl.confidence', { n: Math.round(e.confidence * 100) }) : ''}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div style={{ background: 'var(--violet-50)', borderRadius: 12, padding: 20 }}>
                <span className="hrp-surtitre" style={{ marginBottom: 8 }}>{t('rl.remember')}</span>
                <p style={{ fontSize: 15, lineHeight: 1.5, color: 'var(--navy-900)' }}>
                  {passed === 0
                    ? t('rl.allStopped', { pct })
                    : t(passed > 1 ? 'rl.passedMany' : 'rl.passedOne', { n: passed, fields: (d.errors_passed_fields ?? []).join(', ') })}
                </p>
              </div>
            </div>
          </div>

          {/* ── Anomalies attendues ─────────────────────────────────── */}
          <div className="card-white" style={{ padding: 0, overflow: 'hidden' }}>
            <div style={{ padding: '18px 20px' }}>
              <h3 className="card-title" style={{ margin: 0 }}>{t('rl.expected')}</h3>
            </div>
            {(d.anomalies ?? []).length === 0 ? (
              <p style={{ padding: '0 20px 20px', fontSize: 14, color: 'var(--navy-500)' }}>{t('rl.noAnomaly')}</p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="file-table">
                  <thead>
                    <tr><th>{t('rl.th.doc')}</th><th>{t('rl.th.anomaly')}</th><th>{t('rl.th.got')}</th><th>{t('rl.th.expected')}</th><th style={{ width: 70 }} /></tr>
                  </thead>
                  <tbody>
                    {(d.anomalies ?? []).map(a => (
                      <tr key={a.ref}>
                        <td style={{ fontWeight: 600, fontSize: 14 }}>{a.ref}</td>
                        <td style={{ fontSize: 14 }}>{a.anomaly}</td>
                        <td><StatusLabel s={a.obtained} /></td>
                        <td><StatusLabel s={a.expected} /></td>
                        <td>
                          {a.ok
                            ? <span style={{ color: 'var(--st-valide-fg)' }} aria-label={t('rl.conform')}><IconCheck size={22} stroke={1.5} /></span>
                            : <span style={{ color: 'var(--st-bloquant-fg)' }} aria-label={t('rl.gap')}><IconX size={22} stroke={1.5} /></span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
