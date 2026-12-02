import type { Section } from './profile';

// Demo "Reprendre" tasks per profile. `daysAgo` keeps the dates fresh whenever the demo is opened.
export type RecentTask = { name: string; daysAgo: number; to: string };

export const RECENT_TASKS: Record<Section, RecentTask[]> = {
  conseil: [
    { name: "Workflow d'approbation des congés, Employee Central", daysAgo: 0, to: '/successfactors' },
    { name: 'Atelier de cadrage Recruiting, client Groupe Delmas', daysAgo: 2, to: '/successfactors' },
    { name: 'Paramétrage des types d\'absence, lot 2', daysAgo: 5, to: '/successfactors' },
  ],
  paie: [
    { name: 'Revue des arrêts de travail, paie d\'octobre', daysAgo: 0, to: '/file' },
    { name: 'Import des avis d\'arrêt, site de Lyon', daysAgo: 1, to: '/import' },
    { name: 'Envoi en paie, lot de septembre', daysAgo: 6, to: '/envoi' },
  ],
};

export function formatTaskDate(daysAgo: number, locale = 'fr-FR', t: (key: string) => string = k => k, now = new Date()): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - daysAgo);
  const full = d.toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' });
  if (daysAgo === 0) return `${t('date.today')} · ${full}`;
  if (daysAgo === 1) return `${t('date.yesterday')} · ${full}`;
  return full;
}
