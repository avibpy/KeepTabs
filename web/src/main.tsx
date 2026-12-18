import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import { Inbox, type Identity } from './Inbox';
import { AgentPanel } from './AgentPanel';

type Session = { state: 'loading' } | { state: 'signed-out' } |
  { state: 'signed-in'; identity: Identity } | { state: 'unavailable' };

async function me(): Promise<Session> {
  const response = await fetch('/api/me', { cache: 'no-store', credentials: 'same-origin' });
  if (response.status === 401) return { state: 'signed-out' };
  if (!response.ok) return { state: 'unavailable' };
  const identity: Identity = await response.json();
  return { state: 'signed-in', identity };
}

function App() {
  const [session, setSession] = useState<Session>({ state: 'loading' });
  const [busy, setBusy] = useState(false);
  const [recordRevision, setRecordRevision] = useState(0);
  const [error, setError] = useState(new URLSearchParams(location.search).has('error')
    ? 'We couldn’t complete sign-in. Check that your account has workspace access, then try again.' : '');

  useEffect(() => {
    if (location.search) history.replaceState(null, '', '/');
    me().then(setSession).catch(() => setSession({ state: 'unavailable' }));
  }, []);

  async function login() {
    setBusy(true); setError('');
    try {
      const preflight = await fetch('/api/preflight', { cache: 'no-store' });
      if (!preflight.ok) throw new Error();
      const { csrf_token } = await preflight.json();
      const response = await fetch('/auth/login', {
        method: 'POST', headers: { 'X-CSRF-Token': csrf_token }, credentials: 'same-origin',
      });
      if (!response.ok) throw new Error();
      const { authorization_url } = await response.json();
      location.assign(authorization_url);
    } catch {
      setError('Sign-in is unavailable right now. Please try again.'); setBusy(false);
    }
  }

  async function logout() {
    if (session.state !== 'signed-in') return;
    setBusy(true); setError('');
    try {
      const response = await fetch('/auth/logout', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'X-CSRF-Token': session.identity.csrf_token },
      });
      if (response.status !== 204 && response.status !== 401) throw new Error();
      setSession({ state: 'signed-out' });
    } catch { setError('Couldn’t sign out. Please try again.'); }
    finally { setBusy(false); }
  }

  async function refreshSession() {
    const updated = await me();
    if (updated.state === 'signed-in') { setSession(updated); return true; }
    return false;
  }

  return <div className="shell">
    <header>
      <a className="brand" href="/" aria-label="KeepTabs home"><span className="mark" aria-hidden="true"><i /><i /><i /></span>KeepTabs</a>
      <span className="private"><span aria-hidden="true">◌</span> Private workspace</span>
    </header>
    {session.state === 'signed-in' ? <>
      <div className="session-bar"><button className="text-button" disabled={busy} onClick={logout}>Sign out of workspace ↗</button></div>
      {error && <p className="error" role="alert">{error}</p>}
      <AgentPanel key={`agents:${session.identity.user_id}`} identity={session.identity} onAccepted={() => setRecordRevision(value => value + 1)} />
      <Inbox key={`inbox:${session.identity.user_id}`} identity={session.identity} refreshSession={refreshSession} revisionSignal={recordRevision} />
    </> : <main>
      <div className="eyebrow">A CLEARER PLACE TO BEGIN</div>
      <h1><>A little space.<br />A clearer mind.</></h1>
      <p className="intro">Keep what matters close.<br />One private place to find your footing.</p>
      <section className="card" aria-labelledby="card-title" aria-busy={busy || session.state === 'loading'}>
        <div className="card-icon" aria-hidden="true">↗</div>
        <div>
          <h2 id="card-title">Start with your private workspace</h2>
          <p>Sign in to open your workspace. Your space stays private to your account.</p>
        </div>
        {session.state === 'loading' && <p role="status">Opening your workspace…</p>}
        {session.state === 'unavailable' && <><p role="alert">Your workspace is temporarily unavailable.</p><button onClick={() => location.reload()}>Try again <span aria-hidden="true">↗</span></button></>}
        {session.state === 'signed-out' && <button disabled={busy} onClick={login}>{busy ? 'Opening sign-in…' : 'Sign in'}<span aria-hidden="true">↗</span></button>}

        {error && <p className="error" role="alert">{error}</p>}
      </section>
      <p className="footnote"><span aria-hidden="true">◇</span> Yours by default. No AI connection needed.</p>
    </main>}
    <footer><span>A place for what’s next.</span><span>KEEPTABS / 01</span></footer>
  </div>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
