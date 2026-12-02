import { IconCloud, IconShieldLock } from '@tabler/icons-react';
import { useI18n } from '../lib/i18n';

// Which model really produced the answer (taken from the server response, never a fixed value).
export default function ModelTrust({ kind, model }: { kind: 'local' | 'cloud'; model: string }) {
  const { t } = useI18n();
  return (
    <span className={`model-trust is-${kind}`} title={t('model.used', { model })}>
      {kind === 'local' ? <IconShieldLock size={14} stroke={1.5} aria-hidden="true" /> : <IconCloud size={14} stroke={1.5} aria-hidden="true" />}
      {kind === 'local' ? t('chat.local') : t('chat.cloud')}
    </span>
  );
}
