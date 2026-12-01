import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';

// Demo profiles (no real login). Each one sees a single use-case section.
export type Section = 'conseil' | 'paie';

// `examples`: questions shown (3 drawn at random on each opening) under the home prompt. They belong to the profile, hold no personal data
// and never match a section: a click only fills the prompt, the answer comes in the conversation.
export const PROFILES = [
  {
    id: 'thomas', first: 'Thomas', role: 'Consultant SIRH', initials: 'TH', section: 'conseil' as Section,
    examples: [
      'Quelle différence entre Time Off et Time Sheet dans SuccessFactors ?',
      'Prépare un ordre du jour de comité de pilotage pour un projet de migration SIRH',
      'Quelles sont les étapes d\'une reprise de données vers Employee Central ?',
      'Comment structurer un atelier de cadrage Recruiting d\'une journée ?',
      'Quels contrôles faire sur un mapping de postes avant import ?',
      'Résume les bonnes pratiques de gestion du changement sur un déploiement SuccessFactors',
    ],
  },
  {
    id: 'sophie', first: 'Sophie', role: 'Gestionnaire paie', initials: 'SO', section: 'paie' as Section,
    examples: [
      'Quel est le délai de carence d\'un arrêt maladie dans la convention Syntec ?',
      'Comment traiter une reprise à temps partiel thérapeutique en paie ?',
      'Quelles rubriques vérifier avant la clôture de paie du mois ?',
      'Comment se calcule l\'indemnité de licenciement d\'un cadre avec 8 ans d\'ancienneté ?',
      'Quels sont les motifs de rejet DSN les plus fréquents et comment les corriger ?',
      'Comment expliquer à un salarié la baisse de son net après une absence ?',
    ],
  },
] as const;

export type Profile = (typeof PROFILES)[number];

const PROFILE_KEY = 'demo-profile';

type Ctx = { profile: Profile; setProfileId: (id: string) => void };
const ProfileContext = createContext<Ctx | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState<string>(() => {
    try { return localStorage.getItem(PROFILE_KEY) || 'sophie'; } catch { return 'sophie'; }
  });
  const setProfileId = useCallback((next: string) => {
    setId(next);
    try { localStorage.setItem(PROFILE_KEY, next); } catch { /* ignore */ }
  }, []);
  const value = useMemo<Ctx>(
    () => ({ profile: PROFILES.find(p => p.id === id) ?? PROFILES[1], setProfileId }),
    [id, setProfileId],
  );
  return <ProfileContext.Provider value={value}>{children}</ProfileContext.Provider>;
}

export function useProfile(): Ctx {
  const ctx = useContext(ProfileContext);
  if (!ctx) throw new Error('useProfile must be used inside ProfileProvider');
  return ctx;
}
