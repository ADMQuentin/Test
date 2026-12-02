import { useEffect, useRef, useState } from 'react';
import ModelAdvanced from '../components/ModelAdvanced';
import TimeSavedSettings from '../components/TimeSavedSettings';
import { Link, useNavigate } from 'react-router-dom';
import { useI18n } from '../lib/i18n';
import {
  IconFileText,
  IconSearch,
  IconClipboardList,
  IconFolder,
  IconAlertTriangle,
  IconCircleCheck,
  IconCircleX,
  IconLoader2,
  IconChartBar,
  IconRefresh,
  IconTrash,
  IconCircleCheck as IconCircleCheckFill,
  IconBan,
  IconShieldLock,
  IconChevronRight,
} from '@tabler/icons-react';

// ── Types ──────────────────────────────────────────────────────────────────

type AdminStats = {
  documents: number;
  extracted_fields: number;
  actions: number;
  exports: number;
  upload_files: number;
  upload_size_mb: number;
};

type ResetStep = 'idle' | 'confirm' | 'resetting' | 'done' | 'error';

type DiagRow = {
  doc_id: string;
  filename: string | null;
  statut_obtenu: string;
  statut_attendu: string;
  ok: boolean;
  motif: string;
  mode_saisie: string;
};

type FpRow = {
  filename: string;
  statut_obtenu: string;
  motif: string;
  mode_saisie: string;
};

type DiagResult = {
  resume: {
    total_documents: number;
    bloquants: number;
    a_verifier: number;
    valides: number;
    cibles_correctes: number;
    cibles_total: number;
  };
  table_cibles: DiagRow[];
  faux_positifs_a_verifier: FpRow[];
};

// ── Status pill ────────────────────────────────────────────────────────────

const STATUS_KEY: Record<string, string> = { bloquant: 'ad.s.blocking', a_verifier: 'ad.s.check', valide: 'ad.s.valid', 'non traité': 'ad.s.untreated' };

function StatusPill({ status }: { status: string }) {
  const { t } = useI18n();
  const STATUS_LABEL: Record<string, string> = Object.fromEntries(Object.entries(STATUS_KEY).map(([k, v]) => [k, t(v)]));
  STATUS_LABEL['?'] = '?';
  if (status === 'bloquant') {
    return (
      <span className="status-bloquant">
        <IconBan size={11} stroke={1.5} style={{ color: 'var(--status-err-icon)' }} />
        {STATUS_LABEL[status] ?? status}
      </span>
    );
  }
  if (status === 'a_verifier') {
    return (
      <span className="status-a-verifier">
        <IconAlertTriangle size={11} stroke={1.5} style={{ color: 'var(--status-warn-icon)' }} />
        {STATUS_LABEL[status] ?? status}
      </span>
    );
  }
  if (status === 'valide') {
    return (
      <span className="status-valide">
        <IconCircleCheck size={11} stroke={1.5} style={{ color: 'var(--status-ok-icon)' }} />
        {STATUS_LABEL[status] ?? status}
      </span>
    );
  }
  return <span style={{ fontSize: 12, color: 'var(--hrp-gris)' }}>{STATUS_LABEL[status] ?? status}</span>;
}

// ── Component ──────────────────────────────────────────────────────────────

