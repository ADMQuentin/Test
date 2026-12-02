export type LiveStep = { id: string; label: string; state: 'pending' | 'active' | 'done' };

// Steps shown one after the other while the AI works; each gets an animated tick when it is finished.
export default function LiveSteps({ steps, title = 'Traitement en cours' }: { steps: LiveStep[]; title?: string }) {
  return (
    <ol className="live-steps" role="status" aria-live="polite" aria-label={title}>
      {steps.map(s => (
        <li key={s.id} className={`live-step is-${s.state}`}>
          <span className="live-mark" aria-hidden="true">
            {s.state === 'done' && (
              <svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="12" r="10" className="live-circle" /><path d="M7 12.5l3.2 3.2L17 9" className="live-tick" /></svg>
            )}
          </span>
          <span className="live-label">{s.label}{s.state === 'done' ? <span className="sr-only"> : terminé</span> : null}</span>
        </li>
      ))}
    </ol>
  );
}
