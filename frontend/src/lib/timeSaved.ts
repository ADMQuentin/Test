import type { Section } from './profile';

// Average minutes saved per completed task, by task type (defaults; to be made editable in Paramètres).
export const MINUTES_SAVED = {
  sf_question: 12,       // question answered from the SAP documentation
  workshop: 90,          // client workshop deck prepared
  recette: 120,          // test book generated
  arret: 6,              // work-stoppage notice read and checked
  paie_question: 10,     // payroll question answered
  envoi: 45,             // payroll batch sent
} as const;
export type TaskType = keyof typeof MINUTES_SAVED;

// Demo: tasks completed this month, per profile (no real activity log yet).
export const TASKS_THIS_MONTH: Record<Section, Partial<Record<TaskType, number>>> = {
  conseil: { sf_question: 24, workshop: 3, recette: 2 },
  paie: { arret: 142, paie_question: 18, envoi: 2 },
};

export function hoursSavedThisMonth(section: Section, minutes: Record<TaskType, number> = MINUTES_SAVED): number {
  const counts = TASKS_THIS_MONTH[section];
  const total = (Object.keys(counts) as TaskType[]).reduce((sum, t) => sum + (counts[t] ?? 0) * minutes[t], 0);
  return total / 60;
}

export function formatHours(h: number): string {
  return `${h.toLocaleString('fr-FR', { maximumFractionDigits: 1 })} h`;
}

export const TASK_LABELS: Record<TaskType, string> = {
  sf_question: 'Question SuccessFactors répondue',
  workshop: 'Atelier client préparé',
  recette: 'Cahier de recette généré',
  arret: 'Arrêt de travail traité',
  paie_question: 'Question paie répondue',
  envoi: 'Envoi en paie',
};

// Edited durations are kept in the browser (like the demo profile); missing or invalid values fall back to the defaults.
const KEY = 'time-saved-minutes';

export function getMinutes(): Record<TaskType, number> {
  const out = { ...MINUTES_SAVED } as Record<TaskType, number>;
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || '{}') as Partial<Record<TaskType, unknown>>;
    for (const t of Object.keys(out) as TaskType[]) {
      const v = saved[t];
      if (typeof v === 'number' && Number.isFinite(v) && v >= 0) out[t] = v;
    }
  } catch { /* ignore */ }
  return out;
}

export function setMinutes(m: Record<TaskType, number>): void {
  try { localStorage.setItem(KEY, JSON.stringify(m)); } catch { /* ignore */ }
}

// Demo: documents analysed this month, per profile (scans, bulletins, journals, workbooks…).
export const DOCS_ANALYZED: Record<Section, number> = { conseil: 41, paie: 187 };

export function tasksThisMonth(section: Section): number {
  return Object.values(TASKS_THIS_MONTH[section]).reduce<number>((a, b) => a + (b ?? 0), 0);
}
