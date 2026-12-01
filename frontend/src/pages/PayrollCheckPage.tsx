import { useMemo, useRef, useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { IconChecklist } from '@tabler/icons-react';
import { useLocation } from 'react-router-dom';
import LiveSteps, { type LiveStep } from '../components/LiveSteps';
import KeyFigures from '../components/KeyFigures';
import BarChart, { type Bar } from '../components/BarChart';
import ExpandableTable from '../components/ExpandableTable';
import { readSse } from '../lib/sse';
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconCoin,
  IconDownload,
  IconFileSpreadsheet,
  IconLogout,
  IconPercentage,
  IconSparkles,
  IconTrendingUp,
  IconUpload,
  IconX,
} from '@tabler/icons-react';

type Alert = {
  id: string; type: string; label: string; matricule: string; salarie: string;
  detail: string; figures: Record<string, string>; explication: string; severity: 'bloquant' | 'a_verifier';
};
type Result = {
  period: string; employees_current: number; employees_previous: number; compared: number;
  alerts: Alert[]; by_type: Record<string, number>; labels: Record<string, string>;
  employees_flagged: number; explanations_source: 'ia' | 'regles';
};

const ICONS: Record<string, typeof IconTrendingUp> = {
  net_hausse: IconTrendingUp, prime_doublee: IconCoin, sortie_payee: IconLogout, taux_modifie: IconPercentage,
};

function defaultPeriod(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

export function FileSlot({ label, hint, file, onPick, onClear }: {
  label: string; hint: string; file: File | null; onPick: (f: File) => void; onClear: () => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const { t } = useI18n();
  const [over, setOver] = useState(false);
  return (
    <div
      className={`pay-slot${file ? ' has-file' : ''}${over ? ' is-over' : ''}`}
      onDragOver={e => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) onPick(f); }}
    >
      <input ref={ref} type="file" accept=".xlsx" hidden onChange={e => { const f = e.target.files?.[0]; if (f) onPick(f); e.target.value = ''; }} />
      <p className="pay-slot-label">{label}</p>
      {file ? (
        <div className="pay-slot-file">
          <IconFileSpreadsheet size={20} stroke={1.5} aria-hidden="true" />
          <span>{file.name}</span>
          <button type="button" className="pay-slot-x" onClick={onClear} aria-label={t('file.remove', { name: file.name })}><IconX size={16} /></button>
        </div>
      ) : (
        <button type="button" className="pay-slot-drop" onClick={() => ref.current?.click()}>
          <IconUpload size={22} stroke={1.5} aria-hidden="true" />
          <span>{t('file.drop.a')}<u>{t('file.drop.b')}</u></span>
          <small>{hint}</small>
        </button>
      )}
    </div>
  );
}

