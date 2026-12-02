import type { CSSProperties } from 'react';

// Reusable grey animated placeholder (shimmer). Static when the user prefers reduced motion.
export function Skeleton({ w = '100%', h = 14, radius, style }: { w?: number | string; h?: number | string; radius?: number | string; style?: CSSProperties }) {
  return <span className="skeleton" aria-hidden="true" style={{ width: w, height: h, borderRadius: radius, ...style }} />;
}

// A card with a few lines, for lists and result areas while data loads.
export function SkeletonCard({ lines = 3 }: { lines?: number }) {
  return (
    <div className="skeleton-card" aria-hidden="true">
      <Skeleton w="38%" h={16} />
      {Array.from({ length: lines }, (_, i) => <Skeleton key={i} w={i === lines - 1 ? '62%' : '100%'} />)}
    </div>
  );
}

export function SkeletonList({ rows = 3, label = 'Chargement…' }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-live="polite" aria-label={label} className="skeleton-list">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton-row" aria-hidden="true">
          <Skeleton w={20} h={20} radius={6} />
          <Skeleton w="46%" h={14} />
          <Skeleton w={90} h={12} style={{ marginLeft: 'auto' }} />
        </div>
      ))}
    </div>
  );
}
