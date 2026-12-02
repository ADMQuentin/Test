import { useEffect, useRef, useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { IconScale } from '@tabler/icons-react';
import LiveSteps from '../components/LiveSteps';
import { jsonInit, useLiveRun } from '../lib/useLiveRun';
import { useLocation } from 'react-router-dom';
import { IconAlertTriangle, IconArrowUp, IconExternalLink, IconSearch, IconSparkles } from '@tabler/icons-react';

const SOURCES = ['boss', 'syntec', 'metallurgie', 'commerce', 'hcr'].map(id => ({ id }));

const SUGGESTIONS = [{ k: 'boss.sg.0', source: 'syntec' }, { k: 'boss.sg.1', source: 'metallurgie' }, { k: 'boss.sg.2', source: 'boss' }];

type Answer =
  | { found: false; message: string; source_label: string }
  | {
      found: true; source_label: string; regle: string; conditions: string[];
      exemple: { formule: string; resultat: string } | null;
      plus_favorable: { reponse: string; phrase: string };
      sources: { texte: string; article: string; url: string }[];
    };
type Turn = { id: number; question: string; source: string; answer?: Answer; error?: string };

function AnswerCard({ a }: { a: Answer }) {
  const { t } = useI18n();
  const DISCLAIMER = t('boss.disclaimer');
  if (!a.found) {
    return (
      <div className="boss-answer">
        <p className="boss-refusal">{a.message}</p>
        <p className="boss-disclaimer">{DISCLAIMER}</p>
      </div>
    );
  }
  return (
    <div className="boss-answer">
      <section><h3>{t('boss.rule')}</h3><p>{a.regle}</p></section>
      <section>
        <h3>{t('boss.conditions')}</h3>
        {a.conditions.length > 0 ? <ul>{a.conditions.map((c, i) => <li key={i}>{c}</li>)}</ul> : <p>{t('boss.noConditions')}</p>}
      </section>
      {a.exemple && (
        <section>
          <h3>{t('boss.example')}</h3>
          <p><b>{t('boss.formula')}</b> {a.exemple.formule}</p>
          <p><b>{t('boss.result')}</b> {a.exemple.resultat}</p>
        </section>
      )}
      <section>
        <h3>{t('boss.favorable')}</h3>
        <p><b>{a.plus_favorable.reponse}.</b> {a.plus_favorable.phrase}</p>
      </section>
      <section>
        <h3>{t('boss.sources')}</h3>
        <ul>
          {a.sources.map((s, i) => (
            <li key={i}>
              {s.texte}{s.article ? `, ${s.article}` : ''}{' '}
              <a href={s.url} target="_blank" rel="noopener noreferrer">{t('boss.official')}<IconExternalLink size={14} stroke={1.5} aria-hidden="true" /></a>
            </li>
          ))}
        </ul>
      </section>
      <p className="boss-disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

function BossPageInner() {
  const { t } = useI18n();
  const asked = (useLocation().state as { question?: string; source?: string } | null) ?? null;   // coming from a home suggestion
  const [source, setSource] = useState(asked?.source && SOURCES.some(s => s.id === asked.source) ? asked.source : 'boss');
  const [question, setQuestion] = useState(asked?.question ?? '');
  const [turns, setTurns] = useState<Turn[]>([]);
  const live = useLiveRun();
  const busy = live.busy;
  const idRef = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const label = (id: string) => t(`boss.src.${id}`);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [turns]);

  async function send() {
    const q = question.trim();
    if (q.length < 3 || busy) return;
    const id = idRef.current++;
    const history = turns.filter(x => x.answer?.found).slice(-4).map(x => ({ question: x.question, regle: x.answer && x.answer.found ? x.answer.regle : '' }));
    setTurns(prev => [...prev, { id, question: q, source }]);
    setQuestion('');
    const err = await live.run('/api/boss/ask-stream', jsonInit({ source, question: q, history }), ev => {
      if (ev.type === 'result') setTurns(prev => prev.map(x => (x.id === id ? { ...x, answer: ev.result as Answer } : x)));
      else if (ev.type === 'text') setTurns(prev => prev.map(x => (x.id === id && x.answer
        ? { ...x, answer: { ...x.answer, [ev.field]: ((x.answer as unknown as Record<string, string>)[ev.field] ?? '') + ev.text } as Answer } : x)));
    }, t('boss.err'));
    if (err) setTurns(prev => prev.map(x => (x.id === id ? { ...x, error: err } : x)));
  }

  return (
    <div style={{ paddingBottom: 60, maxWidth: 860 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.paie')}</span>
        <h1>{t('boss.h1.a')}<strong>{t('boss.h1.b')}</strong></h1>
        <p style={{ color: 'var(--navy-500)', marginTop: 8 }}>
          {t('boss.lead')}
        </p>
      </div>

      <div className="pay-slot" style={{ marginBottom: 16 }}>
        <p className="pay-slot-label" id="boss-source-label">{t('boss.source')}</p>
        <div role="radiogroup" aria-labelledby="boss-source-label" className="boss-sources">
          {SOURCES.map(s => (
            <button key={s.id} type="button" role="radio" aria-checked={source === s.id} className={`pill-filter${source === s.id ? ' is-active' : ''}`} onClick={() => setSource(s.id)}>
              {label(s.id)}
            </button>
          ))}
        </div>
      </div>

      {turns.length > 0 && (
        <div className="boss-thread">
          {turns.map(x => (
            <div key={x.id} className="boss-turn">
              <div className="chat-user" style={{ maxWidth: '100%' }}>
                {x.question}<small style={{ display: 'block', opacity: .7, marginTop: 4 }}>{label(x.source)}</small>
              </div>
              {x.answer ? <AnswerCard a={x.answer} /> : x.error ? (
                <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{x.error}</p>
              ) : (
                live.steps ? <LiveSteps steps={live.steps} title={t('boss.searching')} /> : null
              )}
            </div>
          ))}
          <div ref={endRef} />
        </div>
      )}

      <div className="prompt-card" style={{ maxWidth: 'none' }}>
        <textarea
          rows={1} value={question} aria-label={t('boss.ask')}
          placeholder={turns.length > 0 ? t('boss.ph.follow') : t('boss.ph.first')}
          onChange={e => setQuestion(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }}
          maxLength={1000}
        />
        <button type="button" className="btn-gradient" style={{ height: 44 }} disabled={busy || question.trim().length < 3} onClick={send} aria-label={t('prompt.send')}>
          <IconArrowUp size={18} stroke={1.5} />
          {t('prompt.send')}
        </button>
      </div>

      <div className="model-chips" style={{ justifyContent: 'flex-start' }}>
        <span className="model-chip is-on auto-mode">
          <IconSearch size={16} stroke={1.5} aria-hidden="true" />
          {t('boss.note')}
        </span>
      </div>

      {turns.length === 0 && (
        <div className="suggest-list" style={{ marginTop: 20 }} role="list" aria-label={t('boss.suggested')}>
          {SUGGESTIONS.map(s => (
            <button key={s.k} type="button" role="listitem" className="suggest-chip" onClick={() => { setQuestion(t(s.k)); setSource(s.source); }}>
              <IconSparkles size={16} stroke={1.5} aria-hidden="true" />
              <span style={{ flex: 1 }}>{t(s.k)}</span>
              <small style={{ color: 'var(--navy-500)' }}>{label(s.source).split(' (')[0]}</small>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function BossPage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('boss');
  if (intro) return <FeatureIntro icon={IconScale} title={t('uc.boss')} sentence={t('boss.lead')} onStart={dismissIntro} />;
  return <BossPageInner />;
}
