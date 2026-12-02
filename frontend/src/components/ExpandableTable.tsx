import { Fragment, useEffect, useState, type ReactNode } from 'react';
import { IconChevronRight } from '@tabler/icons-react';
import { useI18n } from '../lib/i18n';

export type Column<T> = { key: string; header: string; render: (row: T) => ReactNode };

// Detail table where every row unfolds to show its full detail. `forceOpen` unfolds rows from the outside (e.g. while text is being written).
export default function ExpandableTable<T>({ rows, rowKey, columns, renderDetail, forceOpen, caption }: {
  rows: T[]; rowKey: (row: T) => string; columns: Column<T>[]; renderDetail: (row: T) => ReactNode; forceOpen?: Set<string>; caption: string;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState<Set<string>>(new Set());
  useEffect(() => {
    if (forceOpen && forceOpen.size > 0) setOpen(prev => new Set([...prev, ...forceOpen]));
  }, [forceOpen]);

  const toggle = (k: string) => setOpen(prev => { const n = new Set(prev); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const allOpen = rows.length > 0 && rows.every(r => open.has(rowKey(r)));

  return (
    <div className="xt">
      <div className="xt-bar">
        <b>{caption}</b>
        <button type="button" className="xt-all" onClick={() => setOpen(allOpen ? new Set() : new Set(rows.map(rowKey)))}>{allOpen ? t('xt.collapseAll') : t('xt.expandAll')}</button>
      </div>
      <div className="xt-scroll">
        <table>
          <caption className="sr-only">{caption}</caption>
          <thead><tr><th aria-label="Déplier" />{columns.map(c => <th key={c.key}>{c.header}</th>)}</tr></thead>
          <tbody>
            {rows.map(r => {
              const k = rowKey(r);
              const isOpen = open.has(k);
              return (
                <Fragment key={k}>
                  <tr className={isOpen ? 'is-open' : ''}>
                    <td className="xt-toggle">
                      <button type="button" aria-expanded={isOpen} aria-controls={`xt-${k}`} aria-label={isOpen ? t('xt.collapse') : t('xt.expand')} onClick={() => toggle(k)}>
                        <IconChevronRight size={18} stroke={1.5} />
                      </button>
                    </td>
                    {columns.map(c => <td key={c.key}>{c.render(r)}</td>)}
                  </tr>
                  {isOpen && <tr className="xt-detail" id={`xt-${k}`}><td colSpan={columns.length + 1}>{renderDetail(r)}</td></tr>}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
