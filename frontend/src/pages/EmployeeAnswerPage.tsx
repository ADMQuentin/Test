import { useRef, useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { IconMessageCircle } from '@tabler/icons-react';
import { useLocation } from 'react-router-dom';
import { IconAlertTriangle, IconCheck, IconCopy, IconLoader2, IconPaperclip, IconSparkles, IconFileText } from '@tabler/icons-react';
import LiveSteps from '../components/LiveSteps';
import { jsonInit, useLiveRun } from '../lib/useLiveRun';
import ModelTrust from '../components/ModelTrust';
import { SAMPLE_BULLETIN_CURRENT, SAMPLE_BULLETIN_PREVIOUS } from '../lib/payrollSamples';

type Row = { element: string; mois_precedent: string; mois_en_cours: string; impact: string };
type Result = { cause: string; analyse: Row[]; points: string[]; reponse: string; model: string; kind: 'local' | 'cloud' };

function BulletinField({ label, value, onChange, optional }: { label: string; value: string; onChange: (v: string) => void; optional?: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  const { t } = useI18n();
  const [reading, setReading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function attach(f: File) {
    setReading(true); setErr(null);
    try {
      const fd = new FormData(); fd.append('file', f);
      const r = await fetch('/api/assistant/attachments', { method: 'POST', body: fd });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(b.detail || t('ea.readErr'));
      onChange(b.text);
    } catch (e) { setErr(e instanceof Error ? e.message : t('ea.readErr')); }
    finally { setReading(false); }
  }

  return (
    <div className="pay-slot">
      <input ref={ref} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.txt" hidden onChange={e => { const f = e.target.files?.[0]; if (f) attach(f); e.target.value = ''; }} />
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <label className="pay-slot-label" htmlFor={`b-${label}`} style={{ flex: 1 }}>{label}{optional && <small>{t('ea.optional')}</small>}</label>
        <button type="button" className="pay-link" onClick={() => ref.current?.click()} disabled={reading}>
          {reading ? <IconLoader2 size={16} style={{ animation: 'spin .7s linear infinite' }} /> : <IconPaperclip size={16} stroke={1.5} />}
          {t('ea.attach')}
        </button>
      </div>
      <textarea id={`b-${label}`} className="pay-textarea" rows={9} value={value} onChange={e => onChange(e.target.value)}
        placeholder={t('ea.ph')} />
      {err && <small style={{ color: 'var(--st-bloquant-fg)' }}>{err}</small>}
    </div>
  );
}

function EmployeeAnswerPageInner() {
  const { t } = useI18n();
  const [cur, setCur] = useState('');
  const [prev, setPrev] = useState('');
  const asked = (useLocation().state as { question?: string } | null)?.question;   // question coming from a home suggestion
  const [question, setQuestion] = useState(asked || t('ea.sampleQuestion'));
  const live = useLiveRun();
  const busy = live.busy;
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [copied, setCopied] = useState(false);

  async function run() {
    setError(null); setResult(null);
    const err = await live.run('/api/payroll/employee-answer-stream', jsonInit({ current: cur, previous: prev, question }), ev => {
      if (ev.type === 'result') setResult(ev.result as Result);
      else if (ev.type === 'text') setResult(p => p && { ...p, reponse: p.reponse + ev.text });
    }, t('ea.err'));
    if (err) setError(err);
  }

  function useSample() {
    setCur(SAMPLE_BULLETIN_CURRENT); setPrev(SAMPLE_BULLETIN_PREVIOUS); setQuestion(t('ea.sampleQuestion')); setResult(null); setError(null);
  }

  async function copy() {
    if (!result) return;
    try { await navigator.clipboard.writeText(result.reponse); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* ignore */ }
  }

  return (
    <div style={{ paddingBottom: 60 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.paie')}</span>
        <h1>{t('ea.h1.a')}<strong>{t('ea.h1.b')}</strong></h1>
      </div>

      <div className="pay-two">
        <BulletinField label={t('ea.cur')} value={cur} onChange={setCur} />
        <BulletinField label={t('ea.prev')} value={prev} onChange={setPrev} optional />
      </div>

      <div className="pay-slot" style={{ marginBottom: 16 }}>
        <label className="pay-slot-label" htmlFor="emp-question">{t('ea.question')}</label>
        <input id="emp-question" className="pay-period-input" value={question} onChange={e => setQuestion(e.target.value)} style={{ width: '100%' }} />
      </div>

      <div className="pay-actions">
        <button className="btn-gradient" disabled={busy || cur.trim().length < 10 || question.trim().length < 3} onClick={run}>
          <IconSparkles size={18} stroke={1.5} />
          {t('ea.run')}
        </button>
        <button className="suggest-chip" style={{ width: 'auto' }} disabled={busy} onClick={useSample}>
          <IconFileText size={16} stroke={1.5} aria-hidden="true" />
          {t('ea.sample')}
        </button>
      </div>

      {live.steps && <LiveSteps steps={live.steps} title={t('ea.steps')} />}
      {error && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{error}</p>}

      {result && (
        <div className="pay-results">
          {result.cause && <p className="pay-explain" style={{ marginBottom: 16 }}><IconSparkles size={16} stroke={1.5} aria-hidden="true" /><span><b>{t('ea.cause')}</b> {result.cause}</span></p>}

          {result.analyse.length > 0 && (
            <div className="pay-emp" style={{ marginBottom: 16, overflowX: 'auto' }}>
              <b style={{ color: 'var(--navy-900)' }}>{t('ea.analysis')}</b>
              <table className="pay-table">
                <thead><tr><th>{t('ea.c.el')}</th><th>{t('ea.c.prev')}</th><th>{t('ea.c.cur')}</th><th>{t('ea.c.impact')}</th></tr></thead>
                <tbody>{result.analyse.map((r, i) => (
                  <tr key={i}><td>{r.element}</td><td>{r.mois_precedent || '—'}</td><td>{r.mois_en_cours || '—'}</td><td>{r.impact}</td></tr>
                ))}</tbody>
              </table>
              {result.points.length > 0 && (
                <div>
                  <b style={{ fontSize: 13, color: 'var(--navy-900)' }}>{t('ea.check')}</b>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 20, fontSize: 14, color: 'var(--navy-900)' }}>
                    {result.points.map((p, i) => <li key={i}>{p}</li>)}
                  </ul>
                </div>
              )}
            </div>
          )}

          <div className="pay-emp">
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <b style={{ flex: 1, color: 'var(--navy-900)' }}>{t('ea.reply')}</b>
              <button type="button" className="suggest-chip" style={{ width: 'auto' }} onClick={copy}>
                {copied ? <IconCheck size={16} stroke={1.5} /> : <IconCopy size={16} stroke={1.5} />}
                {copied ? t('cs.copied') : t('ea.copy')}
              </button>
            </div>
            <div className="pay-reply">{result.reponse}</div>
            <ModelTrust kind={result.kind} model={result.model} />
          </div>
        </div>
      )}
    </div>
  );
}

export default function EmployeeAnswerPage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('salarie');
  if (intro) return <FeatureIntro icon={IconMessageCircle} title={t('uc.salarie')} sentence={t('ea.intro')} onStart={dismissIntro} />;
  return <EmployeeAnswerPageInner />;
}
