import { useCountUp } from '../lib/useCountUp';
import { useI18n } from '../lib/i18n';

function Num({ value, decimals = 0 }: { value: number; decimals?: number }) {
  const n = useCountUp(value);
  const { locale } = useI18n();
  return <b>{n.toLocaleString(locale, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}</b>;
}

// The three figures of the month on one quiet line, no card, separated by middle dots.
export default function StatsStrip({ tasks, hours, docs }: { tasks: number; hours: number; docs: number }) {
  const { t, locale } = useI18n();
  const h = Math.round(hours * 10) / 10;
  return (
    <p className="stats-line" aria-label={t('stats.aria', { tasks, hours: h.toLocaleString(locale), docs })}>
      <span aria-hidden="true"><Num value={tasks} /> {t('stats.tasks')}</span>
      <i aria-hidden="true">·</i>
      <span aria-hidden="true" title={t('stats.estimate')}><Num value={h} decimals={1} /> {t('stats.hours')}</span>
      <i aria-hidden="true">·</i>
      <span aria-hidden="true"><Num value={docs} /> {t('stats.docs')}</span>
    </p>
  );
}
