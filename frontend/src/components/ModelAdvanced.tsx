import { useEffect, useState } from 'react';
import { IconSparkles, IconAdjustments, IconCheck } from '@tabler/icons-react';
import { AUTO, getModelPref, setModelPref } from '../lib/modelPref';
import { useI18n } from '../lib/i18n';

type Model = { id: string; label: string; vendor: string; mention: string };

// « Avancé » section of Paramètres: manual model choice for the assistant chat.
export default function ModelAdvanced() {
  const { t } = useI18n();
  const [models, setModels] = useState<Model[]>([]);
  const [pref, setPref] = useState<string>(getModelPref);

  useEffect(() => {
    fetch('/api/assistant/models')
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (d?.models) setModels(d.models); })
      .catch(() => {});
  }, []);

  function choose(id: string) {
    setPref(id);
    setModelPref(id);
  }

  const options: { id: string; label: string; sub: string }[] = [
    { id: AUTO, label: t('ma.auto'), sub: t('ma.autoSub') },
    ...models.map(m => ({ id: m.id, label: m.label, sub: m.vendor })),
  ];

  return (
    <div className="card-white" style={{ marginBottom: 24 }}>
      <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', fontSize: 15, display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
        <IconAdjustments size={18} stroke={1.5} style={{ color: 'var(--hrp-violet)' }} />
        {t('ma.title')}
      </p>
      <p style={{ fontSize: 14, color: 'var(--hrp-gris)', lineHeight: 1.6, marginBottom: 16 }}>
        {t('ma.text')}<b>{t('ma.mention')}</b>{t('ma.text2')}
      </p>
      <div role="radiogroup" aria-label={t('ma.aria')} className="suggest-list" style={{ marginTop: 0 }}>
        {options.map(o => {
          const on = pref === o.id;
          return (
            <button
              key={o.id}
              type="button"
              role="radio"
              aria-checked={on}
              className="suggest-chip"
              style={on ? { borderColor: 'var(--violet-600)', background: 'var(--violet-50)' } : undefined}
              onClick={() => choose(o.id)}
            >
              {o.id === AUTO ? <IconSparkles size={16} stroke={1.5} aria-hidden="true" /> : <span style={{ width: 16 }} />}
              <span style={{ flex: 1, minWidth: 0 }}>
                <b>{o.label}</b>
                <small style={{ display: 'block', color: 'var(--navy-500)' }}>{o.sub}</small>
              </span>
              {on && <IconCheck size={18} stroke={1.5} style={{ color: 'var(--violet-600)' }} />}
            </button>
          );
        })}
      </div>
    </div>
  );
}
