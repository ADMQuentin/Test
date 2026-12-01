import { IconAlertTriangle, IconChecklist, IconClipboardCheck, IconFileText, IconMail, IconMessageCircle, IconPresentation, IconScale, IconSearch, IconTool } from '@tabler/icons-react';
import type { Section } from './profile';
import { NAV_LABELS } from './useCases';

// The sections of each profile, in the order of the sidebar. The sidebar and the « Vos outils » row of the home page both read this list,
// so they always show the same sections, the same titles (NAV_LABELS) and the same order.
export type SectionItem = { key: keyof typeof NAV_LABELS; to: string; icon: typeof IconSearch };

export const SECTIONS: Record<Section, SectionItem[]> = {
  conseil: [
    { key: 'sf', to: '/successfactors', icon: IconSearch },
    { key: 'recette', to: '/cahier-de-recette', icon: IconClipboardCheck },
    { key: 'outils', to: '/outils-controle', icon: IconTool },
    { key: 'workshop', to: '/presentation', icon: IconPresentation },
  ],
  paie: [
    { key: 'paie', to: '/file', icon: IconFileText },
    { key: 'boss', to: '/conventions-boss', icon: IconScale },
    { key: 'controle', to: '/controle-paie', icon: IconChecklist },
    { key: 'dsn', to: '/anomalies-dsn', icon: IconAlertTriangle },
    { key: 'salarie', to: '/reponse-salarie', icon: IconMessageCircle },
    { key: 'synthese', to: '/synthese-cloture', icon: IconMail },
  ],
};

// One line under each card of the home page: 60 characters at most.
export const SECTION_DESC: Record<keyof typeof NAV_LABELS, string> = {
  sf: 'Paramétrage et bonnes pratiques, guides SAP cités',
  recette: 'Scénarios de test à partir de la spécification',
  outils: 'Pages de contrôle générées, exécutées sur votre poste',
  workshop: "Restitution d'atelier au template HR Path",
  paie: 'Lecture, contrôle et envoi en paie des arrêts',
  boss: "Règles de paie avec l'article cité",
  controle: 'Écarts entre le journal du mois et celui du précédent',
  dsn: 'Explication, correction et caractère bloquant',
  salarie: 'Analyse du bulletin et réponse prête à envoyer',
  synthese: 'Mail mensuel : effectif, mouvements, arrêts, actions',
};
