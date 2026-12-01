import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useProfile } from '../lib/profile';
import { AUTO, getModelPref } from '../lib/modelPref';
import { DOCS_ANALYZED, getMinutes, hoursSavedThisMonth, tasksThisMonth } from '../lib/timeSaved';
import StatsStrip from '../components/StatsStrip';
import { RECENT_TASKS, formatTaskDate } from '../lib/recentTasks';
import { SECTIONS } from '../lib/sections';
import { useI18n } from '../lib/i18n';
import { EXAMPLES_EN } from '../lib/locales/en';
import { renderMarkdown } from '../lib/markdown';
import LiveSteps from '../components/LiveSteps';
import RoutingCard, { type Analysis } from '../components/RoutingCard';
import { IconLock, IconCloud, IconShieldLock, IconHistory, IconAlertCircle, IconArrowUp, IconLoader2, IconPaperclip, IconPlus, IconPlayerStopFilled, IconX } from '@tabler/icons-react';

// ── Models (the list comes from /api/assistant/models; this is only a fallback) ──

type Model = { id: string; label: string; vendor: string; mention: string; aliases: string[]; default: boolean };

const FALLBACK_MODELS: Model[] = [
  { id: 'claude', label: 'Claude Sonnet 5.5', vendor: 'Anthropic', mention: 'claude', aliases: ['claude', 'sonnet', 'anthropic'], default: true },
  { id: 'gpt', label: 'GPT-6 Sol', vendor: 'OpenAI', mention: 'gpt', aliases: ['gpt', 'openai', 'chatgpt', 'gpt6', 'gpt-6', 'sol'], default: false },
  { id: 'mistral', label: 'Mistral Medium', vendor: 'Mistral', mention: 'mistral', aliases: ['mistral'], default: false },
  { id: 'understand', label: 'Understand AI', vendor: 'Understand Tech', mention: 'understand', aliases: ['understand', 'understandai', 'ua'], default: false },
];

const BADGE: Record<string, string> = { claude: 'C', gpt: 'G', mistral: 'M', understand: 'U' };

// ── Chat ───────────────────────────────────────────────────────────────────

type Attach = {
  key: number;
  name: string;
  kind: string;                 // image | pdf | text
  pages: number;
  ocr_pages: number;
  preview: string | null;       // small thumbnail returned by the server
  view: string | null;          // larger local view of an image (object URL)
  text: string;
  truncated: boolean;
  status: 'reading' | 'ready' | 'error';
  error?: string;
};

type Route = { level: 'sensible' | 'confidentiel' | 'interne' | 'public'; types: string[]; labels: string[]; docs: string[]; has_secret: boolean; model: string; internal: boolean; reason: string; imposed?: boolean };
type Msg = { id: number; role: 'user' | 'assistant'; content: string; model?: string; kind?: 'local' | 'cloud'; route?: Route; analysis?: Analysis | null; error?: string; streaming?: boolean; attachments?: Attach[] };

const MAX_FILES = 5;
const MAX_BYTES = 15 * 1024 * 1024;

function attMeta(a: Attach): string {
  if (a.kind === 'image') return 'Image · lue par OCR';
  if (a.kind === 'pdf') {
    const p = `${a.pages} page${a.pages > 1 ? 's' : ''}`;
    return a.ocr_pages > 0 ? `PDF · ${p} · ${a.ocr_pages} lue${a.ocr_pages > 1 ? 's' : ''} par OCR` : `PDF · ${p} · texte lu directement`;
  }
  return 'Fichier texte';
}

