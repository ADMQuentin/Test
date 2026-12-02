import { IconChevronRight } from '@tabler/icons-react';
import type { Screen } from '../../lib/presentationStore';
import { useI18n } from '../../lib/i18n';

const STEPS: { id: Screen }[] = [{ id: 'composer' }, { id: 'plan' }, { id: 'presentation' }];

// Trail of the three screens. A screen that was reached stays clickable: going back never loses anything.
export default function Breadcrumb({ current, reached, onGo }: { current: Screen; reached: Record<Screen, boolean>; onGo: (s: Screen) => void }) {
  const { t } = useI18n();
  return (
    <nav className="pc-crumbs" aria-label={t('crumb.aria')}>
      <ol>
        {STEPS.map((s, i) => {
          const active = s.id === current;
          const enabled = reached[s.id] && !active;
          return (
            <li key={s.id}>
              {i > 0 && <IconChevronRight size={16} stroke={1.5} className="pc-crumb-sep" aria-hidden="true" />}
              {enabled ? (
                <button type="button" className="pc-crumb is-link" onClick={() => onGo(s.id)}>{t(`crumb.${s.id}`)}</button>
              ) : (
                <span className={`pc-crumb${active ? ' is-current' : ' is-off'}`} aria-current={active ? 'step' : undefined}>{t(`crumb.${s.id}`)}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
