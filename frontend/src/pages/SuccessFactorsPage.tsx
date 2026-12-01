import { useCallback, useEffect, useRef, useState } from 'react';
import { IconAlertCircle, IconArrowUp, IconLoader2, IconPlayerStopFilled, IconPlus, IconSearch } from '@tabler/icons-react';
import { renderMarkdown } from '../lib/markdown';
import { useI18n } from '../lib/i18n';

const SUGGESTIONS = ['sf.sg.0', 'sf.sg.1', 'sf.sg.2', 'sf.sg.3'];

type Msg = { id: number; role: 'user' | 'assistant'; content: string; error?: string; streaming?: boolean };

export default function SuccessFactorsPage() {
  const { t } = useI18n();
  const [text, setText] = useState('');
  const [messages, setMessages] = useState<Msg[]>([]);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const idRef = useRef(1);
  const chatting = messages.length > 0;
  const ready = text.trim().length > 0 && !busy;
  const last = messages[messages.length - 1];
  const waiting = busy && last?.role === 'assistant' && !last.content;

  // The knowledge base search can take a few seconds before the first word: show that it is working.
  useEffect(() => {
    if (!waiting) { setElapsed(0); return; }
    const timer = setInterval(() => setElapsed(e => e + 1), 1000);
    return () => clearInterval(timer);
  }, [waiting]);

  function grow(el: HTMLTextAreaElement) {
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }

  const stickToBottom = useCallback(() => {
    if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 220) {
      window.scrollTo({ top: document.documentElement.scrollHeight });
    }
  }, []);

  function patchLast(patch: (m: Msg) => Msg) {
    setMessages(prev => prev.map((m, i) => (i === prev.length - 1 ? patch(m) : m)));
  }

  async function send(question?: string) {
    const message = (question ?? text).trim();
    if (!message || busy) return;
    const history = messages.filter(m => !m.error && m.content.trim()).map(m => ({ role: m.role, content: m.content }));
    setMessages(prev => [
      ...prev,
      { id: idRef.current++, role: 'user', content: message },
      { id: idRef.current++, role: 'assistant', content: '', streaming: true },
    ]);
    setText('');
    if (areaRef.current) areaRef.current.style.height = 'auto';
    setBusy(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    requestAnimationFrame(() => window.scrollTo({ top: document.documentElement.scrollHeight }));

    try {
      const r = await fetch('/api/successfactors/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, history }),
        signal: ctrl.signal,
      });
      if (!r.ok || !r.body) {
        const data = await r.json().catch(() => ({}));
        throw new Error(typeof data.detail === 'string' ? data.detail : t('sf.error', { status: r.status }));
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
          let ev: { text?: string; error?: string; done?: boolean };
          try { ev = JSON.parse(data); } catch { continue; }
          if (ev.text) { patchLast(m => ({ ...m, content: m.content + ev.text })); stickToBottom(); }
          else if (ev.error) patchLast(m => ({ ...m, error: ev.error, streaming: false }));
          else if (ev.done) patchLast(m => ({ ...m, streaming: false }));
        }
      }
      patchLast(m => ({ ...m, streaming: false }));
    } catch (e) {
      if (ctrl.signal.aborted) patchLast(m => ({ ...m, streaming: false }));              // stopped by the user
      else patchLast(m => ({ ...m, streaming: false, error: e instanceof Error ? e.message : t('sf.interrupted') }));
    }
    abortRef.current = null;
    setBusy(false);
  }

  function reset() {
    abortRef.current?.abort();
    setMessages([]);
    setText('');
    setBusy(false);
  }

  const composer = (
    <div className="prompt-card">
      <textarea
        ref={areaRef}
        rows={1}
        value={text}
        placeholder={t('sf.ph')}
        aria-label={t('sf.ask')}
        onChange={e => { setText(e.target.value); grow(e.target); }}
        onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }}
        style={{ paddingLeft: 12 }}
      />
      {busy ? (
        <button type="button" className="prompt-btn is-send is-ready" aria-label={t('prompt.stop')} onClick={() => abortRef.current?.abort()}>
          <IconPlayerStopFilled size={18} />
        </button>
      ) : (
        <button type="button" className={`prompt-btn is-send${ready ? ' is-ready' : ''}`} disabled={!ready} aria-label={t('prompt.send')} onClick={() => send()}>
          <IconArrowUp size={20} stroke={1.5} />
        </button>
      )}
    </div>
  );

  return (
    <div className="chat-wrap" style={{ minHeight: 'calc(100vh - 64px)' }}>
      <div className="chat-head" style={{ marginBottom: chatting ? 16 : 16, justifyContent: chatting ? 'space-between' : 'center' }}>
        <img src="/sap-successfactors-logo.png" alt="SAP SuccessFactors" style={{ height: chatting ? 40 : 56, width: 'auto' }} />
        {chatting && (
          <button type="button" className="btn-secondary" style={{ minHeight: 40 }} onClick={reset}>
            <IconPlus size={18} stroke={1.5} />
            {t('chat.new')}
          </button>
        )}
      </div>

      {!chatting && (
        <div style={{ textAlign: 'center', marginBottom: 28 }}>
          <span className="hrp-surtitre" style={{ marginBottom: 8 }}>{t('sf.eyebrow')}</span>
          <h1 className="sr-only">SAP SuccessFactors</h1>
          <p style={{ color: 'var(--navy-500)', fontSize: 16, maxWidth: 560, margin: '4px auto 0' }}>
            {t('sf.lead')}
          </p>
        </div>
      )}

      {chatting && (
        <div className="chat-thread" aria-live="polite">
          {messages.map(m =>
            m.role === 'user' ? (
              <div key={m.id} className="chat-user">{m.content}</div>
            ) : (
              <div key={m.id} className="chat-assistant">
                <span className="chat-model">SAP SuccessFactors</span>
                {m.content ? (
                  <div className="md" style={{ fontSize: 16, lineHeight: 1.6, color: 'var(--navy-900)' }}>
                    {renderMarkdown(m.content)}
                    {m.streaming && <span className="stream-caret" aria-hidden="true" />}
                  </div>
                ) : m.streaming ? (
                  <p style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--navy-500)', fontSize: 15 }}>
                    <IconLoader2 size={16} stroke={1.5} style={{ animation: 'spin 0.7s linear infinite', color: 'var(--violet-600)' }} />
                    {t('sf.searching')}{elapsed >= 5 ? ` (${elapsed} s)` : ''}
                  </p>
                ) : null}
                {m.error && (
                  <p style={{ display: 'flex', alignItems: 'flex-start', gap: 8, color: 'var(--st-bloquant-fg)', fontWeight: 600, fontSize: 14, marginTop: m.content ? 10 : 0 }}>
                    <IconAlertCircle size={18} stroke={1.5} style={{ flex: '0 0 auto' }} />
                    {m.error}
                  </p>
                )}
              </div>
            ),
          )}
        </div>
      )}

      <div className={chatting ? 'chat-composer' : undefined}>
        {composer}
        {!chatting && (
          <div style={{ marginTop: 20 }}>
            <p style={{ fontSize: 12, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--navy-500)', textAlign: 'center', marginBottom: 10 }}>
              {t('sf.examples')}
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
              {SUGGESTIONS.map(k => (
                <button
                  key={k}
                  type="button"
                  className="app-tile is-link"
                  style={{ minHeight: 72, flexDirection: 'row', gap: 10, textAlign: 'left', padding: '12px 14px', fontWeight: 600 }}
                  onClick={() => send(t(k))}
                >
                  <IconSearch size={18} stroke={1.5} style={{ color: 'var(--violet-600)', flex: '0 0 auto' }} />
                  {t(k)}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
