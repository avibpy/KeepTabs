import { useEffect, useRef, useState } from 'react';
import { draftFrom, label, OrganizationFields, payload, statuses, type Organization } from './OrganizationFields';
import { emptyFilters, queryString, RecordFilters, type FilterValues } from './RecordFilters';

export type Identity = { user_id: string; workspace_id: string; csrf_token: string };
type Item = Organization & { allowed_statuses: string[]; source: { channel: string; recorded_at: string; trust: string; proposal_id?: string | null; configured_client_id?: string | null }; id: string; version: number; title: string; description: string; archived: boolean; created_at: string; updated_at: string };
type Summary = Omit<Item, 'description' | 'source' | 'allowed_statuses'>;
type Revision = { version: number; archived: boolean; created_at: string };
type Counts = { outstanding: number; urgent: number; overdue: number; waiting: number; as_of: string };
type Page = { records: Summary[]; next_cursor: string | null };

export function Inbox({ identity, refreshSession, revisionSignal = 0 }: { identity: Identity; refreshSession: () => Promise<boolean>; revisionSignal?: number }) {
  const [archived, setArchived] = useState(false);
  const [items, setItems] = useState<Summary[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [selected, setSelected] = useState<Item | null>(null);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [organization, setOrganization] = useState(draftFrom());
  const [filters, setFilters] = useState<FilterValues>(emptyFilters);
  const [counts, setCounts] = useState<Counts | null>(null);
  const [knownTags, setKnownTags] = useState<string[]>([]);
  const [revisions, setRevisions] = useState<Revision[]>([]);
  const [historyMore, setHistoryMore] = useState(false);
  const [historical, setHistorical] = useState<Item | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [viewError, setViewError] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [expired, setExpired] = useState(false);
  const [conflict, setConflict] = useState(false);
  const titleInput = useRef<HTMLInputElement>(null);
  const viewGeneration = useRef(0);
  const dirty = title !== (selected?.title ?? '') || description !== (selected?.description ?? '') || JSON.stringify(organization) !== JSON.stringify(draftFrom(selected));

  useEffect(() => {
    function leave(event: BeforeUnloadEvent) { if (dirty) event.preventDefault(); }
    window.addEventListener('beforeunload', leave);
    return () => window.removeEventListener('beforeunload', leave);
  }, [dirty]);

  async function api<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
    const response = await fetch(url, { method, credentials: 'same-origin', cache: 'no-store',
      headers: method === 'GET' ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': identity.csrf_token },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (response.status === 401) { setExpired(true); throw new Error('Sign in again to continue. Your draft stays in this tab.'); }
    if (response.status === 403) { setExpired(true); throw new Error('Your sign-in may have changed in another tab. Refresh your session to continue. Your draft stays here.'); }
    if (response.ok && response.headers.get('X-Workspace-Context') !== identity.workspace_id) { setExpired(true); throw new Error('The signed-in account changed in another tab. Refresh your session to open that workspace.'); }
    if (response.status === 409) { setConflict(true); throw new Error('This record changed elsewhere. Your draft is still here. Reload the latest version before saving.'); }
    if (response.status === 422) throw new Error('Check the record fields, tags and deadline, and use an allowed status transition. Some credential patterns and control characters are rejected.');
    if (!response.ok) throw new Error(response.status === 404 ? 'This record is unavailable. It may have been permanently deleted.' : 'Couldn’t complete this request. Please try again.');
    return response.status === 204 ? undefined as T : response.json();
  }

  async function fetchView(showArchive: boolean, after: string | null = null) {
    const query = queryString(filters, showArchive);
    return Promise.all([
      api<Page>(`/api/records?${query}${after ? `&cursor=${encodeURIComponent(after)}` : ''}`),
      api<Counts>(`/api/records/counts?${query}`),
      api<string[]>(`/api/records/tags?archived=${showArchive}`),
    ]);
  }
  function applyView([page, overview, tags]: [Page, Counts, string[]], append = false) {
    setItems(current => append ? [...current, ...page.records] : page.records);
    setCursor(page.next_cursor); setCounts(overview); setKnownTags(tags);
  }
  function clearView() { setItems([]); setCursor(null); setCounts(null); setKnownTags([]); }
  async function list(showArchive: boolean, after: string | null = null) {
    const generation = ++viewGeneration.current;
    setLoading(true); setViewError(false);
    if (!after) clearView();
    try {
      const result = await fetchView(showArchive, after);
      if (generation === viewGeneration.current) applyView(result, !!after);
    } catch (error) {
      if (generation === viewGeneration.current) {
        clearView(); setViewError(true); setError(error instanceof Error ? error.message : 'Couldn’t load this view.');
      }
    } finally {
      if (generation === viewGeneration.current) setLoading(false);
    }
  }
  useEffect(() => {
    void list(archived);
    return () => { ++viewGeneration.current; };
    // One generation covers both filter loads and mutation refreshes.
  }, [archived, filters, revisionSignal]);

  function reset(item: Item | null) {
    setSelected(item); setTitle(item?.title ?? ''); setDescription(item?.description ?? ''); setOrganization(draftFrom(item));
    if (item) setItems(current => current.map(row => row.id === item.id ? { ...row, title: item.title, version: item.version, archived: item.archived, updated_at: item.updated_at, record_type: item.record_type, status: item.status, priority: item.priority, tags: item.tags, deadline_at: item.deadline_at } : row));
    setRevisions([]); setHistoryMore(false); setHistorical(null); setError(''); setConflict(false); setMessage('');
  }
  function leaveDraft() { return !dirty || window.confirm('Discard your unsaved changes?'); }
  function newRecord() { if (leaveDraft()) { reset(null); titleInput.current?.focus(); } }
  function switchView(value: boolean) { if (value !== archived && leaveDraft()) { reset(null); ++viewGeneration.current; clearView(); setLoading(true); setArchived(value); } }
  async function perform(work: () => Promise<void>) {
    setBusy(true); setError(''); setMessage('');
    try { await work(); } catch (error) { setError(error instanceof Error ? error.message : 'Request unavailable.'); }
    finally { setBusy(false); }
  }
  function open(id: string) {
    if (leaveDraft()) void perform(async () => { reset(await api<Item>(`/api/records/${id}`)); });
  }
  function save() {
    if (busy || loading) return;
    void perform(async () => {
      const item = await api<Item>(selected ? `/api/records/${selected.id}` : '/api/records', selected ? 'PUT' : 'POST',
        { title, description, ...payload(organization), ...(selected ? { expected_version: selected.version } : {}) });
      reset(item); setMessage('Saved to your inbox.'); await list(archived);
    });
  }
  function archive() {
    if (busy || loading || !selected || !leaveDraft()) return;
    void perform(async () => {
      await api<Item>(`/api/records/${selected.id}/archive`, 'POST', { expected_version: selected.version });
      reset(null); setMessage('Archived. Find it in Archive.'); await list(archived);
    });
  }
  function purge() {
    if (busy || loading || !selected || !window.confirm('Permanently delete this record and every saved version? This cannot be undone in KeepTabs.')) return;
    void perform(async () => {
      await api<void>(`/api/records/${selected.id}`, 'DELETE', { expected_version: selected.version });
      reset(null); setMessage('Record and all saved versions permanently deleted.'); await list(archived);
    });
  }
  const shownTitle = historical?.title ?? title;
  const shownDescription = historical?.description ?? description;
  const shownOrganization = historical ? draftFrom(historical) : organization;
  const readOnly = !!historical || !!selected?.archived;

  return <main className="inbox">
    <div className="inbox-heading"><div><div className="eyebrow">YOUR PRIVATE WORKSPACE</div><h1>Room for what’s on your mind.</h1><p className="intro">Capture it here. Come back with a clearer head.</p></div>
      <button onClick={newRecord} disabled={busy || loading}>+ New record</button></div>
    {!archived && <section className="overview" aria-label="Record overview">{(['outstanding', 'urgent', 'overdue', 'waiting'] as const).map(key => <div key={key}><span>{label(key)}</span><strong data-count={key}>{loading ? '…' : counts?.[key] ?? '—'}</strong></div>)}<p>In this filtered view · archived and closed records excluded</p></section>}
    <RecordFilters tags={knownTags} disabled={busy || loading} onApply={value => { ++viewGeneration.current; clearView(); setLoading(true); setError(''); setFilters(value); }} />
    <div className="inbox-grid">
      <section className="record-list" aria-label="Your records" aria-busy={loading}>
        <nav aria-label="Record views"><button className="tab" aria-pressed={!archived} onClick={() => switchView(false)} disabled={busy || loading}>Inbox</button><button className="tab" aria-pressed={archived} onClick={() => switchView(true)} disabled={busy || loading}>Archive</button></nav>
        {loading ? <p className="empty" aria-live="polite">Opening your records…</p> : items.length === 0 ? <div className="empty"><span aria-hidden="true">◇</span><h2>{viewError ? 'This view is unavailable.' : Object.values(filters).some(Boolean) ? 'No matching records.' : archived ? 'Nothing archived yet.' : 'A little breathing room.'}</h2><p>{viewError ? 'Check the filters, then apply them again.' : Object.values(filters).some(Boolean) ? 'Try a different search or clear the filters.' : archived ? 'Archived records stay available here.' : 'Start a record on the right. A thought, a question, something to remember.'}</p></div> : <ul>{items.map(item => <li key={item.id}><button className="record-row" aria-pressed={selected?.id === item.id} disabled={busy} onClick={() => open(item.id)}><strong>{item.title}</strong><span className="record-meta">{label(item.record_type)} · {label(item.status)} · {label(item.priority)}</span><span>{new Date(item.updated_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} · Version {item.version}</span>{item.deadline_at && <span className="due">Due {new Date(item.deadline_at).toLocaleString(undefined, { timeZoneName: 'short' })}</span>}{item.tags.length > 0 && <span className="tag-chips">{item.tags.map(tag => <i key={tag}>{tag}</i>)}</span>}</button></li>)}</ul>}
        {cursor && <button className="secondary more" disabled={busy || loading} onClick={() => void perform(() => list(archived, cursor))}>Load more records</button>}
      </section>
      <section className="editor" aria-label="Record editor" aria-busy={busy}>
        <div className="editor-heading"><h2>{selected ? (selected.archived ? 'Archived record' : 'Your record') : 'A fresh page'}</h2><span>{historical ? `Viewing version ${historical.version}` : selected ? `Version ${selected.version}${dirty ? ' · Unsaved' : ''}` : 'Private to you'}</span></div>
        {error && <div className="notice error" role="alert"><p>{error}</p></div>}
        {conflict && selected && <div className="notice"><p>Your draft is kept. Reload the current record when you’re ready.</p><button className="secondary" disabled={busy || loading} onClick={() => void perform(async () => reset(await api<Item>(`/api/records/${selected.id}`)))}>Reload latest version</button></div>}
        {expired && <div className="notice"><a className="renew" href="/" target="_blank" rel="noopener noreferrer">Sign in in a new tab ↗</a><button className="secondary" onClick={() => void perform(async () => { if (await refreshSession()) { setExpired(false); setMessage('Session refreshed. Your draft is ready.'); } else { throw new Error('Complete sign-in in the new tab, then try again.'); } })}>I’ve signed in — continue</button></div>}
        {message && <p className="notice success" role="status">{message}</p>}
        {historical && <div className="notice">Saved {new Date(historical.updated_at).toLocaleString()}. This version is read-only.<button className="secondary" onClick={() => setHistorical(null)}>Back to current version</button></div>}
        <form onSubmit={event => { event.preventDefault(); save(); }}>
          <label htmlFor="record-title">Title <span>{shownTitle.length}/200</span></label><input ref={titleInput} id="record-title" value={shownTitle} onChange={event => setTitle(event.target.value)} maxLength={200} required readOnly={readOnly} disabled={busy} placeholder="Give this a little context…" autoComplete="off" />
          <label htmlFor="record-description">Description <span>Plain text · {shownDescription.length}/10,000</span></label><textarea id="record-description" value={shownDescription} onChange={event => setDescription(event.target.value)} maxLength={10000} readOnly={readOnly} disabled={busy} placeholder="What would you like to keep track of?" rows={12} />
          <OrganizationFields value={shownOrganization} onChange={setOrganization} allowed={selected?.allowed_statuses ?? statuses} disabled={busy || readOnly} />
          <div className="editor-actions">{!readOnly && <button type="submit" disabled={busy || loading || !title.trim() || (!!selected && !dirty)}>{busy ? 'Saving…' : selected ? 'Save changes' : 'Add to inbox'}</button>}{selected && !historical && !selected.archived && <button type="button" className="secondary" disabled={busy || loading} onClick={archive}>Archive record</button>}</div>
        </form>
        {selected && <div className="record-tools"><button className="text-button" disabled={busy} onClick={() => void perform(async () => { const page = await api<Revision[]>(`/api/records/${selected.id}/versions`); setRevisions(page); setHistoryMore(page.length === 50); })}>View editing history</button><button className="text-button danger" disabled={busy || loading} onClick={purge}>Permanently delete</button></div>}
        {revisions.length > 0 && <section className="history" aria-label="Editing history"><h3>Editing history</h3><p>Saved versions stay unchanged until you permanently delete the record.</p><ol>{revisions.map(revision => <li key={revision.version}><button className="text-button" disabled={busy} onClick={() => void perform(async () => setHistorical(await api<Item>(`/api/records/${selected!.id}/versions/${revision.version}`)))}>Version {revision.version}{revision.archived ? ' · Archived' : ''} <time>{new Date(revision.created_at).toLocaleString()}</time></button></li>)}</ol>{historyMore && <button className="secondary" disabled={busy} onClick={() => void perform(async () => { const page = await api<Revision[]>(`/api/records/${selected!.id}/versions?before=${revisions[revisions.length - 1].version}`); setRevisions(current => [...current, ...page]); setHistoryMore(page.length === 50); })}>Load older versions</button>}</section>}
        {selected && <p className="source-note">{(historical ?? selected).source.proposal_id ? <>Private proposal accepted in browser · configured client {(historical ?? selected).source.configured_client_id} · executable identity unverified</> : <>Private {(historical ?? selected).source.channel} capture</>} · saved {new Date((historical ?? selected).source.recorded_at).toLocaleString()}</p>}
        <p className="editor-footnote">Private to your account. Avoid storing credentials. No AI connection needed.</p>
      </section>
    </div>
  </main>;
}
