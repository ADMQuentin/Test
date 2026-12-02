import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { IconArrowLeft, IconCloud, IconLock, IconShieldCheck } from '@tabler/icons-react';
import { SkeletonList } from '../components/Skeleton';
import { useI18n } from '../lib/i18n';

type Entry = { at: string; profile: string; level: 'sensible' | 'confidentiel' | 'interne' | 'public'; types: string[]; model: string; internal: boolean };
type Log = { items: Entry[]; total: number; levels: Record<string, number>; models: Record<string, number> };

const LEVELS = ['', 'sensible', 'confidentiel', 'interne', 'public'] as const;
const TONE: Record<string, string> = { sensible: 'sev-red', confidentiel: 'sev-orange', interne: 'sev-orange', public: 'sev-green' };

function fmt(iso: string, locale: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(locale, { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export default function SecurityLogPage() {
  const { t, locale } = useI18n();
  const [level, setLevel] = useState('');
  const [model, setModel] = useState('');
  const [log, setLog] = useState<Log | null>(null);
  const [facets, setFacets] = useState<Log | null>(null);   // unfiltered counts, so the filters keep their numbers

  useEffect(() => {
    const q = new URLSearchParams();
    if (level) q.set('level', level);
    if (model) q.set('model', model);
    fetch(`/api/security/log?${q}`).then(r => (r.ok ? r.json() : null)).then((d: Log | null) => {
      setLog(d ?? { items: [], total: 0, levels: {}, models: {} });
      if (!level && !model) setFacets(d);
    }).catch(() => setLog({ items: [], total: 0, levels: {}, models: {} }));
  }, [level, model]);

  useEffect(() => {
    fetch('/api/security/log').then(r => (r.ok ? r.json() : null)).then(setFacets).catch(() => {});
  }, []);

  const modelNames = Object.keys(facets?.models ?? {});

  return (
    <div style={{ paddingBottom: 60, maxWidth: 1000 }}>
      <Link to="/parametres" className="pay-link" style={{ marginBottom: 8 }}><IconArrowLeft size={16} stroke={1.5} />{t('sec.back')}</Link>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('sec.back')}</span>
        <h1>{t('sec.h1.a')}<strong>{t('sec.h1.b')}</strong></h1>
        <p style={{ color: 'var(--navy-500)', marginTop: 8 }}>
          {t('sec.lead')}
        </p>
      </div>

      <div className="pay-slot" style={{ marginBottom: 16 }}>
        <p className="pay-slot-label" id="sl-level">{t('sec.level')}</p>
        <div className="boss-sources" role="radiogroup" aria-labelledby="sl-level">
          {LEVELS.map(l => (
            <button key={l} type="button" role="radio" aria-checked={level === l} className={`pill-filter${level === l ? ' is-active' : ''}`} onClick={() => setLevel(l)}>
              {t(l === '' ? 'sec.l.all' : `sec.l.${l}`)}
              {l !== '' && <span className="pill-count">{facets?.levels[l] ?? 0}</span>}
            </button>
          ))}
        </div>
        <p className="pay-slot-label" id="sl-model" style={{ marginTop: 6 }}>{t('sec.model')}</p>
        <div className="boss-sources" role="radiogroup" aria-labelledby="sl-model">
          {['', ...modelNames].map(m => (
            <button key={m} type="button" role="radio" aria-checked={model === m} className={`pill-filter${model === m ? ' is-active' : ''}`} onClick={() => setModel(m)}>
              {m || t('sec.allModels')}
              {m !== '' && <span className="pill-count">{facets?.models[m] ?? 0}</span>}
            </button>
          ))}
        </div>
      </div>

      {log === null ? <SkeletonList rows={5} label={t('sec.loading')} /> : log.items.length === 0 ? (
        <div className="pay-empty" style={{ background: 'var(--violet-50)' }}>
          <IconShieldCheck size={26} stroke={1.5} style={{ color: 'var(--violet-600)' }} />
          <p style={{ fontWeight: 500 }}>{facets && facets.total > 0 ? t('sec.noMatch') : t('sec.empty')}</p>
        </div>
      ) : (
        <div className="xt">
          <div className="xt-bar"><b>{t(log.total > 1 ? 'sec.total.many' : 'sec.total.one', { n: log.total })}</b></div>
          <div className="xt-scroll">
            <table>
              <caption className="sr-only">{t('sec.caption')}</caption>
              <thead><tr><th>{t('sec.th.date')}</th><th>{t('sec.th.profile')}</th><th>{t('sec.th.level')}</th><th>{t('sec.th.data')}</th><th>{t('sec.th.model')}</th></tr></thead>
              <tbody>
                {log.items.map((e, i) => (
                  <tr key={`${e.at}-${i}`}>
                    <td style={{ whiteSpace: 'nowrap' }}>{fmt(e.at, locale)}</td>
                    <td>{e.profile}</td>
                    <td><span className={`sev-pill ${TONE[e.level]}`}>{t(`sec.l.${e.level}`)}</span></td>
                    <td>{e.types.length ? e.types.join(', ') : <span style={{ color: 'var(--navy-500)' }}>{t('sec.none')}</span>}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        {e.internal ? <IconLock size={16} stroke={1.5} aria-hidden="true" /> : <IconCloud size={16} stroke={1.5} aria-hidden="true" />}
                        {e.model}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
