import type { Tone } from './KeyFigures';

export type Bar = { label: string; value: number; tone?: Tone };

// Small horizontal bar chart (plain HTML, no library). Bars grow in when they appear.
export default function BarChart({ title, bars, unit = '' }: { title: string; bars: Bar[]; unit?: string }) {
  const max = Math.max(1, ...bars.map(b => b.value));
  return (
    <figure className="bar-chart">
      <figcaption>{title}</figcaption>
      <ul>
        {bars.map(b => (
          <li key={b.label}>
            <span className="bar-label">{b.label}</span>
            <span className="bar-track" aria-hidden="true"><span className={`bar-fill sev-${b.tone ?? 'neutral'}`} style={{ width: `${(b.value / max) * 100}%` }} /></span>
            <span className="bar-value">{b.value}{unit}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}
