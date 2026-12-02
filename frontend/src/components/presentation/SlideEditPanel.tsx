import { useEffect, useId, useRef, useState } from 'react';
import { IconPlus, IconTrash, IconX } from '@tabler/icons-react';
import type { Slide } from '../../lib/presentationPlan';
import { typeLabel } from '../../lib/presentationPlan';
import { useI18n } from '../../lib/i18n';

type Leaf = { key: string; label: string; kind?: 'text' | 'area' | 'bullets' };
type Field = Leaf & { list?: { fields: Leaf[]; add: string; max: number; blank: Record<string, unknown> } };

const L = (key: string, label: string, kind: Leaf['kind'] = 'text'): Leaf => ({ key, label, kind });
// Editable content by slide type. Values that are not listed (levels, directions, flags) are kept as they are.
const FIELDS: Record<string, Field[]> = {
  couverture: [L('sous_titre', 'ep.sous_titre')],
  synthese: [L('message', 'ep.message_principal', 'area'), L('sous_message', 'ep.sous_message', 'area'),
    { ...L('chiffres_cles', 'ep.chiffres_cl_s'), list: { fields: [L('valeur', 'ep.valeur'), L('legende', 'ep.l_gende')], add: 'ep.ajouter_un_chiffre', max: 4, blank: { valeur: '', legende: '' } } }],
  deux_colonnes: [{ ...L('colonnes', 'ep.colonnes'), list: { fields: [L('titre', 'ep.titre_de_la_colonne'), L('puces', 'ep.puces_une_par_ligne', 'bullets')], add: '', max: 2, blank: { titre: '', puces: [] } } }],
  participants: [{ ...L('personnes', 'ep.participants'), list: { fields: [L('nom', 'ep.nom'), L('fonction', 'ep.fonction'), L('role', 'ep.r_le_dans_le_projet')], add: 'ep.ajouter_une_personne', max: 8, blank: { nom: '', fonction: '', role: '' } } }],
  trois_boites: [L('sous_titre', 'ep.sous_titre', 'area'), { ...L('boites', 'ep.bo_tes'), list: { fields: [L('titre', 'ep.titre'), L('texte', 'ep.texte_une_ligne_par_puce', 'area')], add: '', max: 3, blank: { titre: '', texte: '' } } }],
  huit_boites: [L('sous_titre', 'ep.sous_titre', 'area'), { ...L('boites', 'ep.bo_tes'), list: { fields: [L('titre', 'ep.titre'), L('texte', 'ep.texte', 'area')], add: 'ep.ajouter_une_bo_te', max: 8, blank: { titre: '', texte: '' } } }],
  processus: [L('constat', 'ep.constat_encadr_du_bas', 'area'),
    { ...L('etapes', 'ep.tapes'), list: { fields: [L('libelle', 'ep.libell_26_caract_res_conseill_s'), L('detail', 'ep.pr_cision_40_caract_res_conseill_s')], add: 'ep.ajouter_une_tape', max: 8, blank: { libelle: '', detail: '', validation: false } } }],
  integrations: [L('hub', 'ep.solution_centrale'), L('hub_module', 'ep.module'),
    { ...L('systemes', 'ep.syst_mes_connect_s'), list: { fields: [L('nom', 'ep.nom'), L('frequence', 'ep.fr_quence_ou_pr_cision')], add: 'ep.ajouter_un_syst_me', max: 6, blank: { nom: '', sens: 'sortant', frequence: '' } } }],
  risques: [{ ...L('risques', 'ep.risques'), list: { fields: [L('libelle', 'ep.risque'), L('action', 'ep.action_de_ma_trise', 'area')], add: 'ep.ajouter_un_risque', max: 5, blank: { libelle: '', action: '', impact: 'moyen', probabilite: 'moyen' } } }],
  planning: [{ ...L('lots', 'ep.lots'), list: { fields: [L('libelle', 'ep.libell'), L('debut', 'ep.d_but_ex_2026_11_ou_mai_2027'), L('fin', 'ep.fin_vide_partir_de')], add: 'ep.ajouter_un_lot', max: 6, blank: { libelle: '', debut: '', fin: '' } } },
    { ...L('jalons', 'ep.jalons'), list: { fields: [L('libelle', 'ep.libell'), L('date', 'ep.date_ex_2027_04_01')], add: 'ep.ajouter_un_jalon', max: 6, blank: { libelle: '', date: '', bascule: false } } }],
  merci: [{ ...L('contacts', 'ep.contacts'), list: { fields: [L('nom', 'ep.nom'), L('role', 'ep.r_le')], add: 'ep.ajouter_un_contact', max: 3, blank: { nom: '', role: '' } } }],
};

