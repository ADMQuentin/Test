// Manual model choice (Settings › Avancé). 'auto' = automatic mode. Kept in the browser, like the demo profile.
const KEY = 'model-pref';
export const AUTO = 'auto';

export function getModelPref(): string {
  try { return localStorage.getItem(KEY) || AUTO; } catch { return AUTO; }
}

export function setModelPref(id: string): void {
  try { localStorage.setItem(KEY, id); } catch { /* ignore */ }
}
