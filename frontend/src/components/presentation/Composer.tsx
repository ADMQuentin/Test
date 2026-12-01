import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { useI18n } from '../../lib/i18n';
import { IconCheck, IconFileText, IconFileTypeDocx, IconFileTypePdf, IconPaperclip, IconSparkles, IconX } from '@tabler/icons-react';

export const MAX_FILE = 10 * 1024 * 1024;
const ACCEPT = '.docx,.pdf,.md,.markdown,.txt';
const LINE = 24;            // px, line height of the field
const MIN_LINES = 3;
const MAX_LINES = 10;

const SUGGESTIONS = [0, 1, 2, 3];
const EXAMPLES = [0, 1, 2];
const TEMPLATES = [{ id: 'hrpath', name: 'HR Path' }];

export function formatSize(n: number, en = false): string {
  if (n < 1024) return `${n} ${en ? 'B' : 'o'}`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} ${en ? 'KB' : 'Ko'}`;
  const v = (n / 1024 / 1024).toFixed(1);
  return `${en ? v : v.replace('.', ',')} ${en ? 'MB' : 'Mo'}`;
}

/** Long names are cut in the middle so the extension stays visible. */
export function midTruncate(name: string, max = 30): string {
  if (name.length <= max) return name;
  const dot = name.lastIndexOf('.');
  const ext = dot > 0 ? name.slice(dot) : '';
  const base = dot > 0 ? name.slice(0, dot) : name;
  const keep = Math.max(max - ext.length - 1, 6);
  const head = Math.ceil(keep * 0.6);
  return `${base.slice(0, head)}…${base.slice(base.length - (keep - head))}${ext}`;
}

function FileIcon({ name }: { name: string }) {
  if (/\.pdf$/i.test(name)) return <IconFileTypePdf size={18} stroke={1.5} aria-hidden="true" />;
  if (/\.docx$/i.test(name)) return <IconFileTypeDocx size={18} stroke={1.5} aria-hidden="true" />;
  return <IconFileText size={18} stroke={1.5} aria-hidden="true" />;
}

type Props = {
  prompt: string; files: File[]; template: string; busy: boolean;
  onPrompt: (v: string) => void; onFiles: (f: File[]) => void; onTemplate: (id: string) => void; onSubmit: () => void;
};

export default function Composer({ prompt, files, template, busy, onPrompt, onFiles, onTemplate, onSubmit }: Props) {
  const { t, lang, locale } = useI18n();
  const id = useId();
  const area = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const depth = useRef(0);
  const [over, setOver] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
  const shortcut = t(isMac ? 'pc.key.mac' : 'pc.key.win');

  // the field grows with what is typed: 3 lines at least, 10 at most, then it scrolls
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = 'auto';
    const h = Math.min(Math.max(el.scrollHeight, MIN_LINES * LINE + 8), MAX_LINES * LINE + 8);
    el.style.height = `${h}px`;
    el.style.overflowY = el.scrollHeight > MAX_LINES * LINE + 8 ? 'auto' : 'hidden';
  }, [prompt]);

  const ready = (files.length > 0 || prompt.trim().length >= 10) && !busy;

  function add(list: FileList | File[]) {
    setFileError(null);
    const next = [...files];
    const problems: string[] = [];
    for (const f of Array.from(list)) {
      if (!/\.(docx|pdf|md|markdown|txt)$/i.test(f.name)) { problems.push(t('pc.err.format', { name: midTruncate(f.name, 24) })); continue; }
      if (f.size > MAX_FILE) { problems.push(t('pc.err.size', { name: midTruncate(f.name, 24) })); continue; }
      if (next.some(x => x.name === f.name && x.size === f.size)) continue;
      if (next.length >= 8) { problems.push(t('pc.err.max')); break; }
      next.push(f);
    }
    if (next.length !== files.length) onFiles(next);
    if (problems.length) setFileError(problems.join(' · '));
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (ready) onSubmit(); }
  }

  const empty = prompt.trim() === '' && files.length === 0;

  return (
    <div
      className={`pc-zone${over ? ' is-over' : ''}`}
      onDragEnter={e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); depth.current++; setOver(true); } }}
      onDragOver={e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); }}
      onDragLeave={() => { depth.current = Math.max(0, depth.current - 1); if (depth.current === 0) setOver(false); }}
      onDrop={e => { e.preventDefault(); depth.current = 0; setOver(false); if (e.dataTransfer.files?.length) add(e.dataTransfer.files); }}
    >
      <h1 className="pc-title">{t('pc.title')}</h1>

      <div className="pc-suggest" role="group" aria-label={t('pc.types')}>
        {SUGGESTIONS.map(i => (
          <button key={i} type="button" className="pc-chip" onClick={() => { onPrompt(t(`pc.sgp.${i}`)); area.current?.focus(); }}>{t(`pc.sg.${i}`)}</button>
        ))}
      </div>

      <div className="pc-field">
        <label htmlFor={`${id}-prompt`} className="sr-only">{t('pc.label')}</label>
        <textarea
          id={`${id}-prompt`} ref={area} className="pc-textarea" rows={MIN_LINES} value={prompt} onKeyDown={onKey}
          onChange={e => onPrompt(e.target.value)} aria-keyshortcuts="Control+Enter Meta+Enter"
          placeholder={t('pc.ph')}
        />
        <div className="pc-foot">
          <input ref={picker} type="file" multiple accept={ACCEPT} hidden onChange={e => { if (e.target.files?.length) add(e.target.files); e.target.value = ''; }} />
          <button type="button" className="pc-attach" onClick={() => picker.current?.click()}>
            <IconPaperclip size={18} stroke={1.5} aria-hidden="true" />{t('pc.attach')}
          </button>
          <div className="pc-templates" role="radiogroup" aria-label={t('pc.tpl')}>
            {TEMPLATES.map(tp => (
              <button key={tp.id} type="button" role="radio" aria-checked={template === tp.id} className={`pc-tpl${template === tp.id ? ' is-on' : ''}`} onClick={() => onTemplate(tp.id)}>
                {template === tp.id && <IconCheck size={14} stroke={2} aria-hidden="true" />}{tp.name}
              </button>
            ))}
          </div>
          <span className="pc-count" aria-label={t('pc.chars', { n: prompt.length })}>{prompt.length > 0 ? t('pc.charsShort', { n: prompt.length.toLocaleString(locale) }) : ''}</span>
          <button type="button" className="btn-gradient pc-go" disabled={!ready} onClick={onSubmit} title={t('pc.prepare.tip', { key: shortcut })} aria-label={t('pc.prepare.aria', { key: shortcut })}>
            <IconSparkles size={18} stroke={1.5} aria-hidden="true" />{t('pc.prepare')}
          </button>
        </div>
      </div>

      {files.length > 0 && (
        <ul className="pc-files" aria-label={t('pc.files')}>
          {files.map(f => (
            <li key={`${f.name}-${f.size}`} className="pc-file">
              <FileIcon name={f.name} />
              <span className="pc-file-name" title={f.name}>{midTruncate(f.name)}</span>
              <small>{formatSize(f.size, lang === 'en')}</small>
              <button type="button" onClick={() => onFiles(files.filter(x => x !== f))} aria-label={t('file.remove', { name: f.name })}><IconX size={14} stroke={2} aria-hidden="true" /></button>
            </li>
          ))}
        </ul>
      )}
      {fileError && <p className="pc-error" role="alert">{fileError}</p>}

      {empty && (
        <div className="pc-examples">
          <p>{t('pc.examples')}</p>
          <ul>
            {EXAMPLES.map(i => (
              <li key={i}><button type="button" onClick={() => { onPrompt(t(`pc.ex.${i}`)); area.current?.focus(); }}>{t(`pc.ex.${i}`)}</button></li>
            ))}
          </ul>
        </div>
      )}
      {over && <div className="pc-drop" aria-hidden="true"><IconPaperclip size={28} stroke={1.5} />{t('pc.drop')}</div>}
    </div>
  );
}
