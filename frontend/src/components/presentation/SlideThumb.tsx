import { useId, type ReactElement } from 'react';
import type { ThumbItem, ThumbModel, ThumbPara } from '../../lib/thumbModel';

const U = 100;            // user units per inch: a 10 x 5.625 in slide is a 1000 x 562.5 drawing

function Paras({ paras, va, x, y, w, h }: { paras: ThumbPara[]; va?: string; x: number; y: number; w: number; h: number }) {
  return (
    <foreignObject x={x * U} y={y * U} width={w * U} height={h * U}>
      <div className="st-text" style={{ justifyContent: va === 'm' ? 'center' : va === 'b' ? 'flex-end' : 'flex-start' }}>
        {paras.map((p, i) => (
          <p key={i} style={{ fontSize: (p.s / 72) * U, fontWeight: p.b ? 700 : 500, color: p.c, textAlign: p.a === 'c' ? 'center' : p.a === 'r' ? 'right' : 'left' }}>{p.t}</p>
        ))}
      </div>
    </foreignObject>
  );
}

function Shape({ it, arrowId }: { it: ThumbItem; arrowId: string }) {
  if (it.k === 'line') {
    return <line x1={it.x * U} y1={it.y * U} x2={(it.x2 ?? it.x) * U} y2={(it.y2 ?? it.y) * U} stroke={it.line ?? '#5A5F75'} strokeWidth={1.8}
      strokeDasharray={it.dash ? '5 4' : undefined} markerEnd={it.arrow ? `url(#${arrowId})` : undefined} />;
  }
  if (it.k === 'table') {
    return (
      <g>
        {(it.rows ?? []).flat().map((c, i) => (
          <g key={i}>
            <rect x={c.x * U} y={c.y * U} width={c.w * U} height={c.h * U} fill={c.fill ?? '#FFFFFF'} stroke="#E1E1EB" strokeWidth={0.8} />
            {c.paras.length > 0 && <Paras paras={c.paras} va="m" x={c.x} y={c.y} w={c.w} h={c.h} />}
          </g>
        ))}
      </g>
    );
  }
  const x = it.x * U, y = it.y * U, w = (it.w ?? 0) * U, h = (it.h ?? 0) * U;
  const fill = it.fill ?? undefined;
  let body: ReactElement | null = null;
  if (fill) {
    if (it.k === 'round') body = <rect x={x} y={y} width={w} height={h} rx={Math.min(w, h) * 0.12} fill={fill} />;
    else if (it.k === 'oval') body = <ellipse cx={x + w / 2} cy={y + h / 2} rx={w / 2} ry={h / 2} fill={fill} />;
    else if (it.k === 'diamond') body = <polygon points={`${x + w / 2},${y} ${x + w},${y + h / 2} ${x + w / 2},${y + h} ${x},${y + h / 2}`} fill={fill} />;
    else if (it.k === 'chevron' || it.k === 'pentagon') {
      const n = Math.min(h / 2, w / 3);
      const pts = it.k === 'chevron'
        ? [[x, y], [x + w - n, y], [x + w, y + h / 2], [x + w - n, y + h], [x, y + h], [x + n, y + h / 2]]
        : [[x, y], [x + w - n, y], [x + w, y + h / 2], [x + w - n, y + h], [x, y + h]];
      body = <polygon points={pts.map(p => p.join(',')).join(' ')} fill={fill} />;
    } else body = <rect x={x} y={y} width={w} height={h} fill={fill} />;
  }
  return (
    <g>
      {body}
      {it.paras && it.paras.length > 0 && <Paras paras={it.paras} va={it.va} x={it.x} y={it.y} w={it.w ?? 0} h={it.h ?? 0} />}
    </g>
  );
}

/** The slide as drawn by the engine (shapes and texts of the real file), as an SVG that scales with its container. */
export default function SlideThumb({ model, label }: { model: ThumbModel; label: string }) {
  const arrowId = useId().replace(/:/g, '');
  return (
    <svg className="st-svg" viewBox={`0 0 ${model.w * U} ${model.h * U}`} role="img" aria-label={label} preserveAspectRatio="xMidYMid meet">
      <defs>
        <marker id={arrowId} markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse">
          <path d="M0,0 L8,4 L0,8 z" fill="#5A5F75" />
        </marker>
      </defs>
      <rect width={model.w * U} height={model.h * U} fill="#FFFFFF" />
      {model.items.map((it, i) => <Shape key={i} it={it} arrowId={arrowId} />)}
    </svg>
  );
}