function PayrollCheckPageInner() {
  const { t } = useI18n();
  const asked = (useLocation().state as { question?: string } | null)?.question;   // request coming from a home suggestion
  const [cur, setCur] = useState<File | null>(null);
  const [prev, setPrev] = useState<File | null>(null);
  const [period, setPeriod] = useState(defaultPeriod());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [steps, setSteps] = useState<LiveStep[] | null>(null);

  async function run(sample: boolean) {
    setBusy(true); setError(null); setResult(null); setSteps(null);
    try {
      const fd = new FormData();
      if (sample) { fd.append('sample', 'true'); setPeriod('2026-10'); }
      else { fd.append('current', cur!); fd.append('previous', prev!); fd.append('period', period); }
      const r = await fetch('/api/payroll/check-stream', { method: 'POST', body: fd });
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : t('pc.err'));
      }
      type Ev = { type: string; steps?: { id: string; label: string }[]; id?: string; state?: 'active' | 'done'; result?: Result; text?: string; message?: string };
      await readSse<Ev>(r, ev => {
        if (ev.type === 'steps' && ev.steps) setSteps(ev.steps.map(x => ({ ...x, state: 'pending' as const })));
        else if (ev.type === 'step') setSteps(prev => prev && prev.map(x => (x.id === ev.id ? { ...x, state: ev.state! } : x)));
        else if (ev.type === 'result' && ev.result) setResult(ev.result);
        else if (ev.type === 'explain') setResult(prev => prev && { ...prev, alerts: prev.alerts.map(a => (a.id === ev.id ? { ...a, explication: a.explication + (ev.text ?? '') } : a)) });
        else if (ev.type === 'error') throw new Error(ev.message || t('pc.err'));
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : t('pc.err'));
    } finally {
      setBusy(false); setSteps(null);
    }
  }

  const blocking = result ? result.alerts.filter(a => a.severity === 'bloquant').length : 0;
  const conform = result ? Math.max(0, result.compared - result.employees_flagged) : 0;
  const sortedAlerts = result ? [...result.alerts].sort((x, y) => (x.severity === y.severity ? 0 : x.severity === 'bloquant' ? -1 : 1)) : [];
  const bars: Bar[] = result
    ? Object.entries(result.by_type).filter(([, n]) => n > 0).map(([k, n]) => ({
        label: result.labels[k], value: n,
        tone: result.alerts.find(a => a.type === k)?.severity === 'bloquant' ? 'red' : 'orange',
      }))
    : [];
  // while the explanations are being written, unfold the rows that already have text
  const writing = useMemo(() => new Set(busy && result ? result.alerts.filter(a => a.explication).map(a => a.id) : []), [busy, result]);

  return (
    <div style={{ paddingBottom: 60 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.paie')}</span>
        <h1>{t('pc.h1.a')}<strong>{t('pc.h1.b')}</strong></h1>
        {asked && <p className="pay-explain" style={{ marginTop: 12, maxWidth: 560 }}><IconSparkles size={16} stroke={1.5} aria-hidden="true" /><span>{t('pc.asked', { q: asked })}</span></p>}
      </div>

      <div className="pay-grid">
        <FileSlot label={t('pay.cur')} hint={t('file.hint')} file={cur} onPick={setCur} onClear={() => setCur(null)} />
        <FileSlot label={t('pay.prev')} hint={t('file.hint')} file={prev} onPick={setPrev} onClear={() => setPrev(null)} />
        <div className="pay-slot pay-period">
          <label className="pay-slot-label" htmlFor="pay-period">{t('pc.period')}</label>
          <input id="pay-period" type="month" value={period} onChange={e => setPeriod(e.target.value)} className="pay-period-input" />
          <small>{t('pc.period.hint')}</small>
        </div>
      </div>

      <div className="pay-actions">
        <button className="btn-gradient" disabled={!cur || !prev || busy} onClick={() => run(false)}>
          <IconSparkles size={18} stroke={1.5} />
          {t('pc.run')}
        </button>
        <button className="suggest-chip" style={{ width: 'auto' }} disabled={busy} onClick={() => run(true)}>
          <IconFileSpreadsheet size={16} stroke={1.5} aria-hidden="true" />
          {t('pay.sampleBtn')}
        </button>
        <a className="pay-link" href="/api/payroll/sample/current.xlsx"><IconDownload size={16} stroke={1.5} />{t('pc.sampleCur')}</a>
        <a className="pay-link" href="/api/payroll/sample/previous.xlsx"><IconDownload size={16} stroke={1.5} />{t('pc.samplePrev')}</a>
      </div>

      {steps && <LiveSteps steps={steps} title={t('pc.steps')} />}
      {error && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{error}</p>}

      {result && (
        <div className="pay-results">
          <KeyFigures items={[
            { value: result.compared, label: t('pc.k.checked') },
            { value: result.alerts.length, label: t(result.alerts.length > 1 ? 'pc.k.gap.many' : 'pc.k.gap.one'), tone: result.alerts.length ? 'orange' : 'green' },
            { value: blocking, label: t(blocking > 1 ? 'pc.k.blk.many' : 'pc.k.blk.one'), tone: blocking ? 'red' : 'green' },
            { value: conform, label: t(conform > 1 ? 'pc.k.ok.many' : 'pc.k.ok.one'), tone: 'green' },
          ]} />

          {result.alerts.length === 0 ? (
            <div className="pay-empty">
              <IconCircleCheck size={28} stroke={1.5} />
              <p>{t('pc.none')}</p>
            </div>
          ) : (
            <>
              <BarChart title={t('pc.chart')} bars={bars} />
              {result.explanations_source === 'regles' && (
                <p className="pay-status"><IconAlertTriangle size={16} />{t('pc.rules')}</p>
              )}
              <ExpandableTable<Alert>
                caption={t('pc.caption')}
                rows={sortedAlerts}
                rowKey={a => a.id}
                forceOpen={writing}
                columns={[
                  { key: 'who', header: t('pc.h.emp'), render: a => <><b>{a.salarie}</b><br /><small style={{ color: 'var(--navy-500)' }}>{t('pc.matricule', { id: a.matricule })}</small></> },
                  { key: 'type', header: t('pc.h.type'), render: a => { const Icon = ICONS[a.type] ?? IconAlertTriangle; return <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><Icon size={16} stroke={1.5} aria-hidden="true" />{a.label}</span>; } },
                  { key: 'sev', header: t('pc.h.sev'), render: a => <span className={`sev-pill ${a.severity === 'bloquant' ? 'sev-red' : 'sev-orange'}`}>{a.severity === 'bloquant' ? t('sev.blocking.m') : t('sev.check')}</span> },
                ]}
                renderDetail={a => (
                  <div className="pay-alert" style={{ border: 'none', paddingTop: 0 }}>
                    <p className="pay-alert-detail">{a.detail}</p>
                    <dl className="pay-figures">{Object.entries(a.figures).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
                    <p className="pay-explain"><IconSparkles size={16} stroke={1.5} aria-hidden="true" /><span><b>{t('pc.explain')}</b> {a.explication}</span></p>
                  </div>
                )}
              />
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default function PayrollCheckPage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('controle');
  if (intro) return <FeatureIntro icon={IconChecklist} title={t('uc.controle')} sentence={t('pc.intro')} onStart={dismissIntro} />;
  return <PayrollCheckPageInner />;
}