export default function AdminPage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [step, setStep] = useState<ResetStep>('idle');
  const [result, setResult] = useState<{ deleted_rows: number; deleted_files: number } | null>(null);
  const [errorMsg, setErrorMsg] = useState('');
  const [confirmText, setConfirmText] = useState('');
  const [diag, setDiag] = useState<DiagResult | null>(null);
  const [diagLoading, setDiagLoading] = useState(false);
  const CONFIRM_WORD = t('ad.confirmWord');
  const [demoMsg, setDemoMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [seedReady, setSeedReady] = useState<boolean | null>(null);
  const [prog, setProg] = useState<{ total: number; read: number; running: boolean } | null>(null);
  const [demoStarting, setDemoStarting] = useState(false);
  const demoBusy = demoStarting || !!prog?.running;
  useEffect(() => { fetchStats(); }, []);

  async function fetchStats() {
    try {
      const r = await fetch('/api/admin/stats');
      if (r.ok) setStats(await r.json());
    } catch (_) {}
  }

  async function fetchDiag() {
    setDiagLoading(true);
    try {
      const r = await fetch('/api/admin/diagnostic');
      if (r.ok) setDiag(await r.json());
    } catch (_) {}
    setDiagLoading(false);
  }

  async function fetchSeed() {
    try {
      const r = await fetch('/api/admin/demo-seed');
      if (r.ok) setSeedReady((await r.json()).ready);
    } catch (_) {}
  }

  async function fetchProg() {
    try {
      const r = await fetch('/api/admin/reset-demo/status');
      if (r.ok) setProg(await r.json());
    } catch (_) {}
  }

  useEffect(() => { fetchSeed(); fetchProg(); }, []);

  // Poll while the demo is being read
  useEffect(() => {
    if (!prog?.running) return;
    const timer = setInterval(fetchProg, 1500);
    return () => clearInterval(timer);
  }, [prog?.running]);

  // Message when a run finishes
  const wasRunning = useRef(false);
  useEffect(() => {
    if (prog?.running) { wasRunning.current = true; return; }
    if (wasRunning.current && prog) {
      wasRunning.current = false;
      setDemoMsg({ ok: true, text: t('ad.demoReady', { n: prog.read }) });
      fetchStats();
    }
  }, [prog?.running]);

  async function handleDemoReset() {
    setDemoStarting(true);
    setDemoMsg(null);
    try {
      const r = await fetch('/api/admin/reset-demo', { method: 'POST' });
      if (!r.ok) {
        let detail = `HTTP ${r.status}`;
        try { detail = (await r.json()).detail || detail; } catch (_) {}
        throw new Error(detail);
      }
      const d = await r.json().catch(() => ({}));
      if (d.instant) {
        // Demo set loaded from the one shipped with the app: no reading to wait for.
        setDemoMsg({ ok: true, text: t('ad.demoReady2', { arrived: d.arrived, box: d.in_box }) });
        fetchStats();
        fetchSeed();
      }
      await fetchProg();
    } catch (e) {
      setDemoMsg({ ok: false, text: String(e instanceof Error ? e.message : e) });
    }
    setDemoStarting(false);
  }

  async function handleReset() {
    setStep('resetting');
    try {
      const r = await fetch('/api/admin/reset', { method: 'DELETE' });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const data = await r.json();
      setResult({ deleted_rows: data.deleted_rows, deleted_files: data.deleted_files });
      setStep('done');
      setStats(null);
      setDiag(null);
    } catch (e) {
      setErrorMsg(String(e));
      setStep('error');
    }
  }

  // Stat items config
  const statItems = stats ? [
    { Icon: IconFileText,      label: t('ad.documents'),                      val: stats.documents },
    { Icon: IconSearch,        label: t('ad.fields'),                         val: stats.extracted_fields },
    { Icon: IconClipboardList, label: t('ad.journal'),                        val: stats.actions },
    { Icon: IconFolder,        label: t('ad.files', { mb: stats.upload_size_mb }),  val: stats.upload_files },
  ] : [];

  return (
    <div>

      <div style={{ maxWidth: 760, margin: '0 auto', padding: '0 0 80px' }}>

        {/* ── Page title ────────────────────────────────────────────────── */}
        <div style={{ marginBottom: 36 }}>
          <p className="hrp-surtitre" style={{ marginBottom: 10 }}>{t('ad.eyebrow')}</p>
          <h1 style={{ fontSize: 36, marginBottom: 8 }}>
            {t('ad.h1.a')}<strong>{t('ad.h1.b')}</strong>
          </h1>
          <p style={{ color: 'var(--hrp-gris)' }}>
            {t('ad.lead')}
          </p>
        </div>

        <ModelAdvanced />

        <Link to="/parametres/securite" className="card-white" style={{ marginBottom: 24, display: 'flex', alignItems: 'center', gap: 14, textDecoration: 'none', color: 'inherit' }}>
          <IconShieldLock size={22} stroke={1.5} style={{ color: 'var(--hrp-violet)', flexShrink: 0 }} />
          <span style={{ flex: 1 }}>
            <b style={{ display: 'block', color: 'var(--hrp-nuit)', fontSize: 15 }}>{t('ad.secLog')}</b>
            <span style={{ fontSize: 14, color: 'var(--hrp-gris)' }}>{t('ad.secLog.text')}</span>
          </span>
          <IconChevronRight size={18} stroke={1.5} style={{ color: 'var(--navy-500)' }} />
        </Link>

        <TimeSavedSettings />

        {/* ── Stats ─────────────────────────────────────────────────────── */}
        {stats && step === 'idle' && (
          <div className="card-white" style={{ marginBottom: 24 }}>
            <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', marginBottom: 16, fontSize: 15 }}>
              {t('ad.dbState')}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              {statItems.map(({ Icon, label, val }) => (
                <div
                  key={label}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 14,
                    padding: '14px 16px',
                    background: 'var(--hrp-violet-pale)',
                    borderRadius: 10,
                    border: '1px solid rgba(109,19,236,0.2)',
                  }}
                >
                  <Icon size={22} stroke={1.5} style={{ color: 'var(--hrp-violet)', flexShrink: 0 }} />
                  <div>
                    <p style={{ fontSize: 22, fontWeight: 700, color: 'var(--hrp-nuit)', lineHeight: 1.1 }}>{val}</p>
                    <p style={{ fontSize: 12, color: 'var(--hrp-gris)' }}>{label}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ── Réinitialiser la démo (distinct de la purge) ──────────────── */}
        <div className="card-white" style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 260 }}>
              <p className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                <IconRefresh size={20} stroke={1.5} style={{ color: 'var(--violet-600)' }} />
                {t('ad.resetDemo')}
              </p>
              <p style={{ fontSize: 14, color: 'var(--hrp-gris)', lineHeight: 1.6 }}>
                {t('ad.resetText')}
              </p>
            </div>
            <button className="btn-secondary" onClick={handleDemoReset} disabled={demoBusy || seedReady === false}>
              {demoBusy
                ? <><IconLoader2 size={16} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite' }} />{t('ad.resetting')}</>
                : <><IconRefresh size={16} stroke={1.5} />{t('ad.resetDemo')}</>}
            </button>
          </div>
          {seedReady === false && (
            <p style={{ marginTop: 12, fontSize: 13, fontWeight: 600, color: 'var(--navy-500)' }}>
              {t('ad.seedMissing')}
            </p>
          )}
          {prog && prog.total > 0 && prog.running && (
            <div style={{ marginTop: 16 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 6 }}>
                <span style={{ color: 'var(--navy-500)' }}>{t('ad.readingNotices')}</span>
                <b style={{ fontVariantNumeric: 'tabular-nums' }}>{t('ad.readProgress', { read: prog.read, total: prog.total })}</b>
              </div>
              <div style={{ height: 6, background: 'var(--navy-100)', borderRadius: 999, overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${(prog.read / prog.total) * 100}%`, background: 'var(--violet-600)', transition: 'width 400ms var(--ease)' }} />
              </div>
            </div>
          )}
          {demoMsg && (
            <p style={{ marginTop: 12, fontSize: 13, fontWeight: 600, color: demoMsg.ok ? 'var(--st-valide-fg)' : 'var(--st-bloquant-fg)' }}>
              {demoMsg.text}
            </p>
          )}
        </div>

        {/* ── Diagnostic ────────────────────────────────────────────────── */}
        <div className="card-white" style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
            <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', fontSize: 15, display: 'flex', alignItems: 'center', gap: 8 }}>
              <IconChartBar size={18} stroke={1.5} style={{ color: 'var(--hrp-violet)' }} />
              {t('ad.diag')}
            </p>
            <button
              onClick={fetchDiag}
              disabled={diagLoading}
              className="btn-secondary"
              style={{ padding: '7px 14px', fontSize: 13, cursor: diagLoading ? 'wait' : 'pointer' }}
            >
              {diagLoading
                ? <><IconLoader2 size={14} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite' }} />{t('ad.loading')}</>
                : <><IconRefresh size={14} stroke={1.5} />{t('ad.runDiag')}</>
              }
            </button>
          </div>

          {!diag && !diagLoading && (
            <p style={{ color: 'var(--hrp-gris)', fontSize: 14 }}>
              {t('ad.diag.text')}
            </p>
          )}

          {diag && (
            <>
              {/* Résumé */}
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
                {[
                  { label: t('ad.sum.total'),             val: diag.resume.total_documents,  accentColor: 'var(--hrp-violet)',  bg: 'var(--hrp-violet-pale)' },
                  { label: t('ad.sum.blocking'),                val: diag.resume.bloquants,         accentColor: 'var(--hrp-orange)',  bg: 'var(--status-err-bg)' },
                  { label: t('ad.sum.check'),                val: diag.resume.a_verifier,        accentColor: 'var(--hrp-nuit)',   bg: 'var(--status-warn-bg)' },
                  { label: t('ad.sum.valid'),                  val: diag.resume.valides,           accentColor: 'var(--hrp-violet)',  bg: 'var(--status-ok-bg)' },
                  { label: t('ad.sum.targets', { n: diag.resume.cibles_total }), val: diag.resume.cibles_correctes, accentColor: 'var(--hrp-violet)', bg: 'var(--hrp-violet-pale)' },
                ].map(({ label, val, accentColor, bg }) => (
                  <div
                    key={label}
                    style={{
                      padding: '8px 14px',
                      borderRadius: 8,
                      background: bg,
                      border: '1px solid var(--hrp-bordure)',
                    }}
                  >
                    <p style={{ fontSize: 22, fontWeight: 700, color: accentColor, lineHeight: 1 }}>{val}</p>
                    <p style={{ fontSize: 11, color: 'var(--hrp-gris)', marginTop: 2 }}>{label}</p>
                  </div>
                ))}
              </div>

              {/* Table des 9 cibles */}
              <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', fontSize: 14, marginBottom: 10 }}>
                {t('ad.targets9')}
              </p>
              <div style={{ overflowX: 'auto', marginBottom: 24 }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: 'var(--hrp-violet-pale)' }}>
                      {[t('ad.th.id'), t('ad.th.mode'), t('ad.th.got'), t('ad.th.expected'), t('ad.th.ok'), t('ad.th.reason')].map(h => (
                        <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontWeight: 700, color: 'var(--hrp-nuit)', whiteSpace: 'nowrap' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {diag.table_cibles.map((row, i) => (
                      <tr
                        key={row.doc_id}
                        style={{
                          borderBottom: '1px solid var(--hrp-bordure)',
                          background: i % 2 === 0 ? 'var(--hrp-blanc)' : 'var(--hrp-lavande)',
                        }}
                      >
                        <td style={{ padding: '10px 12px', fontWeight: 700, color: 'var(--hrp-nuit)' }}>{row.doc_id}</td>
                        <td style={{ padding: '10px 12px', color: 'var(--hrp-gris)', fontSize: 12 }}>{row.mode_saisie}</td>
                        <td style={{ padding: '10px 12px' }}><StatusPill status={row.statut_obtenu} /></td>
                        <td style={{ padding: '10px 12px' }}><StatusPill status={row.statut_attendu} /></td>
                        <td style={{ padding: '10px 12px', textAlign: 'center' }}>
                          {row.ok
                            ? <IconCircleCheck size={16} stroke={1.5} style={{ color: 'var(--hrp-violet)' }} />
                            : <IconCircleX    size={16} stroke={1.5} style={{ color: 'var(--hrp-orange)' }} />
                          }
                        </td>
                        <td style={{ padding: '10px 12px', color: 'var(--hrp-gris)', maxWidth: 280, fontSize: 12 }}>
                          {row.motif ? row.motif.split(' | ')[0] : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Faux positifs */}
              <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', fontSize: 14, marginBottom: 10 }}>
                {t('ad.fp', { n: diag.faux_positifs_a_verifier.length })}
              </p>
              {diag.faux_positifs_a_verifier.length === 0 ? (
                <p style={{ color: 'var(--hrp-violet)', fontSize: 13, display: 'flex', alignItems: 'center', gap: 6 }}>
                  <IconCircleCheckFill size={16} stroke={1.5} />
                  {t('ad.noFp')}
                </p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: 'var(--status-warn-bg)' }}>
                        {[t('ad.fp.file'), t('ad.fp.mode'), t('ad.fp.status'), t('ad.fp.reason')].map(h => (
                          <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontWeight: 700, color: 'var(--hrp-nuit)', whiteSpace: 'nowrap' }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {diag.faux_positifs_a_verifier.map((row, i) => (
                        <tr
                          key={row.filename + i}
                          style={{
                            borderBottom: '1px solid var(--hrp-bordure)',
                            background: i % 2 === 0 ? 'var(--hrp-blanc)' : 'var(--hrp-lavande)',
                          }}
                        >
                          <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--hrp-nuit)' }}>{row.filename}</td>
                          <td style={{ padding: '10px 12px', color: 'var(--hrp-gris)', fontSize: 12 }}>{row.mode_saisie}</td>
                          <td style={{ padding: '10px 12px' }}><StatusPill status={row.statut_obtenu} /></td>
                          <td style={{ padding: '10px 12px', color: 'var(--hrp-gris)', maxWidth: 320, fontSize: 12 }}>
                            {row.motif || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>

        {/* ── Reset zone — idle ──────────────────────────────────────────── */}
        {step === 'idle' && (
          <div
            style={{
              border: '1px solid rgba(250,121,46,0.35)',
              borderRadius: 12,
              background: 'var(--status-err-bg)',
              padding: 24,
            }}
          >
            <div style={{ display: 'flex', gap: 14, marginBottom: 16, alignItems: 'flex-start' }}>
              <IconAlertTriangle size={24} stroke={1.5} style={{ color: 'var(--hrp-orange)', flexShrink: 0, marginTop: 2 }} />
              <div>
                <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', marginBottom: 4 }}>
                  {t('ad.purge')}
                </p>
                <p style={{ fontSize: 14, color: 'var(--hrp-gris)', lineHeight: 1.6 }}>
                  {t('ad.purge.a')}<strong>{t('ad.purge.b')}</strong>{t('ad.purge.c')}<strong>{t('ad.purge.d')}</strong>{t('ad.purge.e')}
                </p>
              </div>
            </div>
            <button className="btn-destructif" onClick={() => setStep('confirm')}>
              <IconTrash size={16} stroke={1.5} style={{ color: 'var(--hrp-orange)' }} />
              {t('ad.purgeBtn')}
            </button>
          </div>
        )}

        {/* ── Reset zone — confirm ───────────────────────────────────────── */}
        {step === 'confirm' && (
          <div
            className="panel-shadow"
            style={{
              border: '2px solid var(--hrp-orange)',
              borderRadius: 12,
              background: 'var(--hrp-blanc)',
              padding: 28,
            }}
          >
            <p style={{ fontWeight: 700, color: 'var(--hrp-orange)', fontSize: 16, marginBottom: 8 }}>
              {t('ad.confirmTitle')}
            </p>
            <p style={{ color: 'var(--hrp-gris)', fontSize: 14, marginBottom: 20, lineHeight: 1.6 }}>
              {t('ad.type.a')}<strong style={{ color: 'var(--hrp-nuit)', fontFamily: 'monospace' }}>{CONFIRM_WORD}</strong>{t('ad.type.b')}
            </p>
            <input
              type="text"
              autoFocus
              placeholder={t('ad.type.ph', { word: CONFIRM_WORD })}
              value={confirmText}
              onChange={e => setConfirmText(e.target.value.toUpperCase())}
              onKeyDown={e => { if (e.key === 'Enter' && confirmText === CONFIRM_WORD) handleReset(); }}
              style={{
                width: '100%',
                padding: '10px 14px',
                borderRadius: 8,
                border: `2px solid ${confirmText === CONFIRM_WORD ? 'var(--hrp-orange)' : 'var(--hrp-bordure)'}`,
                fontSize: 15,
                fontFamily: 'monospace',
                fontWeight: 700,
                outline: 'none',
                marginBottom: 16,
                boxSizing: 'border-box' as const,
                letterSpacing: '0.05em',
              }}
            />
            <div style={{ display: 'flex', gap: 10 }}>
              <button
                onClick={() => { setStep('idle'); setConfirmText(''); }}
                className="btn-secondary"
              >
                {t('ad.cancel')}
              </button>
              <button
                disabled={confirmText !== CONFIRM_WORD}
                onClick={handleReset}
                className="btn-destructif"
                style={{
                  opacity: confirmText !== CONFIRM_WORD ? 0.4 : 1,
                  cursor: confirmText !== CONFIRM_WORD ? 'not-allowed' : 'pointer',
                }}
              >
                <IconTrash size={16} stroke={1.5} style={{ color: 'var(--hrp-orange)' }} />
                {t('ad.confirmPurge')}
              </button>
            </div>
          </div>
        )}

        {/* ── Reset zone — in progress ───────────────────────────────────── */}
        {step === 'resetting' && (
          <div className="card-violet" style={{ textAlign: 'center', padding: '40px 24px' }}>
            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 16 }}>
              <IconLoader2
                size={36}
                stroke={1.5}
                style={{ color: 'var(--hrp-violet)', animation: 'spin 0.7s linear infinite' }}
              />
            </div>
            <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)' }}>
              {t('ad.purging')}
            </p>
          </div>
        )}

        {/* ── Reset zone — done ──────────────────────────────────────────── */}
        {step === 'done' && result && (
          <div
            style={{
              border: '1px solid rgba(109,19,236,0.25)',
              borderRadius: 12,
              background: 'var(--hrp-violet-pale)',
              padding: 28,
            }}
          >
            <IconCircleCheck size={28} stroke={1.5} style={{ color: 'var(--hrp-violet)', marginBottom: 8 }} />
            <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', fontSize: 16, marginBottom: 6 }}>
              {t('ad.purged')}
            </p>
            <p style={{ color: 'var(--hrp-gris)', fontSize: 14, marginBottom: 20 }}>
              {t(result.deleted_rows !== 1 ? 'ad.deleted.many' : 'ad.deleted.one', { n: result.deleted_rows })},&nbsp;
              {t(result.deleted_files !== 1 ? 'ad.deletedFiles.many' : 'ad.deletedFiles.one', { n: result.deleted_files })}.
            </p>
            <div style={{ display: 'flex', gap: 10 }}>
              <button className="btn-primary" onClick={() => navigate('/import')}>
                {t('ad.dropNew')}
              </button>
              <button
                className="btn-secondary"
                onClick={() => { setStep('idle'); setConfirmText(''); fetchStats(); }}
              >
                {t('ad.back')}
              </button>
            </div>
          </div>
        )}

        {/* ── Reset zone — error ─────────────────────────────────────────── */}
        {step === 'error' && (
          <div
            style={{
              border: '1px solid rgba(250,121,46,0.35)',
              borderRadius: 12,
              background: 'var(--status-err-bg)',
              padding: 28,
            }}
          >
            <p style={{ fontWeight: 700, color: 'var(--hrp-orange)', marginBottom: 6 }}>
              {t('ad.purgeErr')}
            </p>
            <p style={{ fontSize: 13, color: 'var(--hrp-gris)', marginBottom: 16, fontFamily: 'monospace' }}>
              {errorMsg}
            </p>
            <button className="btn-secondary" onClick={() => { setStep('idle'); setConfirmText(''); }}>
              {t('ad.retry')}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
