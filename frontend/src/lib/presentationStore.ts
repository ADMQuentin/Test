import { useSyncExternalStore } from 'react';
import { readSse } from './sse';
import { tr } from './i18n';
import type { Slide } from './presentationPlan';
import type { ThumbModel } from './thumbModel';

// State of the « Présentation » page, kept outside the components: going back and forth between the three screens (or leaving the page and
// coming back) never loses what was typed, attached or computed. The prompt and the template also survive a reload (session storage).

export type Screen = 'composer' | 'plan' | 'presentation';
export type Card = { uid: number; slide: Slide };
export type PlanData = { client: string; date: string; cards: Card[] };
export type Step = { id: string; label: string; state: 'pending' | 'active' | 'done' };
export type HistoryEntry = { id: string; at: string; kind: string; label: string };
export type PlanJson = { client: string; date: string; slides: Slide[] };
/** A generated (stored) presentation: its plan, and its thumbnails grouped by plan slide (a slide can take two slides of the file). */
export type Built = { id: string; name: string; slides: number; corrections: number; plan: PlanJson; groups: ThumbModel[][]; history: HistoryEntry[] };
export type LibraryItem = { id: string; name: string; title: string; created: string; updated?: string; slides: number; cover: ThumbModel | null };
export type ServerState = { id: string; name: string; slides: number; corrections: number; plan: PlanJson; groups: ThumbModel[][]; history: HistoryEntry[]; changed: number[] };
/** Generation in progress: the plan slides rendered so far (models by plan slide index). */
export type Gen = { id: string | null; total: number; done: number; models: Record<number, ThumbModel[]>; startedAt: number; error: string | null };

export type PresentationState = {
  screen: Screen;
  prompt: string;
  template: string;
  files: File[];
  status: 'idle' | 'running' | 'done' | 'error';
  steps: Step[] | null;
  progress: string;
  startedAt: number | null;
  error: string | null;
  plan: PlanData | null;
  busyCards: number[];          // cards waiting for the model (regenerate / add)
  adjusting: boolean;
  editError: string | null;
  building: boolean;
  buildError: string | null;
  built: Built | null;
  gen: Gen | null;
  notice: string | null;
  tab: 'create' | 'history';
  pending: number[];            // plan slides of the generated presentation being rewritten (grey thumbnails)
  busyBuilt: boolean;           // an edit of the generated presentation is running
  builtError: string | null;
  library: { items: LibraryItem[] | null; loading: boolean; error: string | null };
};

const KEY = 'presentation.draft';
const saved = (() => {
  try { return JSON.parse(sessionStorage.getItem(KEY) ?? '{}') as { prompt?: string; template?: string }; } catch { return {}; }
})();

let state: PresentationState = {
  screen: 'composer', prompt: saved.prompt ?? '', template: saved.template ?? 'hrpath', files: [],
  status: 'idle', steps: null, progress: '', startedAt: null, error: null, plan: null, busyCards: [], adjusting: false, editError: null, building: false, buildError: null, built: null, gen: null, notice: null, tab: 'create', pending: [], busyBuilt: false, builtError: null, library: { items: null, loading: false, error: null },
};
const listeners = new Set<() => void>();
let ctrl: AbortController | null = null;
let uid = 0;

function set(patch: Partial<PresentationState>) {
  state = { ...state, ...patch };
  if ('prompt' in patch || 'template' in patch) {
    try { sessionStorage.setItem(KEY, JSON.stringify({ prompt: state.prompt, template: state.template })); } catch { /* storage full or disabled */ }
  }
  listeners.forEach(l => l());
}
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export function usePresentation(): PresentationState {
  return useSyncExternalStore(subscribe, () => state);
}

const planJson = (p: PlanData) => ({ client: p.client, date: p.date, slides: p.cards.filter(c => c.slide.type !== 'pending').map(c => c.slide) });
const cut = (t: string) => t.slice(0, 60);

