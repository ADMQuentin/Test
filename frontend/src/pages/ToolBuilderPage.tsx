import { useEffect, useRef, useState } from 'react';
import FeatureIntro, { useIntro } from '../components/FeatureIntro';
import { useI18n } from '../lib/i18n';
import { SkeletonList } from '../components/Skeleton';
import LiveSteps from '../components/LiveSteps';
import { jsonInit, useLiveRun } from '../lib/useLiveRun';
import { IconAlertTriangle, IconCloud, IconCode, IconDownload, IconFileSpreadsheet, IconPlayerPlay, IconRefresh, IconSparkles, IconTool } from '@tabler/icons-react';

const SUGGESTIONS = ['tb.sg.0', 'tb.sg.1', 'tb.sg.2'];

type Tool = { id: string; name: string; html: string; updated_at?: string; description?: string; columns?: string };
type Mine = { id: string; name: string; created_at: string; updated_at: string };

function fmtDate(iso: string, locale: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(locale, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function ToolBuilderPageInner() {
  const { t, locale } = useI18n();
  const [description, setDescription] = useState('');
  const [columns, setColumns] = useState('');
  const [tool, setTool] = useState<Tool | null>(null);
  const [modification, setModification] = useState('');
  const live = useLiveRun();
  const [busy, setBusy] = useState<'generate' | 'modify' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showCode, setShowCode] = useState(false);
  const [mine, setMine] = useState<Mine[] | null>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const previewRef = useRef<HTMLDivElement>(null);

  const loadMine = () => fetch('/api/tools').then(r => (r.ok ? r.json() : { items: [] })).then(d => setMine(d.items)).catch(() => setMine([]));
  useEffect(() => { loadMine(); }, []);

  async function generate(modify: boolean) {
    setBusy(modify ? 'modify' : 'generate'); setError(null);
    const payload = modify && tool ? { description: description || tool.description || 'contrôle', columns, tool_id: tool.id, modification } : { description, columns };
    let created: Tool | null = null;
    const err = await live.run('/api/tools/generate-stream', jsonInit(payload), ev => {
      if (ev.type === 'result') created = ev.result as Tool;
    }, t('tb.err'));
    setBusy(null);
    if (err || !created) { setError(err ?? t('tb.err')); return; }
    setTool({ ...(created as Tool), description, columns }); setShowCode(false);
    if (modify) setModification('');
    loadMine();
    setTimeout(() => previewRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
  }

  async function testTool() {
    try {
      const [a, b] = await Promise.all(['source', 'cible'].map(w => fetch(`/api/tools/sample/${w}.csv`).then(r => r.text())));
      frame.current?.contentWindow?.postMessage({ type: 'hr-load-samples', files: [{ name: 'export-source-exemple.csv', text: a }, { name: 'export-cible-exemple.csv', text: b }] }, '*');
    } catch { setError(t('tb.sampleErr')); }
  }

  async function reopen(id: string) {
    setError(null);
    try {
      const r = await fetch(`/api/tools/${id}`);
      if (!r.ok) throw new Error(t('tb.notFound'));
      const opened = (await r.json()) as Tool;
      setTool(opened); setShowCode(false); setDescription(opened.description ?? ''); setColumns(opened.columns ?? '');
      setTimeout(() => previewRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
    } catch (e) { setError(e instanceof Error ? e.message : t('tb.notFound')); }
  }

  const canGenerate = description.trim().length >= 8 && busy === null;

  return (
    <div style={{ paddingBottom: 60, maxWidth: 980 }}>
      <div className="screen-title">
        <span className="hrp-surtitre">{t('eyebrow.conseil')}</span>
        <h1>{t('tb.h1.a')}<strong>{t('tb.h1.b')}</strong></h1>
        <p style={{ color: 'var(--navy-500)', marginTop: 8 }}>
          {t('tb.lead')}
        </p>
      </div>

      <div className="pay-slot" style={{ marginBottom: 16 }}>
        <label className="pay-slot-label" htmlFor="tb-desc">{t('tb.desc')}</label>
        <textarea id="tb-desc" className="pay-textarea" rows={3} maxLength={2000} value={description} onChange={e => setDescription(e.target.value)}
          placeholder={t('tb.desc.ph')} />
        <label className="pay-slot-label" htmlFor="tb-cols">{t('tb.cols')} <small>{t('rec.optional')}</small></label>
        <textarea id="tb-cols" className="pay-textarea" rows={2} maxLength={2000} value={columns} onChange={e => setColumns(e.target.value)}
          placeholder={t('tb.cols.ph')} />
        <div className="model-chips" style={{ justifyContent: 'flex-start', marginTop: 0 }}>
          <span className="model-chip is-on auto-mode">
            <IconCloud size={16} stroke={1.5} aria-hidden="true" />
            {t('tb.note')}
          </span>
        </div>
      </div>

      <div className="suggest-list" role="list" aria-label={t('tb.suggestions')} style={{ marginTop: 0, marginBottom: 16 }}>
        {SUGGESTIONS.map(k => (
          <button key={k} type="button" role="listitem" className="suggest-chip" onClick={() => setDescription(t(k))}>
            <IconSparkles size={16} stroke={1.5} aria-hidden="true" /><span>{t(k)}</span>
          </button>
        ))}
      </div>

      <div className="pay-actions">
        <button className="btn-gradient" disabled={!canGenerate} onClick={() => generate(false)}>
          <IconTool size={18} stroke={1.5} />
          {t('tb.generate')}
        </button>
      </div>
      {live.steps && <LiveSteps steps={live.steps} title={t('tb.steps')} />}
      {error && <p className="pay-status is-error" role="alert"><IconAlertTriangle size={18} />{error}</p>}

      {tool && (
        <section ref={previewRef} className="pay-emp" style={{ marginBottom: 24 }} aria-label={t('tb.preview')}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <b style={{ flex: 1, minWidth: 200, color: 'var(--navy-900)', fontSize: 16 }}>{tool.name}</b>
            <button type="button" className="suggest-chip" style={{ width: 'auto' }} onClick={testTool}><IconPlayerPlay size={16} stroke={1.5} />{t('tb.test')}</button>
            <a className="suggest-chip" style={{ width: 'auto', textDecoration: 'none' }} href={`/api/tools/${tool.id}/download`}><IconDownload size={16} stroke={1.5} />{t('tb.download')}</a>
            <button type="button" className="suggest-chip" style={{ width: 'auto' }} onClick={() => setShowCode(v => !v)} aria-pressed={showCode}><IconCode size={16} stroke={1.5} />{t('tb.code')}</button>
          </div>
          <iframe ref={frame} title={t('tb.preview')} sandbox="allow-scripts allow-downloads allow-modals" srcDoc={tool.html} className="tool-frame" />
          {showCode && <pre className="tool-code">{tool.html}</pre>}

          <div>
            <label className="pay-slot-label" htmlFor="tb-mod">{t('tb.modify')}</label>
            <div style={{ display: 'flex', gap: 10, marginTop: 6, flexWrap: 'wrap' }}>
              <input id="tb-mod" className="pay-period-input" style={{ flex: 1, minWidth: 240 }} value={modification} maxLength={1000} onChange={e => setModification(e.target.value)}
                placeholder={t('tb.modify.ph')}
                onKeyDown={e => { if (e.key === 'Enter' && modification.trim().length >= 3 && !busy) generate(true); }} />
              <button className="btn-gradient" disabled={modification.trim().length < 3 || busy !== null} onClick={() => generate(true)}>
                <IconRefresh size={18} stroke={1.5} />
                {t('tb.regenerate')}
              </button>
            </div>
          </div>

          <div>
            <b style={{ fontSize: 13, color: 'var(--navy-900)' }}>{t('tb.samples')}</b>
            <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
              <a className="pay-link" href="/api/tools/sample/source.csv"><IconFileSpreadsheet size={16} stroke={1.5} />{t('tb.source')}</a>
              <a className="pay-link" href="/api/tools/sample/cible.csv"><IconFileSpreadsheet size={16} stroke={1.5} />{t('tb.target')}</a>
            </div>
          </div>
        </section>
      )}

      <section aria-label={t('tb.mine')} style={{ marginTop: 32 }}>
        <h2 className="resume-title" style={{ fontSize: 16 }}>{t('tb.mine')}</h2>
        {mine === null ? <SkeletonList rows={2} label={t('tb.mine.loading')} /> : mine.length === 0 ? (
          <div className="pay-empty" style={{ background: 'var(--violet-50)' }}>
            <IconTool size={24} stroke={1.5} style={{ color: 'var(--violet-600)' }} />
            <p style={{ fontWeight: 500 }}>{t('tb.mine.empty')}</p>
          </div>
        ) : (
          <ul className="resume-list">
            {mine.map(m => (
              <li key={m.id} className="resume-item" style={{ cursor: 'default' }}>
                <IconTool size={18} stroke={1.5} aria-hidden="true" />
                <span className="resume-name">{m.name}</span>
                <span className="resume-date">{fmtDate(m.updated_at, locale)}</span>
                <button type="button" className="suggest-chip" style={{ width: 'auto' }} onClick={() => reopen(m.id)}>{t('tb.reopen')}</button>
                <a className="suggest-chip" style={{ width: 'auto', textDecoration: 'none' }} href={`/api/tools/${m.id}/download`} aria-label={t('tb.dl.aria', { name: m.name })}><IconDownload size={16} stroke={1.5} aria-hidden="true" />{t('tb.download')}</a>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

export default function ToolBuilderPage() {
  const { t } = useI18n();
  const [intro, dismissIntro] = useIntro('outils');
  if (intro) return <FeatureIntro icon={IconTool} title={t('uc.outils')} sentence={t('tb.intro')} onStart={dismissIntro} />;
  return <ToolBuilderPageInner />;
}
