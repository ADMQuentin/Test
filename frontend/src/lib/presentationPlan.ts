// What a slide of the plan looks like to the user: type badge, element count, two-line summary, estimated speaking time.

export type Slide = { type: string; titre: string; [k: string]: unknown };

type T = (key: string, vars?: Record<string, string | number>) => string;

/** Label of a slide type, in the language of the interface. */
export const typeLabel = (t: T, type: string): string => t(`type.${type}`) === `type.${type}` ? type : t(`type.${type}`);
const LIST_KEY: Record<string, string> = {
  synthese: 'chiffres_cles', deux_colonnes: 'colonnes', participants: 'personnes', trois_boites: 'boites', huit_boites: 'boites',
  processus: 'etapes', integrations: 'systemes', risques: 'risques', planning: 'lots', tableau: 'lignes', merci: 'contacts',
};

const arr = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? (v as Record<string, unknown>[]) : []);
const str = (v: unknown): string => (typeof v === 'string' ? v.trim() : '');

export function countOf(s: Slide): number {
  const k = LIST_KEY[s.type];
  return k ? arr(s[k]).length : 0;
}

export function countLabel(s: Slide, t: T): string {
  const n = countOf(s);
  if (n <= 0) return '';
  const base = t(`unit.${s.type}.one`).startsWith('unit.') ? 'unit.other' : `unit.${s.type}`;
  return t(`${base}.${n > 1 ? 'many' : 'one'}`, { n });
}

export function summarize(s: Slide, t: T): string {
  const join = (xs: string[]) => xs.filter(Boolean).join(' · ');
  switch (s.type) {
    case 'couverture': return str(s.sous_titre) || t('ps.sum.cover');
    case 'synthese': return str(s.message) || join(arr(s.chiffres_cles).map(k => `${str(k.valeur)} ${str(k.legende)}`));
    case 'deux_colonnes': return join(arr(s.colonnes).map(c => str(c.titre)));
    case 'participants': return join(arr(s.personnes).map(p => str(p.nom)));
    case 'trois_boites': case 'huit_boites': return join(arr(s.boites).map(b => str(b.titre)));
    case 'processus': return join(arr(s.etapes).map(e => str(e.libelle)));
    case 'integrations': return join([str(s.hub_module) || str(s.hub), ...arr(s.systemes).map(x => str(x.nom))]);
    case 'risques': return join(arr(s.risques).map(r => str(r.libelle)));
    case 'planning': return join(arr(s.lots).map(l => str(l.libelle)));
    case 'tableau': return join(arr(s.entetes as unknown as Record<string, unknown>[]).map(h => String(h)));
    case 'merci': return join(arr(s.contacts).map(c => str(c.nom))) || t('ps.sum.thanks');
    default: return '';
  }
}

/** 1 min 30 per slide. */
export function speakingTime(slides: number, t: T): string {
  const sec = slides * 90;
  const m = Math.floor(sec / 60), r = sec % 60;
  if (m === 0) return t('time.sec', { s: r });
  return r ? t('time.minsec', { m, s: r }) : t('time.min', { m });
}
