import { useCountUp } from '../lib/useCountUp';

export type Tone = 'red' | 'orange' | 'green' | 'neutral';   // red = bloquant, orange = à vérifier, green = conforme
export type Figure = { value: number; label: string; tone?: Tone; decimals?: number; suffix?: string };

function Card({ value, label, tone = 'neutral', decimals = 0, suffix = '' }: Figure) {
  const n = useCountUp(value);
  const fmt = (x: number) => x.toLocaleString('fr-FR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  return (
    <div className={`kpi sev-${tone}`} role="group" aria-label={`${label} : ${fmt(value)}${suffix}`}>
      <b aria-hidden="true">{fmt(n)}{suffix}</b>
      <span aria-hidden="true">{label}</span>
    </div>
  );
}

// Three or four big figures with a counting animation; the colour carries the severity.
export default function KeyFigures({ items }: { items: Figure[] }) {
  return <div className="kpi-row">{items.map(f => <Card key={f.label} {...f} />)}</div>;
}
