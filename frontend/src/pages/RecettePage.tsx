import { useEffect, useRef, useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { IconClipboardCheck } from '@tabler/icons-react';
import { SkeletonList } from '../components/Skeleton';
import LiveSteps, { type LiveStep } from '../components/LiveSteps';
import KeyFigures from '../components/KeyFigures';
import BarChart from '../components/BarChart';
import { IconAlertTriangle, IconCircleCheck, IconDownload, IconFileSpreadsheet, IconSparkles, IconUpload, IconX } from '@tabler/icons-react';

const MAX = 5 * 1024 * 1024;

type Job = { state: 'running' | 'done' | 'error'; done: number; total: number; message: string; steps?: LiveStep[]; count?: number; notes?: string[]; generic?: number; modules?: Record<string, number>; priorities?: Record<string, number>; statuses?: Record<string, number> };
type Past = { id: string; source: string; created_at: string; count: number };

function fmtDate(iso: string, locale: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function RecettePageInner() {
  const { t, locale } = useI18n();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [precisions, setPrecisions] = useState('');
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [past, setPast] = useState<Past[] | null>(null);
  const running = job?.state === 'running' || (jobId !== null && job === null);

  function pick(f: File) {
    setFileError(null);
    const n = f.name.toLowerCase();
    if (!n.endsWith('.xlsx') && !n.endsWith('.xls')) { setFileError(t('rec.errFormat')); return; }
    if (f.size > MAX) { setFileError(t('rec.errSize')); return; }
    setFile(f);
  }

  const loadPast = () => fetch('/api/recette/history').then(r => (r.ok ? r.json() : { items: [] })).then(d => setPast(d.items)).catch(() => setPast([]));
  useEffect(() => { loadPast(); }, []);

  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    const tick = async () => {
      try {
        const r = await fetch(`/api/recette/jobs/${jobId}`);
        if (!r.ok) throw new Error(t('rec.notFound'));
        const j = (await r.json()) as Job;
        if (stop) return;
        setJob(j);
        if (j.state === 'running') setTimeout(tick, 700);
        else loadPast();
      } catch (e) {
        if (!stop) { setError(e instanceof Error ? e.message : t('rec.trackErr')); setJobId(null); }
      }
    };
    tick();
    return () => { stop = true; };
  }, [jobId]);

  async function generate() {
    if (!file) return;
    setError(null); setJob(null); setJobId(null);
    const fd = new FormData();
    fd.append('file', file); fd.append('precisions', precisions);
    try {
      const r = await fetch('/api/recette/generate', { method: 'POST', body: fd });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof b.detail === 'string' ? b.detail : t('rec.processErr'));
      setJobId(b.job_id);
    } catch (e) { setError(e instanceof Error ? e.message : t('rec.processErr')); }
  }

  return (
    <div style={{ paddingBottom: 60, maxWidth: 860 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.conseil')}</span>
        <h1>{t('rec.h1.a')}<strong>{t('rec.h1.b')}</strong></h1>
        <p style={{ color: 'var(--navy-500)', marginTop: 8 }}>
          {t('rec.lead')}
        </p>
      </div>

      <div
        className={`pay-slot${file ? ' has-file' : ''}${over ? ' is-over' : ''}`}
        style={{ marginBottom: 16 }}
        onDragOver={e => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) pick(f); }}
      >
        <input ref={inputRef} type="file" accept=".xlsx,.xls" hidden onChange={e => { const f = e.target.files?.[0]; if (f) pick(f); e.target.value = ''; }} />
        <p className="pay-slot-label">{t('rec.workbook')}</p>
        {file ? (
          <div className="pay-slot-file">
            <IconFileSpreadsheet size={20} stroke={1.5} aria-hidden="true" />
            <span>{file.name}</span>
            <button type="button" className="pay-slot-x" onClick={() => { setFile(null); setJob(null); setJobId(null); }} aria-label={t('file.remove', { name: file.name })} disabled={running}><IconX size={16} /></button>
          </div>
        ) : (
          <button type="button" className="pay-slot-drop" onClick={() => inputRef.current?.click()}>
            <IconUpload size={22} stroke={1.5} aria-hidden="true" />
            <span>{t('rec.drop.a')}<u>{t('file.drop.b')}</u></span>
            <small>{t('rec.hint')}</small>
          </button>
        )}
        {fileError && <small role="alert" style={{ color: 'var(--st-bloquant-fg)', fontWeight: 600 }}>{fileError}</small>}
      </div>

      <div className="pay-slot" style={{ marginBottom: 16 }}>
        <label className="pay-slot-label" htmlFor="rec-prec">{t('rec.prec')} <small>{t('rec.optional')}</small></label>
        <textarea id="rec-prec" className="pay-textarea" rows={3} maxLength={1000} value={precisions} onChange={e => setPrecisions(e.target.value)}
          placeholder={t('rec.prec.ph')} />
      </div>

      <div className="pay-actions">
        <button className="btn-gradient" disabled={!file || running} onClick={generate}>
          <IconSparkles size={18} stroke={1.5} />
          {t('rec.generate')}
        </button>
      </div>

      {running && (
        <LiveSteps
          title={t('rec.steps')}
          steps={job?.steps ?? [
            { id: 'lecture', label: t('rec.s.read'), state: 'active' }, { id: 'analyse', label: t('rec.s.analyse'), state: 'pending' },
            { id: 'redaction', label: t('rec.s.write'), state: 'pending' }, { id: 'fichier', label: t('rec.s.file'), state: 'pending' },
          ]}
        />
      )}
      {error && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{error}</p>}
      {job?.state === 'error' && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{job.message}</p>}

      {job?.state === 'done' && jobId && (
        <div className="pay-emp" style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <IconCircleCheck size={28} stroke={1.5} style={{ color: 'var(--violet-600)' }} />
            <b style={{ flex: 1, minWidth: 200, color: 'var(--navy-900)', fontSize: 16 }}>{t('rec.done')}</b>
            <a className="btn-gradient" href={`/api/recette/jobs/${jobId}/download`} style={{ textDecoration: 'none' }}>
              <IconDownload size={18} stroke={1.5} />{t('rec.download')}
            </a>
          </div>
          <KeyFigures items={[
            { value: job.count ?? 0, label: t('rec.k.cases') },
            { value: Object.keys(job.modules ?? {}).length, label: t(Object.keys(job.modules ?? {}).length > 1 ? 'rec.k.modules' : 'rec.k.module') },
            { value: job.priorities?.Haute ?? 0, label: t('rec.k.high'), tone: 'red' },
            { value: job.statuses?.['À tester'] ?? 0, label: t('rec.k.totest'), tone: 'orange' },
          ]} />
          <div className="chart-pair">
            <BarChart title={t('rec.chart.module')} bars={Object.entries(job.modules ?? {}).map(([m, n]) => ({ label: m, value: n }))} />
            <BarChart title={t('rec.chart.prio')} bars={(['Haute', 'Moyenne', 'Basse'] as const).map(k => ({ label: t(`rec.prio.${k}`), value: job.priorities?.[k] ?? 0, tone: k === 'Haute' ? 'red' : k === 'Moyenne' ? 'orange' : 'green' }))} />
          </div>
          {job.notes && job.notes.length > 0 && <small style={{ color: 'var(--navy-600)' }}>{job.notes.join(' ')}</small>}
          {job.generic ? <small style={{ color: 'var(--navy-600)' }}>{t('rec.generic', { n: job.generic })}</small> : null}
        </div>
      )}

      <section aria-label={t('rec.past')} style={{ marginTop: 32 }}>
        <h2 className="resume-title" style={{ fontSize: 16 }}>{t('rec.past')}</h2>
        {past === null ? <SkeletonList rows={2} label={t('rec.past.loading')} /> : past.length === 0 ? (
          <div className="pay-empty" style={{ background: 'var(--violet-50)' }}>
            <IconFileSpreadsheet size={24} stroke={1.5} style={{ color: 'var(--violet-600)' }} />
            <p style={{ fontWeight: 500 }}>{t('rec.past.empty')}</p>
          </div>
        ) : (
          <ul className="resume-list">
            {past.map(p => (
              <li key={p.id} className="resume-item" style={{ cursor: 'default' }}>
                <IconFileSpreadsheet size={18} stroke={1.5} aria-hidden="true" />
                <span className="resume-name">{p.source}<small style={{ display: 'block', color: 'var(--navy-500)', fontWeight: 400 }}>{t('rec.cases', { n: p.count })}</small></span>
                <span className="resume-date">{fmtDate(p.created_at, locale)}</span>
                <a className="suggest-chip" style={{ width: 'auto', textDecoration: 'none' }} href={`/api/recette/jobs/${p.id}/download`} aria-label={t('rec.dl.aria', { name: p.source, date: fmtDate(p.created_at, locale) })}>
                  <IconDownload size={16} stroke={1.5} aria-hidden="true" />{t('rec.dl')}
                </a>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

export default function RecettePage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('recette');
  if (intro) return <FeatureIntro icon={IconClipboardCheck} title={t('uc.recette')} sentence={t('rec.intro')} onStart={dismissIntro} />;
  return <RecettePageInner />;
}