export default function AssistantPage() {
  const navigate = useNavigate();
  const { profile } = useProfile();
  const { t, lang, locale } = useI18n();
  const [models, setModels] = useState<Model[]>(FALLBACK_MODELS);
  const [minutesSaved] = useState(getMinutes);
  const [modelPref] = useState<string>(getModelPref);
  const [text, setText] = useState('');
  const [caret, setCaret] = useState(0);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [busy, setBusy] = useState(false);
  const [menuIdx, setMenuIdx] = useState(0);
  const [menuClosed, setMenuClosed] = useState(false);
  const [pending, setPending] = useState<Attach[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const [lightbox, setLightbox] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const idRef = useRef(1);
  const readyFiles = pending.filter(a => a.status === 'ready');
  const reading = pending.some(a => a.status === 'reading');
  const ready = (text.trim().length > 0 || readyFiles.length > 0) && !busy && !reading;
  const chatting = messages.length > 0;
  // three of the six examples of the profile, drawn again each time the home page opens (or the profile changes)
  const examples = useMemo(() => [...(lang === 'en' ? EXAMPLES_EN[profile.id] ?? profile.examples : profile.examples)].sort(() => Math.random() - 0.5).slice(0, 3), [profile.id, lang]);   // eslint-disable-line react-hooks/exhaustive-deps

  function fillExample(q: string) {
    setText(q);
    setCaret(q.length);
    setMenuClosed(true);
    requestAnimationFrame(() => { const el = areaRef.current; if (el) { el.focus(); el.setSelectionRange(q.length, q.length); grow(el); } });
  }

  useEffect(() => {
    if (!lightbox) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setLightbox(null); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [lightbox]);

  useEffect(() => {
    fetch('/api/assistant/models')
      .then(r => (r.ok ? r.json() : null))
      .then(d => { if (d?.models?.length) setModels(d.models); })
      .catch(() => {});
  }, []);

  // Model chosen by an @mention in the draft (the server is the authority; this only highlights the chip)
  const mentioned = (() => {
    const re = /(^|[^\w@])@([A-Za-z0-9_.-]+)/g;
    let m: RegExpExecArray | null;
    while ((m = re.exec(text)) !== null) {
      const a = m[2].toLowerCase().replace(/^[.-]+|[.-]+$/g, '');
      const hit = models.find(x => x.aliases.includes(a));
      if (hit) return hit;
    }
    return null;
  })();
  // Automatic mode by default: no manual model unless the draft has an @mention
  // « Gestionnaire paie »: no manual model choice; the server decides from the local sensitivity analysis
  const paieProfile = profile.section === 'paie';
  const preferred = paieProfile ? null : modelPref !== AUTO ? models.find(m => m.id === modelPref) ?? null : null;
  // Both profiles go through the routing layer, so the indicator says so (the model actually used is shown on each answer)
  const activeLabel = t('route.label');

  // @ autocomplete: the word being typed right before the caret
  const before = text.slice(0, caret);
  const mm = before.match(/(^|\s)@([A-Za-z0-9_.-]*)$/);
  const query = mm ? mm[2].toLowerCase() : '';
  const options = mm && !menuClosed && !paieProfile
    ? models.filter(m => m.aliases.some(a => a.startsWith(query)) || m.label.toLowerCase().includes(query))
    : [];

  function grow(el: HTMLTextAreaElement) {
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }

  function insertMention(model: Model) {
    const start = before.length - (query.length + 1);
    const next = `${text.slice(0, start)}@${model.mention} ${text.slice(caret)}`;
    const pos = start + model.mention.length + 2;
    setText(next);
    setCaret(pos);
    setMenuClosed(false);
    requestAnimationFrame(() => {
      const el = areaRef.current;
      if (el) { el.focus(); el.setSelectionRange(pos, pos); grow(el); }
    });
  }

  const stickToBottom = useCallback(() => {
    const nearBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 220;
    if (nearBottom) window.scrollTo({ top: document.documentElement.scrollHeight });
  }, []);

  function patchLast(patch: (m: Msg) => Msg) {
    setMessages(prev => prev.map((m, i) => (i === prev.length - 1 ? patch(m) : m)));
  }

  async function pickFiles(list: FileList | File[] | null) {
    if (!list) return;
    const files = Array.from(list);
    const room = MAX_FILES - pending.length;
    for (const file of files.slice(0, Math.max(room, 0))) {
      const key = idRef.current++;
      const view = file.type.startsWith('image/') ? URL.createObjectURL(file) : null;
      const base: Attach = { key, name: file.name, kind: 'text', pages: 1, ocr_pages: 0, preview: null, view, text: '', truncated: false, status: 'reading' };
      if (file.size > MAX_BYTES) {
        setPending(prev => [...prev, { ...base, status: 'error', error: 'Fichier trop volumineux (15 Mo max)' }]);
        continue;
      }
      setPending(prev => [...prev, base]);
      try {
        const fd = new FormData();
        fd.append('file', file);
        const r = await fetch('/api/assistant/attachments', { method: 'POST', body: fd });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Erreur ${r.status}`);
        setPending(prev => prev.map(a => a.key === key
          ? { ...a, kind: data.kind, pages: data.pages, ocr_pages: data.ocr_pages, preview: data.preview, text: data.text, truncated: data.truncated, status: 'ready' }
          : a));
      } catch (e) {
        setPending(prev => prev.map(a => a.key === key ? { ...a, status: 'error', error: e instanceof Error ? e.message : String(e) } : a));
      }
    }
  }

  async function send() {
    if (!ready) return;
    const files = readyFiles;
    const message = text.trim() || (files.length > 1 ? 'Analyse ces documents.' : 'Analyse ce document.');
    // every document of the conversation travels with the request, so follow-up questions still see them
    const convoDocs = [...messages.flatMap(m => m.attachments ?? []), ...files]
      .filter(a => a.status === 'ready')
      .map(a => ({ name: a.name, text: a.text }));
    const history = messages
      .filter(m => !m.error && m.content.trim())
      .map(m => ({ role: m.role, content: m.content }));
    setMessages(prev => [
      ...prev,
      { id: idRef.current++, role: 'user', content: message, attachments: files },
      { id: idRef.current++, role: 'assistant', content: '', streaming: true },
    ]);
    setText('');
    setCaret(0);
    setPending([]);
    if (areaRef.current) areaRef.current.style.height = 'auto';
    setBusy(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    requestAnimationFrame(() => window.scrollTo({ top: document.documentElement.scrollHeight }));

    // Local analysis (rules on the server, no model): what is detected in the question, for the « Aiguillage » card
    fetch('/api/assistant/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ profile: profile.id, message, history, attachments: convoDocs }), signal: ctrl.signal })
      .then(ar => (ar.ok ? ar.json() : null))
      .then((a: Analysis | null) => { if (a) patchLast(m => ({ ...m, analysis: a })); })
      .catch(() => { /* the card then relies on the route sent with the answer */ });

    try {
      const r = await fetch('/api/assistant/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: profile.id, message: !mentioned && preferred ? `@${preferred.mention} ${message}` : message, history, attachments: convoDocs }),
        signal: ctrl.signal,
      });
      if (!r.ok || !r.body) {
        const data = await r.json().catch(() => ({}));
        throw new Error(typeof data.detail === 'string' ? data.detail : `Erreur ${r.status}`);
      }
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut: number;
        while ((cut = buffer.indexOf('\n\n')) !== -1) {          // one SSE event per blank line
          const block = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          const data = block.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trim()).join('');
          if (!data) continue;                                   // keep-alive comment
          let ev: { type?: string; model?: string; kind?: 'local' | 'cloud'; route?: Route; text?: string; error?: string; done?: boolean };
          try { ev = JSON.parse(data); } catch { continue; }
          if (ev.type === 'meta') patchLast(m => ({ ...m, model: ev.model, kind: ev.kind, route: ev.route }));
          else if (ev.text) { patchLast(m => ({ ...m, content: m.content + ev.text })); stickToBottom(); }
          else if (ev.error) patchLast(m => ({ ...m, error: ev.error, streaming: false }));
          else if (ev.done) patchLast(m => ({ ...m, streaming: false }));
        }
      }
      patchLast(m => ({ ...m, streaming: false }));
    } catch (e) {
      if (ctrl.signal.aborted) patchLast(m => ({ ...m, streaming: false }));           // stopped by the user
      else patchLast(m => ({ ...m, streaming: false, error: e instanceof Error ? e.message : String(e) }));
    }
    abortRef.current = null;
    setBusy(false);
  }

  function stop() { abortRef.current?.abort(); }

  function reset() {
    abortRef.current?.abort();
    setMessages([]);
    setText('');
    setBusy(false);
  }

  const composer = (
    <div style={{ position: 'relative', width: '100%' }}>
      {options.length > 0 && (
        <div className="mention-menu" role="listbox" aria-label="Modèles">
          {options.map((m, i) => (
            <button
              key={m.id}
              type="button"
              role="option"
              aria-selected={i === menuIdx}
              className={`mention-opt${i === menuIdx ? ' is-on' : ''}`}
              onMouseDown={e => { e.preventDefault(); insertMention(m); }}
            >
              <span className="model-badge">{BADGE[m.id] ?? m.label[0]}</span>
              <span>
                <b>@{m.mention}</b> · {m.label}
                <br /><small>{m.vendor}{m.default ? ' · par défaut' : ''}</small>
              </span>
            </button>
          ))}
        </div>
      )}
      {pending.length > 0 && (
        <div className="att-row" aria-label="Pièces jointes">
          {pending.map(a => (
            <div key={a.key} className={`att-chip${a.status === 'error' ? ' is-error' : ''}`} title={a.error ?? a.name}>
              {a.preview || a.view
                ? <img className="att-thumb" src={a.preview ?? a.view ?? ''} alt="" />
                : <span className="att-thumb">{a.status === 'error' ? <IconAlertCircle size={18} stroke={1.5} /> : 'TXT'}</span>}
              <span style={{ minWidth: 0 }}>
                <span className="att-name" style={{ display: 'block' }}>{a.name}</span>
                <span style={{ display: 'block', fontSize: 11, fontWeight: 500, color: a.status === 'error' ? 'var(--st-bloquant-fg)' : 'var(--navy-500)' }}>
                  {a.status === 'reading' ? 'Lecture en cours…' : a.status === 'error' ? a.error : attMeta(a)}
                </span>
              </span>
              {a.status === 'reading'
                ? <IconLoader2 size={16} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite', color: 'var(--violet-600)', flex: '0 0 auto' }} />
                : (
                  <button type="button" className="att-x" aria-label={`Retirer ${a.name}`} onClick={() => setPending(prev => prev.filter(x => x.key !== a.key))}>
                    <IconX size={14} stroke={1.5} />
                  </button>
                )}
            </div>
          ))}
        </div>
      )}
      <input
        ref={fileRef}
        type="file"
        multiple
        accept="image/*,.pdf,.txt,.md,.csv,.json"
        style={{ display: 'none' }}
        onChange={e => { pickFiles(e.target.files); e.target.value = ''; }}
      />
      <div
        className={`prompt-card${dragOver ? ' is-drop' : ''}`}
        onDragOver={e => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={e => { e.preventDefault(); setDragOver(false); pickFiles(e.dataTransfer.files); }}
      >
        <button
          type="button"
          className="prompt-btn"
          aria-label={t('prompt.attach')}
          title={t('prompt.attachTip')}
          disabled={busy || pending.length >= MAX_FILES}
          onClick={() => fileRef.current?.click()}
        >
          <IconPaperclip size={20} stroke={1.5} />
        </button>
        <textarea
          ref={areaRef}
          rows={1}
          value={text}
          placeholder={pending.length > 0 ? t('prompt.ph.file') : chatting ? (paieProfile ? t('prompt.ph.chatPaie') : t('prompt.ph.chat')) : t('prompt.ph.empty')}
          aria-label={t('prompt.question')}
          onChange={e => { setText(e.target.value); setCaret(e.target.selectionStart); setMenuClosed(false); setMenuIdx(0); grow(e.target); }}
          onSelect={e => setCaret((e.target as HTMLTextAreaElement).selectionStart)}
          onKeyDown={e => {
            if (options.length > 0) {
              if (e.key === 'ArrowDown') { e.preventDefault(); setMenuIdx(i => (i + 1) % options.length); return; }
              if (e.key === 'ArrowUp') { e.preventDefault(); setMenuIdx(i => (i - 1 + options.length) % options.length); return; }
              if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); insertMention(options[Math.min(menuIdx, options.length - 1)]); return; }
              if (e.key === 'Escape') { e.preventDefault(); setMenuClosed(true); return; }
            }
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
          }}
        />
        {busy ? (
          <button type="button" className="prompt-btn is-send is-ready" aria-label={t('prompt.stop')} onClick={stop}>
            <IconPlayerStopFilled size={18} />
          </button>
        ) : (
          <button type="button" className={`prompt-btn is-send${ready ? ' is-ready' : ''}`} disabled={!ready} aria-label={t('prompt.send')} onClick={send}>
            <IconArrowUp size={20} stroke={1.5} />
          </button>
        )}
      </div>

      <p className="route-note" title={paieProfile ? t('route.tip.paie') : `${t('route.tip.base')}${mentioned ? t('route.tip.wished', { model: mentioned.label }) : preferred ? t('route.tip.wishedSettings', { model: preferred.label }) : ''}`}>
        <IconLock size={14} stroke={1.5} aria-hidden="true" />
        {activeLabel}
      </p>
    </div>
  );

  // ── Landing: logo, title, prompt, models, app tiles ───────────────────────
  if (!chatting) {
    return (
      <div className="assistant-wrap">
        <h1 className="rise">{t('home.hello', { name: profile.first })}<strong>{t('home.do')}</strong></h1>

        <div className="rise" style={{ ['--d' as string]: '.06s' }}>
          <StatsStrip key={profile.id} tasks={tasksThisMonth(profile.section)} hours={hoursSavedThisMonth(profile.section, minutesSaved)} docs={DOCS_ANALYZED[profile.section]} />
        </div>

        <div className="rise" style={{ width: '100%', maxWidth: 760, ['--d' as string]: '.12s' }}>
          {composer}
          <ul className="examples" aria-label={t('examples.aria')}>
            {examples.map(q => <li key={q}><button type="button" onClick={() => fillExample(q)}>{q}</button></li>)}
          </ul>
        </div>

        <section className="tools rise" aria-label={t('tools.title')} style={{ ['--d' as string]: '.26s' }}>
          <h2 className="tools-title">{t('tools.title')}</h2>
          <div className="tools-row" style={{ ['--cols' as string]: SECTIONS[profile.section].length }}>
            {SECTIONS[profile.section].map(({ key, to, icon: Icon }) => (
              <button key={to} type="button" className="tool-card" onClick={() => navigate(to)}>
                <span className="tool-icon"><Icon size={20} stroke={1.5} aria-hidden="true" /></span>
                <span className="tool-name">{t(`nav.${key}`)}</span>
                <span className="tool-desc">{t(`sec.${key}`)}</span>
              </button>
            ))}
          </div>
        </section>
        <section className="resume rise" aria-label={t('resume.title')} style={{ ['--d' as string]: '.38s' }}>
          <h2 className="resume-title">{t('resume.title')}</h2>
          <ul className="resume-list">
            {RECENT_TASKS[profile.section].map((rt, i) => ({ ...rt, i })).sort((a, b) => a.daysAgo - b.daysAgo).slice(0, 3).map(rt => (
              <li key={rt.name}>
                <button type="button" className="resume-item" onClick={() => navigate(rt.to)}>
                  <IconHistory size={18} stroke={1.5} aria-hidden="true" />
                  <span className="resume-name">{t(`recent.${profile.section}.${rt.i}`)}</span>
                  <span className="resume-date">{formatTaskDate(rt.daysAgo, locale, t)}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
        {lightbox && <div className="lightbox" role="dialog" aria-label="Aperçu" onClick={() => setLightbox(null)}><img src={lightbox} alt="Aperçu" /></div>}
      </div>
    );
  }

  // ── Conversation ──────────────────────────────────────────────────────────
  return (
    <div className="chat-wrap">
      <div className="chat-head">
        <div className="assistant-logo" style={{ margin: 0 }}>
          <img src="/hr-path-logo-dark.svg" alt="HR Path" style={{ height: 36 }} />
          <span className="app-brand-pill" style={{ fontSize: 12 }}>AI</span>
        </div>
        <button type="button" className="btn-secondary" style={{ minHeight: 40 }} onClick={reset}>
          <IconPlus size={18} stroke={1.5} />
          {t('chat.new')}
        </button>
      </div>

      <div className="chat-thread" aria-live="polite">
        {messages.map(m =>
          m.role === 'user' ? (
            <div key={m.id} style={{ alignSelf: 'flex-end', maxWidth: '85%', display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
              {(m.attachments ?? []).map(a => (
                <div key={a.key} className="att-card">
                  {a.preview || a.view
                    ? <button type="button" className="att-thumb" aria-label={`Agrandir ${a.name}`} onClick={() => setLightbox(a.view ?? a.preview)}><img src={a.preview ?? a.view ?? ''} alt={a.name} style={{ width: '100%', height: '100%', objectFit: 'cover', borderRadius: 8 }} /></button>
                    : <span className="att-thumb">TXT</span>}
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="att-name" style={{ fontSize: 14, fontWeight: 700, color: 'var(--navy-900)' }}>{a.name}</div>
                    <div style={{ fontSize: 12, color: 'var(--navy-500)' }}>{attMeta(a)}{a.truncated ? ' · texte tronqué' : ''}</div>
                    <details>
                      <summary>Texte lu</summary>
                      <pre>{a.text || '[aucun texte lu]'}</pre>
                    </details>
                  </div>
                </div>
              ))}
              <div className="chat-user" style={{ maxWidth: '100%' }}>{m.content}</div>
            </div>
          ) : (
            <div key={m.id} className="chat-assistant">
              <span className="chat-model">{m.model ?? activeLabel}</span>
              {(m.analysis || m.route) && (
                <RoutingCard question={messages.find(x => x.id < m.id && x.role === 'user' && x.id === m.id - 1)?.content ?? ''} analysis={m.analysis ?? null}
                  route={m.route ? { level: m.route.level, labels: m.route.labels, model: m.route.model, internal: m.route.internal, reason: m.route.reason, imposed: m.route.imposed } : null}
                  finished={!m.streaming && !!m.content} />
              )}
              {m.content ? (
                <div className="md" style={{ fontSize: 16, lineHeight: 1.6, color: 'var(--navy-900)' }}>
                  {renderMarkdown(m.content)}
                  {m.streaming && <span className="stream-caret" aria-hidden="true" />}
                </div>
              ) : m.streaming ? (
                <LiveSteps title={t('chat.writing')} steps={[
                  { id: 'redaction', label: `${t('chat.drafting')}${m.model ? ` · ${m.model}` : ''}`, state: 'active' },
                ]} />
              ) : null}
              {m.kind && !m.streaming && m.content && (
                <span className={`model-trust is-${m.kind}`} title={`Modèle utilisé : ${m.model}`}>
                  {m.kind === 'local' ? <IconShieldLock size={14} stroke={1.5} aria-hidden="true" /> : <IconCloud size={14} stroke={1.5} aria-hidden="true" />}
                  {m.kind === 'local' ? t('chat.local') : t('chat.cloud')}
                </span>
              )}
              {m.error && <p style={{ color: 'var(--st-bloquant-fg)', fontWeight: 600, fontSize: 14, marginTop: m.content ? 10 : 0 }}>{m.error}</p>}
            </div>
          ),
        )}
      </div>

      <div className="chat-composer">
        {composer}
      </div>
      {lightbox && <div className="lightbox" role="dialog" aria-label="Aperçu" onClick={() => setLightbox(null)}><img src={lightbox} alt="Aperçu" /></div>}
    </div>
  );
}
