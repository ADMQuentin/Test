import { useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { IconMail } from '@tabler/icons-react';
import { IconAlertTriangle, IconCheck, IconCopy, IconFileSpreadsheet, IconSparkles, IconUsers, IconUserPlus, IconUserMinus, IconStethoscope } from '@tabler/icons-react';
import LiveSteps from '../components/LiveSteps';
import { jsonInit, useLiveRun } from '../lib/useLiveRun';
import ModelTrust from '../components/ModelTrust';
import { FileSlot } from './PayrollCheckPage';

type Result = {
  period: string;
  stats: { effectif_precedent: number; effectif: number; entrees: number; sorties: number; arrets: number; jours_arret: number };
  alerts: { label: string; salarie: string; matricule: string; detail: string }[];
  objet: string; corps: string; model: string; kind: 'local' | 'cloud';
};

function defaultPeriod(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

function ClosingSummaryPageInner() {
  const { t, locale } = useI18n();
  const [cur, setCur] = useState<File | null>(null);
  const [prev, setPrev] = useState<File | null>(null);
  const [period, setPeriod] = useState(defaultPeriod());
  const [client, setClient] = useState('Groupe Delmas');
  const live = useLiveRun();
  const busy = live.busy;
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [objet, setObjet] = useState('');
  const [corps, setCorps] = useState('');
  const [copied, setCopied] = useState(false);

  async function run(sample: boolean) {
    setError(null); setResult(null); setObjet(''); setCorps('');
    const fd = new FormData();
    fd.append('client', client);
    if (sample) { fd.append('sample', 'true'); setPeriod('2026-10'); }
    else { fd.append('current', cur!); fd.append('previous', prev!); fd.append('period', period); }
    const err = await live.run('/api/payroll/closing-summary-stream', { method: 'POST', body: fd }, ev => {
      if (ev.type === 'result') { setResult(ev.result as Result); setObjet(ev.result.objet); }
      else if (ev.type === 'text') setCorps(c => c + ev.text);
    }, t('cs.err'));
    if (err) setError(err);
  }

  async function copy() {
    try { await navigator.clipboard.writeText(`${t('cs.subject')} : ${objet}\n\n${corps}`); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* ignore */ }
  }

  const delta = result ? result.stats.effectif - result.stats.effectif_precedent : 0;

  return (
    <div style={{ paddingBottom: 60 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.paie')}</span>
        <h1>{t('cs.h1.a')}<strong>{t('cs.h1.b')}</strong></h1>
      </div>

      <div className="pay-grid">
        <FileSlot label={t('pay.cur')} hint={t('file.hint')} file={cur} onPick={setCur} onClear={() => setCur(null)} />
        <FileSlot label={t('pay.prev')} hint={t('file.hint')} file={prev} onPick={setPrev} onClear={() => setPrev(null)} />
        <div className="pay-slot pay-period">
          <label className="pay-slot-label" htmlFor="cs-period">{t('cs.period')}</label>
          <input id="cs-period" type="month" value={period} onChange={e => setPeriod(e.target.value)} className="pay-period-input" />
          <label className="pay-slot-label" htmlFor="cs-client">{t('cs.client')}</label>
          <input id="cs-client" className="pay-period-input" value={client} onChange={e => setClient(e.target.value)} maxLength={80} />
        </div>
      </div>

      <div className="pay-actions">
        <button className="btn-gradient" disabled={!cur || !prev || busy} onClick={() => run(false)}>
          <IconSparkles size={18} stroke={1.5} />
          {t('cs.run')}
        </button>
        <button className="suggest-chip" style={{ width: 'auto' }} disabled={busy} onClick={() => run(true)}>
          <IconFileSpreadsheet size={16} stroke={1.5} aria-hidden="true" />
          {t('pay.sampleBtn')}
        </button>
      </div>

      {live.steps && <LiveSteps steps={live.steps} title={t('cs.steps')} />}
      {error && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{error}</p>}

      {result && (
        <div className="pay-results">
          <div className="pay-summary">
            <div className="pay-stat"><b><IconUsers size={18} stroke={1.5} /> {result.stats.effectif}</b><span>{t('cs.headcount', { delta: `${delta >= 0 ? '+' : ''}${delta}` })}</span></div>
            <div className="pay-stat"><b><IconUserPlus size={18} stroke={1.5} /> {result.stats.entrees}</b><span>{t(result.stats.entrees > 1 ? 'cs.in.many' : 'cs.in.one')}</span></div>
            <div className="pay-stat"><b><IconUserMinus size={18} stroke={1.5} /> {result.stats.sorties}</b><span>{t(result.stats.sorties > 1 ? 'cs.out.many' : 'cs.out.one')}</span></div>
            <div className="pay-stat"><b><IconStethoscope size={18} stroke={1.5} /> {result.stats.arrets}</b><span>{t(result.stats.arrets > 1 ? 'cs.leave.many' : 'cs.leave.one')} · {t('cs.days', { n: result.stats.jours_arret.toLocaleString(locale) })}</span></div>
            <div className="pay-stat is-alert"><b>{result.alerts.length}</b><span>{t(result.alerts.length > 1 ? 'cs.attn.many' : 'cs.attn.one')}</span></div>
          </div>

          <div className="pay-emp">
            <b style={{ color: 'var(--navy-900)' }}>{t('cs.mail')}</b>
            <label className="pay-slot-label" htmlFor="cs-objet" style={{ fontSize: 12 }}>{t('cs.subject')}</label>
            <input id="cs-objet" className="pay-period-input" style={{ width: '100%' }} value={objet} onChange={e => setObjet(e.target.value)} />
            <label className="pay-slot-label" htmlFor="cs-corps" style={{ fontSize: 12 }}>{t('cs.message')}</label>
            <textarea id="cs-corps" className="pay-textarea" rows={18} value={corps} onChange={e => setCorps(e.target.value)} />
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <button type="button" className="suggest-chip" style={{ width: 'auto' }} onClick={copy}>
                {copied ? <IconCheck size={16} stroke={1.5} /> : <IconCopy size={16} stroke={1.5} />}
                {copied ? t('cs.copied') : t('cs.copy')}
              </button>
              <ModelTrust kind={result.kind} model={result.model} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function ClosingSummaryPage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('synthese');
  if (intro) return <FeatureIntro icon={IconMail} title={t('uc.synthese')} sentence={t('cs.intro')} onStart={dismissIntro} />;
  return <ClosingSummaryPageInner />;
}
