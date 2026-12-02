import { useState } from 'react';
import { IconClockHour4, IconRestore } from '@tabler/icons-react';
import { MINUTES_SAVED, getMinutes, setMinutes, type TaskType } from '../lib/timeSaved';
import { useI18n } from '../lib/i18n';

const TYPES = Object.keys(MINUTES_SAVED) as TaskType[];

// Paramètres › average minutes saved per task type (feeds the « Temps gagné » indicator on the home page).
export default function TimeSavedSettings() {
  const { t } = useI18n();
  const [values, setValues] = useState<Record<TaskType, number>>(getMinutes);

  function change(task: TaskType, raw: string) {
    const n = Math.max(0, Math.min(1000, Math.round(Number(raw) || 0)));
    const next = { ...values, [task]: n };
    setValues(next);
    setMinutes(next);
  }

  function reset() {
    const next = { ...MINUTES_SAVED } as Record<TaskType, number>;
    setValues(next);
    setMinutes(next);
  }

  return (
    <div className="card-white" style={{ marginBottom: 24 }}>
      <p style={{ fontWeight: 700, color: 'var(--hrp-nuit)', fontSize: 15, display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
        <IconClockHour4 size={18} stroke={1.5} style={{ color: 'var(--hrp-violet)' }} />
        {t('ts.title')}
      </p>
      <p style={{ fontSize: 14, color: 'var(--hrp-gris)', lineHeight: 1.6, marginBottom: 16 }}>
        {t('ts.text')}
      </p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {TYPES.map(task => (
          <label key={task} style={{ display: 'flex', alignItems: 'center', gap: 12, fontSize: 14, color: 'var(--navy-900)' }}>
            <span style={{ flex: 1 }}>{t(`task.${task}`)}</span>
            <input
              type="number"
              min={0}
              max={1000}
              step={1}
              inputMode="numeric"
              value={values[task]}
              onChange={e => change(task, e.target.value)}
              aria-label={t('ts.aria', { task: t(`task.${task}`) })}
              style={{ width: 84, height: 44, padding: '0 10px', border: '1px solid var(--navy-200)', borderRadius: 10, font: 'inherit', textAlign: 'right' }}
            />
            <span style={{ width: 28, color: 'var(--navy-500)', fontSize: 13 }}>{t('ts.min')}</span>
          </label>
        ))}
      </div>
      <button type="button" className="suggest-chip" onClick={reset} style={{ marginTop: 16, width: 'auto' }}>
        <IconRestore size={16} stroke={1.5} aria-hidden="true" />
        {t('ts.reset')}
      </button>
    </div>
  );
}