async function editCall(body: Record<string, unknown>): Promise<Record<string, unknown>> {
  const r = await fetch('/api/presentation/plan-edit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const b = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof b.detail === 'string' ? b.detail : tr('st.editErr'));
  return b;
}
const patchCards = (fn: (c: Card[]) => Card[]) => { if (state.plan) set({ plan: { ...state.plan, cards: fn(state.plan.cards) } }); };

export const actions = {
  go: (screen: Screen) => set({ screen }),
  setPrompt: (prompt: string) => set({ prompt }),
  setTemplate: (template: string) => set({ template }),
  setFiles: (files: File[]) => set({ files }),
  setPlan: (plan: PlanData | null) => set({ plan }),

  /** Back to an empty composer: the only action that clears the input. */
  reset() {
    ctrl?.abort(); ctrl = null;
    set({ screen: 'composer', prompt: '', files: [], status: 'idle', steps: null, progress: '', startedAt: null, error: null, plan: null, busyCards: [], adjusting: false, editError: null, building: false, buildError: null, built: null, gen: null, notice: null, pending: [], busyBuilt: false, builtError: null });
  },

  /** Stops the planning; the composer keeps everything that was typed. */
  cancel() {
    ctrl?.abort(); ctrl = null;
    set({ status: 'idle', steps: null, progress: '', startedAt: null, error: null, screen: 'composer' });
  },

  /** Plan from the free prompt and/or the attached documents (either one alone is enough). */
  async prepare(profileId: string) {
    if (state.status === 'running') return;
    ctrl = new AbortController();
    const mine = ctrl;
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; mine.abort(); }, 360000);       // never wait more than 6 minutes
    set({ screen: 'plan', status: 'running', steps: null, progress: '', startedAt: Date.now(), error: null, plan: null, built: null, gen: null, buildError: null });
    const fd = new FormData();
    state.files.forEach(f => fd.append('files', f));
    fd.append('prompt', state.prompt); fd.append('template', state.template); fd.append('profile', profileId);
    const fallback = tr('st.planErr');
    let failure: string | null = null;
    try {
      const r = await fetch('/api/presentation/plan-stream', { method: 'POST', body: fd, signal: mine.signal });
      if (!r.ok) {
        const b = await r.json().catch(() => ({}));
        failure = typeof b.detail === 'string' ? b.detail : fallback;
      } else {
        await readSse<{ type: string; [k: string]: unknown }>(r, ev => {
          if (ev.type === 'steps') set({ steps: (ev.steps as { id: string; label: string }[]).map(s => ({ ...s, state: 'pending' as const })) });
          else if (ev.type === 'step') set({ steps: state.steps && state.steps.map(s => (s.id === ev.id ? { ...s, state: ev.state as Step['state'] } : s)) });
          else if (ev.type === 'error') failure = String(ev.message || fallback);
          else if (ev.type === 'progress' && typeof ev.message === 'string') set({ progress: ev.message });
          else if (ev.type === 'result') {
            const p = ev.result as { client: string; date: string; plan?: { slides: Slide[] } };
            set({ plan: { client: p.client, date: p.date, cards: (p.plan?.slides ?? []).map(sl => ({ uid: ++uid, slide: sl })) } });
          }
        });
      }
    } catch {
      if (mine.signal.aborted && !timedOut) { clearTimeout(timer); return; }           // cancelled by the user: cancel() already reset the status
      failure = timedOut ? tr('st.timeout') : fallback;
    }
    clearTimeout(timer);
    if (ctrl !== mine) return;
    ctrl = null;
    if (failure || !state.plan) set({ status: 'error', steps: null, error: failure ?? fallback });
    else set({ status: 'done', steps: null });
  },

  // ── Edits of the plan (kept while going back and forth between screens) ──
  renameCard: (id: number, titre: string) => patchCards(cs => cs.map(c => (c.uid === id ? { ...c, slide: { ...c.slide, titre: cut(titre) } } : c))),
  moveCard(from: number, to: number) {
    patchCards(cs => {
      if (from === to || from < 0 || to < 0 || from >= cs.length || to >= cs.length) return cs;
      const n = [...cs]; const [x] = n.splice(from, 1); n.splice(to, 0, x); return n;
    });
  },
  duplicateCard: (id: number) => patchCards(cs => {
    const i = cs.findIndex(c => c.uid === id);
    if (i < 0) return cs;
    const copy: Card = { uid: ++uid, slide: { ...(JSON.parse(JSON.stringify(cs[i].slide)) as Slide), titre: cut(`${cs[i].slide.titre} (copie)`) } };
    return [...cs.slice(0, i + 1), copy, ...cs.slice(i + 1)];
  }),
  removeCard: (id: number) => patchCards(cs => cs.filter(c => c.uid !== id)),
  clearEditError: () => set({ editError: null }),

  /** New content for one slide, from an optional instruction. The other slides do not move. */
  async regenerateCard(id: number, instruction: string, profileId: string) {
    const p = state.plan;
    if (!p || state.busyCards.includes(id)) return;
    const index = p.cards.filter(c => c.slide.type !== 'pending').findIndex(c => c.uid === id);
    if (index < 0) return;
    set({ busyCards: [...state.busyCards, id], editError: null });
    try {
      const out = await editCall({ mode: 'regenerate', plan: planJson(p), index, instruction, profile: profileId });
      patchCards(cs => cs.map(c => (c.uid === id ? { ...c, slide: out.slide as Slide } : c)));
    } catch (e) {
      set({ editError: e instanceof Error ? e.message : tr('st.regenErr') });
    } finally { set({ busyCards: state.busyCards.filter(x => x !== id) }); }
  },

  /** A new slide from « Que doit contenir cette slide ? », inserted before the closing slide (or at the end). */
  async addSlide(instruction: string, profileId: string): Promise<boolean> {
    const p = state.plan;
    if (!p) return false;
    const token = -(++uid);                                   // placeholder card while the model writes
    const at = p.cards.length && p.cards[p.cards.length - 1].slide.type === 'merci' ? p.cards.length - 1 : p.cards.length;
    set({ busyCards: [...state.busyCards, token], editError: null });
    patchCards(cs => [...cs.slice(0, at), { uid: token, slide: { type: 'pending', titre: 'Nouvelle slide…' } }, ...cs.slice(at)]);
    try {
      const out = await editCall({ mode: 'add', plan: planJson(p), instruction, profile: profileId });
      patchCards(cs => cs.map(c => (c.uid === token ? { uid: ++uid, slide: out.slide as Slide } : c)));
      return true;
    } catch (e) {
      patchCards(cs => cs.filter(c => c.uid !== token));
      set({ editError: e instanceof Error ? e.message : tr('st.addErr') });
      return false;
    } finally { set({ busyCards: state.busyCards.filter(x => x !== token) }); }
  },

  /** A global instruction: the model sees the plan as edited by hand and keeps what the instruction does not concern. */
  async adjustPlan(instruction: string, profileId: string): Promise<boolean> {
    const p = state.plan;
    if (!p || state.adjusting) return false;
    set({ adjusting: true, editError: null });
    try {
      const out = await editCall({ mode: 'adjust', plan: planJson(p), instruction, profile: profileId });
      const np = out.plan as { client: string; date: string; slides: Slide[] };
      const old = new Map(p.cards.map(c => [JSON.stringify(c.slide), c.uid]));
      set({ plan: { client: np.client, date: np.date, cards: np.slides.map(sl => ({ uid: old.get(JSON.stringify(sl)) ?? ++uid, slide: sl })) } });
      return true;
    } catch (e) {
      set({ editError: e instanceof Error ? e.message : tr('st.adjustErr') });
      return false;
    } finally { set({ adjusting: false }); }
  },

  /** Renders the presentation slide by slide (one event per slide feeds the thumbnails) and moves to the last screen. */
  async build(profileId: string) {
    if (!state.plan || state.building) return;
    const fallback = tr('st.genErr');
    const gen: Gen = { id: null, total: planJson(state.plan).slides.length, done: 0, models: {}, startedAt: Date.now(), error: null };
    set({ building: true, buildError: null, built: null, notice: null, gen, screen: 'presentation' });
    const patch = (g: Partial<Gen>) => set({ gen: state.gen ? { ...state.gen, ...g } : state.gen });
    let failure: string | null = null;
    try {
      const r = await fetch('/api/presentation/generate-stream', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ plan: planJson(state.plan), template: state.template, profile: profileId }),
      });
      if (!r.ok) {
        const b = await r.json().catch(() => ({}));
        failure = typeof b.detail === 'string' ? b.detail : fallback;
      } else {
        await readSse<{ type: string; [k: string]: unknown }>(r, ev => {
          if (ev.type === 'start') patch({ id: String(ev.id), total: Number(ev.total) || gen.total });
          else if (ev.type === 'slide' && state.gen) {
            const models = { ...state.gen.models, [Number(ev.index)]: ev.models as ThumbModel[] };
            patch({ models, done: Object.keys(models).length });
          } else if (ev.type === 'error') failure = String(ev.message || fallback);
          else if (ev.type === 'done' && state.gen) {
            const g = state.gen;
            const groups = (ev.groups as ThumbModel[][] | undefined) ?? Object.keys(g.models).map(Number).sort((a, b) => a - b).map(k => g.models[k]);
            set({
              built: { id: String(ev.id), name: String(ev.name), slides: Number(ev.slides), corrections: Number(ev.corrections) || 0, plan: ev.plan as PlanJson, groups, history: [] },
              gen: null, pending: [],
            });
          }
        });
        if (!failure && !state.built) failure = fallback;
      }
    } catch {
      failure = fallback;
    }
    if (failure) patch({ error: failure });
    set({ building: false });
  },

  /** A copy of the stored presentation; the screen then shows the copy. */
  async duplicate(): Promise<void> {
    const b = state.built;
    if (!b) return;
    try {
      const r = await fetch(`/api/presentation/${b.id}/duplicate`, { method: 'POST' });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : tr('st.copyErr'));
      set({ built: { ...b, id: String(j.id) }, notice: tr('st.copied') });
    } catch (e) {
      set({ notice: e instanceof Error ? e.message : tr('st.copyErr') });
    }
  },
  setNotice: (notice: string | null) => set({ notice }),
  setTab: (tab: 'create' | 'history') => set({ tab }),
  clearBuiltError: () => set({ builtError: null }),

  // ── Edits of the generated presentation ──

  /** Replace what the screen shows by the server's state (plan, thumbnails, journal). */
  applyState(st: ServerState, notice?: string): void {
    set({
      built: { id: st.id, name: st.name, slides: st.slides, corrections: st.corrections, plan: st.plan, groups: st.groups, history: st.history },
      pending: [], builtError: null, ...(notice !== undefined ? { notice } : {}),
    });
  },

  /** One slide: new content from the side panel, a short instruction, or deletion. Only that thumbnail goes grey meanwhile. */
  async editSlide(index: number, body: { op?: 'update' | 'delete'; content?: Slide; instruction?: string }): Promise<boolean> {
    const b = state.built;
    if (!b || state.busyBuilt) return false;
    set({ busyBuilt: true, builtError: null, pending: [index] });
    try {
      const r = await fetch(`/api/presentation/${b.id}/slides/${index}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : tr('st.editErr'));
      actions.applyState(j as ServerState);
      return true;
    } catch (e) {
      set({ builtError: e instanceof Error ? e.message : 'La modification n\'a pas pu être faite.', pending: [] });
      return false;
    } finally { set({ busyBuilt: false }); }
  },

  /** A global instruction (« ajoute une slide budget… »): the slides it concerns go grey, the others do not move. */
  async adjustBuilt(instruction: string): Promise<boolean> {
    const b = state.built;
    if (!b || state.busyBuilt) return false;
    const snapshot = b;
    set({ busyBuilt: true, builtError: null });
    let ok = false;
    let failure: string | null = null;
    try {
      const r = await fetch(`/api/presentation/${b.id}/adjust`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ instruction }) });
      if (!r.ok) {
        const j = await r.json().catch(() => ({}));
        failure = typeof j.detail === 'string' ? j.detail : tr('st.editErr');
      } else {
        await readSse<{ type: string; [k: string]: unknown }>(r, ev => {
          if (ev.type === 'plan') {
            // thumbnails of the unchanged slides are kept (matched by content), the others become grey placeholders
            const plan = ev.plan as PlanJson;
            const changed = new Set(ev.changed as number[]);
            const pool = new Map<string, ThumbModel[][]>();
            snapshot.plan.slides.forEach((sl, i) => { const k = JSON.stringify(sl); pool.set(k, [...(pool.get(k) ?? []), snapshot.groups[i] ?? []]); });
            const groups = plan.slides.map((sl, i) => (changed.has(i) ? [] : (pool.get(JSON.stringify(sl))?.shift() ?? [])));
            set({ built: { ...snapshot, plan, groups }, pending: [...changed] });
          } else if (ev.type === 'slide' && state.built) {
            const groups = state.built.groups.map((g, i) => (i === Number(ev.index) ? (ev.models as ThumbModel[]) : g));
            set({ built: { ...state.built, groups }, pending: state.pending.filter(i => i !== Number(ev.index)) });
          } else if (ev.type === 'error') failure = String(ev.message || 'La modification n\'a pas pu être faite.');
          else if (ev.type === 'done') { actions.applyState(ev.state as ServerState); ok = true; }
        });
        if (!ok && !failure) failure = tr('st.editErr');
      }
    } catch {
      failure = tr('st.editErr');
    }
    if (!ok) set({ built: snapshot, pending: [], builtError: failure });
    set({ busyBuilt: false });
    return ok;
  },

  /** Cancels the last edit of the journal. */
  async undoLast(): Promise<void> {
    const b = state.built;
    if (!b || state.busyBuilt) return;
    set({ busyBuilt: true, builtError: null });
    try {
      const r = await fetch(`/api/presentation/${b.id}/undo`, { method: 'POST' });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : tr('st.undoErr'));
      actions.applyState(j as ServerState);
    } catch (e) {
      set({ builtError: e instanceof Error ? e.message : tr('st.undoErr2') });
    } finally { set({ busyBuilt: false }); }
  },

  // ── « Mes présentations » ──

  async loadLibrary(): Promise<void> {
    set({ library: { ...state.library, loading: true, error: null } });
    try {
      const r = await fetch('/api/presentation/list');
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(tr('st.listErr'));
      set({ library: { items: (j.items ?? []) as LibraryItem[], loading: false, error: null } });
    } catch (e) {
      set({ library: { items: state.library.items, loading: false, error: e instanceof Error ? e.message : tr('st.listErr') } });
    }
  },

  /** Reopens a stored presentation on the result screen (its plan is also loaded, so the « Plan » step works). */
  async openPresentation(id: string): Promise<string | null> {
    try {
      const r = await fetch(`/api/presentation/item/${id}`);
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : tr('st.openErr'));
      const st = j as ServerState;
      set({
        tab: 'create', screen: 'presentation', gen: null, status: 'done', error: null, steps: null, startedAt: null,
        plan: { client: st.plan.client, date: st.plan.date, cards: st.plan.slides.map(sl => ({ uid: ++uid, slide: sl })) },
      });
      actions.applyState(st, '');
      return null;
    } catch (e) {
      return e instanceof Error ? e.message : tr('st.openErr');
    }
  },

  async duplicateStored(id: string): Promise<string | null> {
    try {
      const r = await fetch(`/api/presentation/${id}/duplicate`, { method: 'POST' });
      if (!r.ok) throw new Error(tr('st.copyErr'));
      await actions.loadLibrary();
      return null;
    } catch (e) { return e instanceof Error ? e.message : tr('st.copyErr'); }
  },

  async deleteStored(id: string): Promise<string | null> {
    try {
      const r = await fetch(`/api/presentation/item/${id}`, { method: 'DELETE' });
      if (!r.ok) throw new Error(tr('st.delErr'));
      if (state.built?.id === id) set({ built: null, gen: null, screen: 'composer' });
      await actions.loadLibrary();
      return null;
    } catch (e) { return e instanceof Error ? e.message : tr('st.delErr'); }
  },
};
