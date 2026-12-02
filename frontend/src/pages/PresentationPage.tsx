import { useEffect, type KeyboardEvent } from 'react';
import { IconPresentation } from '@tabler/icons-react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import Breadcrumb from '../components/presentation/Breadcrumb';
import Composer from '../components/presentation/Composer';
import PlanScreen from '../components/presentation/PlanScreen';
import LibraryScreen from '../components/presentation/LibraryScreen';
import ResultScreen from '../components/presentation/ResultScreen';
import { useI18n } from '../lib/i18n';
import { useProfile } from '../lib/profile';
import { actions, usePresentation, type Screen } from '../lib/presentationStore';

const TABS = [{ id: 'create', key: 'pres.tab.create' }, { id: 'history', key: 'pres.tab.history' }] as const;

function PresentationInner() {
  const { t } = useI18n();
  const { profile } = useProfile();
  const st = usePresentation();
  const reached: Record<Screen, boolean> = { composer: true, plan: st.status !== 'idle', presentation: st.built !== null || st.gen !== null };
  const current: Screen = st.screen === 'plan' && !reached.plan ? 'composer' : st.screen === 'presentation' && !reached.presentation ? 'composer' : st.screen;
  const wide = st.tab === 'create' && current === 'presentation';

  useEffect(() => {                                       // page background of the charter, only while this page is shown
    const el = document.querySelector('.app-content');
    el?.classList.add('pc-bg');
    return () => el?.classList.remove('pc-bg');
  }, []);

  function tabKey(e: KeyboardEvent, i: number) {
    const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const next = TABS[(i + d + TABS.length) % TABS.length];
    actions.setTab(next.id);
    document.getElementById(`pc-tab-${next.id}`)?.focus();
  }

  return (
    <div className={`pc-page${wide ? ' is-wide' : ''}`}>
      <div className="pc-tabs" role="tablist" aria-label={t('pres.tabs')}>
        {TABS.map((tab, i) => (
          <button
            key={tab.id} id={`pc-tab-${tab.id}`} type="button" role="tab" aria-selected={st.tab === tab.id} aria-controls="pc-tabpanel" tabIndex={st.tab === tab.id ? 0 : -1}
            className={`pc-tab${st.tab === tab.id ? ' is-on' : ''}`} onClick={() => actions.setTab(tab.id)} onKeyDown={e => tabKey(e, i)}
          >{t(tab.key)}</button>
        ))}
      </div>
      <div id="pc-tabpanel" role="tabpanel" aria-labelledby={`pc-tab-${st.tab}`}>
        {st.tab === 'history' ? (
          <div className="pc-screen"><LibraryScreen /></div>
        ) : (
          <>
            <Breadcrumb current={current} reached={reached} onGo={actions.go} />
            <div key={current} className="pc-screen">
              {current === 'composer' && (
                <Composer
                  prompt={st.prompt} files={st.files} template={st.template} busy={st.status === 'running'}
                  onPrompt={actions.setPrompt} onFiles={actions.setFiles} onTemplate={actions.setTemplate} onSubmit={() => actions.prepare(profile.id)}
                />
              )}
              {current === 'plan' && <PlanScreen />}
              {current === 'presentation' && <ResultScreen onRetry={() => actions.build(profile.id)} />}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export default function PresentationPage() {
  const { t } = useI18n();
  const [intro, dismiss] = useIntro('presentation');
  if (intro) return <FeatureIntro icon={IconPresentation} title={t('uc.workshop')} sentence={t('pres.intro')} onStart={dismiss} />;
  return <PresentationInner />;
}
