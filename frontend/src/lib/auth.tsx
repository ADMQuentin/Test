import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

// Access protection. The password is only ever typed in the login form and sent to the server, which checks it and answers with a session
// cookie the page cannot read (HttpOnly). The page only knows « connected or not ».
type State = 'loading' | 'in' | 'out';
type Ctx = { state: State; login: (password: string) => Promise<string | null>; logout: () => Promise<void> };
const AuthContext = createContext<Ctx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>('loading');

  useEffect(() => {
    let alive = true;
    fetch('/api/auth/me')
      .then(r => (r.ok ? r.json() : { authenticated: false }))
      .then(d => { if (alive) setState(d.authenticated ? 'in' : 'out'); })
      .catch(() => { if (alive) setState('out'); });
    return () => { alive = false; };
  }, []);

  // A session that ends while the app is open (8 hours, or a restart with a new secret): any API answer 401 sends back to the login page.
  useEffect(() => {
    const original = window.fetch;
    window.fetch = async (...args) => {
      const res = await original(...args);
      const url = typeof args[0] === 'string' ? args[0] : args[0] instanceof Request ? args[0].url : String(args[0]);
      if (res.status === 401 && url.includes('/api/') && !url.includes('/api/auth/')) setState('out');
      return res;
    };
    return () => { window.fetch = original; };
  }, []);

  const login = useCallback(async (password: string): Promise<string | null> => {
    try {
      const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) });
      const b = await r.json().catch(() => ({}));
      if (r.ok && b.authenticated) { setState('in'); return null; }
      return typeof b.detail === 'string' ? b.detail : 'Connexion impossible. Réessayez.';
    } catch {
      return 'Le serveur ne répond pas. Réessayez dans un instant.';
    }
  }, []);

  const logout = useCallback(async () => {
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch { /* the cookie expires anyway */ }
    setState('out');
  }, []);

  const value = useMemo(() => ({ state, login, logout }), [state, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Ctx {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
