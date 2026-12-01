import { Fragment, useEffect, useState, type ReactNode } from 'react';
import { IconChevronDown, IconCloud, IconLock, IconShieldCheck } from '@tabler/icons-react';
import { useI18n } from '../lib/i18n';

export type Span = { start: number; end: number; type: string; kind: 'personal' | 'paie' | 'client'; label: string };
type Level = 'sensible' | 'confidentiel' | 'interne' | 'public';
export type Analysis = { level: Level; spans: Span[]; labels: string[]; model?: string; internal?: boolean; reason?: string; imposed?: boolean };
export type RouteInfo = { level: Level; labels: string[]; model: string; internal: boolean; reason: string; imposed?: boolean };

const LEVEL = {
  sensible: { tone: 'sev-red' },
  confidentiel: { tone: 'sev-orange' },
  interne: { tone: 'sev-orange' },
  public: { tone: 'sev-green' },
} as const;

function Highlighted({ text, spans }: { text: string; spans: Span[] }) {
  const parts: ReactNode[] = [];
  let at = 0;
  [...spans].sort((a, b) => a.start - b.start).forEach((s, i) => {
    if (s.start < at || s.end > text.length) return;
    if (s.start > at) parts.push(<Fragment key={`t${i}`}>{text.slice(at, s.start)}</Fragment>);
    parts.push(<mark key={`m${i}`} className={`hl ${s.kind === 'personal' ? 'hl-red' : 'hl-orange'}`} title={s.label}>{text.slice(s.start, s.end)}</mark>);
    at = s.end;
  });
  if (at < text.length) parts.push(<Fragment key="end">{text.slice(at)}</Fragment>);
  return <>{parts}</>;
}

function Mark({ state }: { state: 'pending' | 'active' | 'done' }) {
  return (
    <span className={`live-step is-${state}`} style={{ display: 'contents' }}>
      <span className="live-mark" aria-hidden="true">
        {state === 'done' && <svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="12" r="10" className="live-circle" /><path d="M7 12.5l3.2 3.2L17 9" className="live-tick" /></svg>}
      </span>
    </span>
  );
}

// « Aiguillage » card: fills in three animated steps, then folds into a small badge that can be reopened.
export default function RoutingCard({ question, analysis, route, finished }: { question: string; analysis: Analysis | null; route: RouteInfo | null; finished: boolean }) {
  const { t } = useI18n();
  const reduced = typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const [stage, setStage] = useState(reduced ? 3 : 0);   // 0: step 1 running … 3: all done
  const [why, setWhy] = useState(false);
  const [userOpen, setUserOpen] = useState<boolean | null>(null);

  useEffect(() => {
    if (reduced) return;
    const timers = [setTimeout(() => setStage(1), 650), setTimeout(() => setStage(2), 1250), setTimeout(() => setStage(3), 1850)];
    return () => timers.forEach(clearTimeout);
  }, [reduced]);

  const level = route?.level ?? analysis?.level ?? 'public';
  const model = route?.model ?? analysis?.model;
  const internal = route?.internal ?? analysis?.internal ?? false;
  const reason = route?.reason ?? analysis?.reason ?? '';
  const imposed = route?.imposed ?? analysis?.imposed ?? false;
  const open = userOpen ?? !(finished && stage >= 3);
  const L = LEVEL[level];
  const state = (n: number): 'pending' | 'active' | 'done' => (stage > n ? 'done' : stage === n ? 'active' : 'pending');

  if (!open) {
    return (
      <button type="button" className="route-badge" onClick={() => setUserOpen(true)} aria-expanded={false} title={t('rc.showTip')}>
        <IconShieldCheck size={14} stroke={1.5} aria-hidden="true" />
        <span className={`sev-pill ${L.tone}`}>{t(`sec.l.${level}`)}</span>
        <span>{internal ? t('rc.badge.internal') : t('rc.badge.external')}</span>
      </button>
    );
  }

  return (
    <section className="route-card" aria-label={t('rc.title')}>
      <header>
        <b>{t('rc.title')}</b>
        {finished && stage >= 3 && <button type="button" className="route-fold" onClick={() => setUserOpen(false)} aria-expanded>{t('rc.fold')}</button>}
      </header>
      <ol>
        <li>
          <Mark state={state(0)} />
          <div>
            <span className={`route-title${stage === 0 ? ' is-active' : ''}`}>{t('rc.analyse')}</span>
            <p className="route-question">
              {analysis && analysis.spans.length > 0 && stage >= 0 ? <Highlighted text={question} spans={analysis.spans} /> : question}
            </p>
            {analysis && analysis.spans.length === 0 && stage >= 1 && <small className="route-none">{t('rc.noData')}</small>}
            {analysis && analysis.spans.length > 0 && (
              <small className="route-legend"><mark className="hl hl-red">{t('rc.legend.personal')}</mark> <mark className="hl hl-orange">{t('rc.legend.paie')}</mark></small>
            )}
          </div>
        </li>
        <li>
          <Mark state={state(1)} />
          <div>
            <span className={`route-title${stage === 1 ? ' is-active' : ''}`}>{t('rc.sensitivity')}</span>
            {stage >= 2 && <div className="route-reveal"><span className={`sev-pill ${L.tone}`}>{t(`sec.l.${level}`)}</span></div>}
          </div>
        </li>
        <li>
          <Mark state={state(2)} />
          <div>
            <span className={`route-title${stage === 2 ? ' is-active' : ''}`}>{t('rc.modelUsed')}</span>
            {stage >= 3 && model && (
              <div className="route-reveal route-model">
                {internal ? <IconLock size={16} stroke={1.5} aria-hidden="true" /> : <IconCloud size={16} stroke={1.5} aria-hidden="true" />}
                {imposed ? t('rc.m.imposed') : internal ? t('rc.m.internal') : t('rc.m.external')}
              </div>
            )}
          </div>
        </li>
      </ol>
      {reason && stage >= 3 && (
        <div className="route-why">
          <button type="button" onClick={() => setWhy(v => !v)} aria-expanded={why}>
            <IconChevronDown size={16} stroke={1.5} style={{ transform: why ? 'rotate(180deg)' : 'none' }} aria-hidden="true" />{t('rc.why')}
          </button>
          {why && <p>{reason}</p>}
        </div>
      )}
    </section>
  );
}
