import { Fragment } from 'react';
import type { ReactNode } from 'react';

// ── Safe Markdown renderer ─────────────────────────────────────────────────
// Everything is built as React elements: raw HTML in an answer is shown as text, never executed.

const BR = /<br\s*\/?>/gi;
const BULLET = /^\s*(?:[·•▪‣–—*-])\s+/;

// A table cell: literal <br> become real line breaks, and lines starting with · • — – - become a clean list.
function renderCell(text: string, key: string): ReactNode {
  const lines = text.split(BR).map(l => l.trim()).filter(Boolean);
  if (lines.length === 0) return null;
  if (lines.length === 1 && !BULLET.test(lines[0])) return renderInline(lines[0], key);
  const out: ReactNode[] = [];
  let items: string[] = [];
  const flush = () => {
    if (items.length) { const k = `${key}-u${out.length}`; out.push(<ul key={k} className="md-cell-list">{items.map((it, i) => <li key={i}>{renderInline(it, `${k}-${i}`)}</li>)}</ul>); items = []; }
  };
  lines.forEach((l, i) => {
    if (BULLET.test(l)) items.push(l.replace(BULLET, ''));
    else { flush(); out.push(<div key={`${key}-p${i}`}>{renderInline(l, `${key}-p${i}`)}</div>); }
  });
  flush();
  return out;
}

export function renderInline(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\)|\*[^*\n]+\*|_[^_\n]+_)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    const k = `${key}-${i++}`;
    if (tok.startsWith('`')) out.push(<code key={k}>{tok.slice(1, -1)}</code>);
    else if (tok.startsWith('**') || tok.startsWith('__')) out.push(<strong key={k}>{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith('[')) {
      const mm = tok.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
      out.push(mm ? <a key={k} href={mm[2]} target="_blank" rel="noopener noreferrer">{mm[1]}</a> : tok);
    } else out.push(<em key={k}>{tok.slice(1, -1)}</em>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function renderMarkdown(src: string): ReactNode[] {
  const blocks: ReactNode[] = [];
  const lines = src.replace(/\r\n/g, '\n').split('\n');
  let n = 0;
  let para: string[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let quote: string[] = [];
  let code: string[] | null = null;
  let table: string[][] | null = null;

  const flushPara = () => {
    if (!para.length) return;
    const key = `p${n++}`;
    blocks.push(
      <p key={key}>
        {para.map((l, i) => (
          <Fragment key={i}>{i > 0 && <br />}{renderInline(l, `${key}-${i}`)}</Fragment>
        ))}
      </p>,
    );
    para = [];
  };
  const flushList = () => {
    if (!list) return;
    const key = `l${n++}`;
    const items = list.items.map((it, i) => <li key={i}>{renderInline(it, `${key}-${i}`)}</li>);
    blocks.push(list.ordered ? <ol key={key}>{items}</ol> : <ul key={key}>{items}</ul>);
    list = null;
  };
  const flushQuote = () => {
    if (!quote.length) return;
    const key = `q${n++}`;
    blocks.push(<blockquote key={key}>{renderInline(quote.join(' '), key)}</blockquote>);
    quote = [];
  };
  const flushTable = () => {
    if (!table) return;
    const key = `t${n++}`;
    const [head, ...body] = table;
    blocks.push(
      <div key={key} className="md-table-wrap"><table>
        <thead><tr>{head.map((c, i) => <th key={i}>{renderCell(c, `${key}h${i}`)}</th>)}</tr></thead>
        <tbody>
          {body.map((r, ri) => (
            <tr key={ri}>{r.map((c, ci) => <td key={ci}>{renderCell(c, `${key}-${ri}-${ci}`)}</td>)}</tr>
          ))}
        </tbody>
      </table></div>,
    );
    table = null;
  };
  const flushAll = () => { flushPara(); flushList(); flushQuote(); flushTable(); };

  for (const raw of lines) {
    const line = raw.trimEnd();

    if (code !== null) {                         // inside a fenced code block
      if (line.trim().startsWith('```')) {
        blocks.push(<pre key={`c${n++}`}><code>{code.join('\n')}</code></pre>);
        code = null;
      } else code.push(raw);
      continue;
    }
    if (line.trim().startsWith('```')) { flushAll(); code = []; continue; }

    if (/^\s*\|.*\|\s*$/.test(line)) {           // table row
      flushPara(); flushList(); flushQuote();
      const cells = line.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
      if (cells.every(c => /^:?-{2,}:?$/.test(c))) continue;   // separator row
      if (!table) table = [];
      table.push(cells);
      continue;
    }
    flushTable();

    if (line.trim() === '') { flushPara(); flushList(); flushQuote(); continue; }
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { flushAll(); blocks.push(<hr key={`r${n++}`} />); continue; }

    const heading = line.match(/^#{1,6}\s+(.*)$/);
    if (heading) { flushAll(); const key = `h${n++}`; blocks.push(<div key={key} className="md-h">{renderInline(heading[1], key)}</div>); continue; }

    const q = line.match(/^>\s?(.*)$/);
    if (q) { flushPara(); flushList(); quote.push(q[1]); continue; }
    flushQuote();

    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      flushPara();
      const ordered = !!numbered;
      if (list && list.ordered !== ordered) flushList();
      if (!list) list = { ordered, items: [] };
      list.items.push((bullet ?? numbered)![1]);
      continue;
    }
    flushList();
    para.push(line);
  }
  if (code !== null) blocks.push(<pre key={`c${n++}`}><code>{code.join('\n')}</code></pre>);   // unfinished block while streaming
  flushAll();
  return blocks;
}