type Obj = Record<string, unknown>;
const toLines = (v: unknown) => (Array.isArray(v) ? (v as string[]).join('\n') : String(v ?? ''));
const fromLines = (t: string) => t.split('\n');

function Input({ id, label, value, kind, onChange }: { id: string; label: string; value: unknown; kind?: Leaf['kind']; onChange: (v: unknown) => void }) {
  const area = kind === 'area' || kind === 'bullets';
  return (
    <div className="ep-field">
      <label htmlFor={id}>{label}</label>
      {area
        ? <textarea id={id} rows={kind === 'bullets' ? 4 : 3} value={kind === 'bullets' ? toLines(value) : String(value ?? '')} onChange={e => onChange(kind === 'bullets' ? fromLines(e.target.value) : e.target.value)} />
        : <input id={id} value={String(value ?? '')} onChange={e => onChange(e.target.value)} />}
    </div>
  );
}

export default function SlideEditPanel({ index, slide, busy, error, onApply, onClose }: {
  index: number; slide: Slide; busy: boolean; error: string | null; onApply: (s: Slide) => void; onClose: () => void;
}) {
  const { t } = useI18n();
  const uid = useId();
  const [draft, setDraft] = useState<Slide>(() => JSON.parse(JSON.stringify(slide)) as Slide);
  const [confirm, setConfirm] = useState(false);
  const first = useRef<HTMLInputElement>(null);
  const dirty = JSON.stringify(draft) !== JSON.stringify(slide);
  const set = (key: string, v: unknown) => setDraft(d => ({ ...d, [key]: v }));
  const tryClose = () => { if (dirty && !confirm) setConfirm(true); else onClose(); };

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    first.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { document.body.style.overflow = prev; opener?.focus?.(); };
  }, []);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); tryClose(); }
      if (e.key === 'Tab') {                              // focus stays inside the panel
        const f = Array.from(document.querySelectorAll<HTMLElement>('.ep-panel button:not(:disabled), .ep-panel input, .ep-panel textarea'));
        if (!f.length) return;
        const a = f[0], z = f[f.length - 1];
        if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
        else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
      }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  });

  const fields = FIELDS[slide.type] ?? [];
  const rows = (draft.type === 'tableau' ? (draft.lignes as string[][]) : []) ?? [];
  const heads = (draft.type === 'tableau' ? (draft.entetes as string[]) : []) ?? [];

  return (
    <div className="ep-scrim" onClick={tryClose}>
      <aside className="ep-panel" role="dialog" aria-modal="true" aria-labelledby={`${uid}-h`} onClick={e => e.stopPropagation()}>
        <header className="ep-head">
          <div>
            <h2 id={`${uid}-h`}>{t('ep.title', { n: index + 1 })}</h2>
            <span className="pc-badge" data-type={slide.type}>{typeLabel(t, slide.type)}</span>
          </div>
          <button type="button" className="pc-icon-btn" onClick={tryClose} aria-label={t('ep.close')}><IconX size={18} stroke={1.5} aria-hidden="true" /></button>
        </header>

        <div className="ep-body">
          <div className="ep-field">
            <label htmlFor={`${uid}-t`}>{t('ep.titleLabel')} <small>{t('ep.titleHint', { n: String(draft.titre ?? '').length })}</small></label>
            <input id={`${uid}-t`} ref={first} value={String(draft.titre ?? '')} maxLength={60} onChange={e => set('titre', e.target.value)} />
          </div>

          {fields.map(f => {
            if (!f.list) return <Input key={f.key} id={`${uid}-${f.key}`} label={t(f.label)} kind={f.kind} value={draft[f.key]} onChange={v => set(f.key, v)} />;
            const items = (Array.isArray(draft[f.key]) ? draft[f.key] : []) as Obj[];
            const setItem = (i: number, key: string, v: unknown) => set(f.key, items.map((it, k) => (k === i ? { ...it, [key]: v } : it)));
            return (
              <fieldset key={f.key} className="ep-group">
                <legend>{t(f.label)}</legend>
                {items.map((it, i) => (
                  <div key={i} className="ep-item">
                    <div className="ep-item-head">
                      <b>{t(f.label).replace(/s$/, '')} {i + 1}</b>
                      {f.list!.add && items.length > 1 && (
                        <button type="button" className="pc-icon-btn" onClick={() => set(f.key, items.filter((_, k) => k !== i))} aria-label={t('ep.delItem', { what: t(f.label).toLowerCase(), n: i + 1 })}><IconTrash size={16} stroke={1.5} aria-hidden="true" /></button>
                      )}
                    </div>
                    {f.list!.fields.map(lf => <Input key={lf.key} id={`${uid}-${f.key}-${i}-${lf.key}`} label={t(lf.label)} kind={lf.kind} value={it[lf.key]} onChange={v => setItem(i, lf.key, v)} />)}
                  </div>
                ))}
                {f.list.add && items.length < f.list.max && (
                  <button type="button" className="btn-tonal ep-add" onClick={() => set(f.key, [...items, { ...f.list!.blank }])}><IconPlus size={16} stroke={1.5} aria-hidden="true" />{t(f.list.add)}</button>
                )}
              </fieldset>
            );
          })}

          {draft.type === 'tableau' && (
            <fieldset className="ep-group">
              <legend>{t('ep.table')}</legend>
              <div className="ep-table" role="group" aria-label={t('ep.rows')} style={{ ['--cols' as string]: heads.length }}>
                {heads.map((h, c) => (
                  <input key={`h${c}`} className="is-head" aria-label={t('ep.head', { n: c + 1 })} value={h} onChange={e => set('entetes', heads.map((x, k) => (k === c ? e.target.value : x)))} />
                ))}
                {rows.map((row, r) => row.map((cell, c) => (
                  <input key={`${r}-${c}`} aria-label={t('ep.cell', { r: r + 1, c: heads[c] || t('ep.col', { n: c + 1 }) })} value={cell}
                    onChange={e => set('lignes', rows.map((rw, k) => (k === r ? rw.map((x, j) => (j === c ? e.target.value : x)) : rw)))} />
                )))}
              </div>
              <div className="ep-table-actions">
                {rows.length < 8 && <button type="button" className="btn-tonal ep-add" onClick={() => set('lignes', [...rows, heads.map(() => '')])}><IconPlus size={16} stroke={1.5} aria-hidden="true" />{t('ep.addRow')}</button>}
                {rows.length > 1 && (
                  <button type="button" className="btn-tonal ep-add" onClick={() => { set('lignes', rows.slice(0, -1)); if (Array.isArray(draft.statuts)) set('statuts', (draft.statuts as string[]).slice(0, rows.length - 1)); }}>
                    <IconTrash size={16} stroke={1.5} aria-hidden="true" />{t('ep.delRow')}
                  </button>
                )}
              </div>
            </fieldset>
          )}

          <Input id={`${uid}-notes`} label={t('ep.notes')} kind="area" value={draft.notes} onChange={v => set('notes', v)} />
        </div>

        <footer className="ep-foot">
          {error && <p className="pay-status is-error" role="alert" style={{ margin: 0 }}>{error}</p>}
          {confirm && <p className="pay-status" role="alert" style={{ margin: 0 }}>{t('ep.unsaved')}</p>}
          <div className="ep-foot-btns">
            <button type="button" className="btn-secondary" onClick={confirm ? onClose : tryClose}>{confirm ? t('ep.discard') : t('ep.cancel')}</button>
            {confirm && <button type="button" className="btn-secondary" onClick={() => setConfirm(false)}>{t('ep.continue')}</button>}
            {!confirm && <button type="button" className="btn-gradient" disabled={!dirty || busy} onClick={() => onApply(draft)}>{busy ? t('ep.applying') : t('ep.apply')}</button>}
          </div>
        </footer>
      </aside>
    </div>
  );
}
