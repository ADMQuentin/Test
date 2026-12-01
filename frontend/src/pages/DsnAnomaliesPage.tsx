import { useMemo, useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { useLocation } from 'react-router-dom';
import { IconAlertTriangle, IconFileText, IconSparkles, IconTool } from '@tabler/icons-react';
import LiveSteps from '../components/LiveSteps';
import { jsonInit, useLiveRun } from '../lib/useLiveRun';
import ModelTrust from '../components/ModelTrust';
import KeyFigures from '../components/KeyFigures';
import ExpandableTable from '../components/ExpandableTable';
import { SAMPLE_DSN } from '../lib/payrollSamples';

type Item = { reference: string; resume: string; explication: string; correction: string; bloquant: boolean; severity: 'bloquant' | 'a_verifier' };
type Result = { items: Item[]; blocking: number; stats: { total: number; bloquantes: number; a_verifier: number }; model: string; kind: 'local' | 'cloud' };

function DsnAnomaliesPageInner() {
  const { t } = useI18n();
  const asked = (useLocation().state as { question?: string } | null)?.question;   // question coming from a home suggestion
  const [text, setText] = useState(asked ? `${asked}\n\n` : '');
  const live = useLiveRun();
  const busy = live.busy;
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  const rows = useMemo(() => (result ? result.items.map((it, n) => ({ ...it, n })).sort((a, b) => (a.severity === b.severity ? a.n - b.n : a.severity === 'bloquant' ? -1 : 1)) : []), [result]);
  // while the explanations are being written, unfold the rows that already have text
  const writing = useMemo(() => new Set(busy && result ? result.items.map((it, n) => (it.explication ? String(n) : '')).filter(Boolean) : []), [busy, result]);

  async function run() {
    setError(null); setResult(null);
    const err = await live.run('/api/payroll/dsn-explain-stream', jsonInit({ text }), ev => {
      if (ev.type === 'result') setResult(ev.result as Result);
      else if (ev.type === 'text') setResult(p => p && { ...p, items: p.items.map((it, i) => (i === ev.index ? { ...it, [ev.field]: (it as Record<string, unknown>)[ev.field] + ev.text } : it)) });
    }, t('dsn.err'));
    if (err) setError(err);
  }

  return (
    <div style={{ paddingBottom: 60 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.paie')}</span>
        <h1>{t('dsn.h1.a')}<strong>{t('dsn.h1.b')}</strong></h1>
      </div>

      <div className="pay-slot" style={{ marginBottom: 16 }}>
        <label className="pay-slot-label" htmlFor="dsn-text">{t('dsn.label')}</label>
        <textarea id="dsn-text" className="pay-textarea" rows={10} value={text} onChange={e => setText(e.target.value)}
          placeholder={t('dsn.ph')} />
      </div>

      <div className="pay-actions">
        <button className="btn-gradient" disabled={busy || text.trim().length < 10} onClick={run}>
          <IconSparkles size={18} stroke={1.5} />
          {t('dsn.run')}
        </button>
        <button className="suggest-chip" style={{ width: 'auto' }} disabled={busy} onClick={() => { setText(SAMPLE_DSN); setResult(null); setError(null); }}>
          <IconFileText size={16} stroke={1.5} aria-hidden="true" />
          {t('dsn.sample')}
        </button>
      </div>

      {live.steps && <LiveSteps steps={live.steps} title={t('dsn.steps')} />}
      {error && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{error}</p>}

      {result && (
        <div className="pay-results">
          <KeyFigures items={[
            { value: result.stats.total, label: t(result.stats.total > 1 ? 'dsn.k.many' : 'dsn.k.one') },
            { value: result.stats.bloquantes, label: t(result.stats.bloquantes > 1 ? 'dsn.k.blk.many' : 'dsn.k.blk.one'), tone: result.stats.bloquantes ? 'red' : 'green' },
            { value: result.stats.a_verifier, label: t('dsn.k.check'), tone: result.stats.a_verifier ? 'orange' : 'green' },
          ]} />
          <ExpandableTable<Item & { n: number }>
            caption={t('dsn.caption')}
            rows={rows}
            rowKey={r => String(r.n)}
            forceOpen={writing}
            columns={[
              { key: 'what', header: t('dsn.h.what'), render: r => <b>{r.resume || r.reference}</b> },
              { key: 'ref', header: t('dsn.h.ref'), render: r => <code style={{ fontSize: 12, color: 'var(--navy-500)' }}>{r.reference}</code> },
              { key: 'sev', header: t('dsn.h.sev'), render: r => (
                <span className={`sev-pill ${r.severity === 'bloquant' ? 'sev-red' : 'sev-orange'}`}>{r.severity === 'bloquant' ? t('sev.blocking.f') : t('sev.check')}</span>
              ) },
            ]}
            renderDetail={r => (
              <div className="pay-alert" style={{ border: 'none', paddingTop: 0 }}>
                <p className="pay-alert-detail">{r.explication}</p>
                <p className="pay-explain"><IconTool size={16} stroke={1.5} aria-hidden="true" /><span><b>{t('dsn.fix')}</b> {r.correction}</span></p>
              </div>
            )}
          />
          <div style={{ marginTop: 12 }}><ModelTrust kind={result.kind} model={result.model} /></div>
        </div>
      )}
    </div>
  );
}

export default function DsnAnomaliesPage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('dsn');
  if (intro) return <FeatureIntro icon={IconAlertTriangle} title={t('uc.dsn')} sentence={t('dsn.intro')} onStart={dismissIntro} />;
  return <DsnAnomaliesPageInner />;
}
