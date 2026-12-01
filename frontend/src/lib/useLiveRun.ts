import { useCallback, useState } from 'react';
import type { LiveStep } from '../components/LiveSteps';
import { readSse } from './sse';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type LiveEv = { type: string; [k: string]: any };

// Runs a streamed request: keeps the live steps up to date and hands every other event to `onEvent`.
// Resolves to an error message, or null when everything went well.
export function useLiveRun() {
  const [steps, setSteps] = useState<LiveStep[] | null>(null);
  const [busy, setBusy] = useState(false);

  const run = useCallback(async (url: string, init: RequestInit, onEvent: (ev: LiveEv) => void, fallback = 'Le traitement a échoué. Réessayez.'): Promise<string | null> => {
    setBusy(true); setSteps(null);
    try {
      const r = await fetch(url, init);
      if (!r.ok) {
        const b = await r.json().catch(() => ({}));
        return typeof b.detail === 'string' ? b.detail : fallback;
      }
      let failure: string | null = null;
      await readSse<LiveEv>(r, ev => {
        if (ev.type === 'steps') setSteps((ev.steps as { id: string; label: string }[]).map(s => ({ ...s, state: 'pending' as const })));
        else if (ev.type === 'step') setSteps(prev => prev && prev.map(s => (s.id === ev.id ? { ...s, state: ev.state } : s)));
        else if (ev.type === 'error') failure = String(ev.message || fallback);
        else onEvent(ev);
      });
      return failure;
    } catch {
      return fallback;
    } finally {
      setBusy(false); setSteps(null);
    }
  }, []);

  return { steps, busy, run };
}

export const jsonInit = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
