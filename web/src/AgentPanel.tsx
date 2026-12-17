import { useEffect, useState } from 'react';
import type { Identity } from './Inbox';

type Connection = { id: string; client_id: string; allow_proposals: boolean; revoked: boolean };
type RecordOption = { id: string; title: string; version: number };
type Grant = { connection_id: string; record_id: string; version: number; current_version: number };
type Proposal = { id: string; title: string; description: string; connection_id: string; target_record_id: string | null; expected_version: number | null };
type Configuration = { configured_clients: { client_id: string; redirect_uri: string }[]; connections: Connection[]; grants: Grant[]; policy: { enabled: boolean; allow_proposals: boolean } };

export function AgentPanel({ identity, onAccepted }: { identity: Identity; onAccepted: () => void }) {
  const [open, setOpen] = useState(false);
  const [configuration, setConfiguration] = useState<Configuration | null>(null);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [records, setRecords] = useState<RecordOption[]>([]);
  const [comparisons, setComparisons] = useState<Record<string, RecordOption & { description: string }>>({});
  const [recordCursor, setRecordCursor] = useState<string | null>(null);
  const [client, setClient] = useState('');
  const [allowProposals, setAllowProposals] = useState(false);
  const [connection, setConnection] = useState('');
  const [record, setRecord] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
    const response = await fetch(path, { method, credentials: 'same-origin', cache: 'no-store',
      headers: method === 'GET' ? {} : { 'Content-Type': 'application/json', 'X-CSRF-Token': identity.csrf_token },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (response.status === 401 || response.status === 403) throw new Error('Access is unavailable. Check your workspace policy or sign in again.');
    if (response.status === 409) throw new Error('The record or proposal changed. Refresh this panel before continuing.');
    if (!response.ok) throw new Error('This request is unavailable. Refresh and try again.');
    if (response.headers.get('X-Workspace-Context') !== identity.workspace_id) throw new Error('The signed-in workspace changed. Sign in again before continuing.');
    return response.status === 204 ? undefined as T : response.json();
  }
  async function load() {
    const [config, pending, page] = await Promise.all([
      api<Configuration>('/api/mcp/connections'), api<Proposal[]>('/api/mcp/proposals'),
      api<{ records: RecordOption[]; next_cursor: string | null }>('/api/records?limit=50'),
    ]);
    setConfiguration(config); setProposals(pending); setRecords(page.records); setRecordCursor(page.next_cursor);
    setClient(current => config.configured_clients.some(item => item.client_id === current) ? current : config.configured_clients[0]?.client_id ?? '');
    setConnection(current => config.connections.some(item => item.id === current && !item.revoked) ? current : config.connections.find(item => !item.revoked)?.id ?? '');
    setRecord(current => page.records.some(item => item.id === current) ? current : '');
  }
  async function perform(work: () => Promise<void>) {
    setBusy(true); setError(''); setMessage('');
    try { await work(); } catch (failure) { setError(failure instanceof Error ? failure.message : 'Request unavailable.'); }
    finally { setBusy(false); }
  }
  useEffect(() => { if (open) void perform(load); }, [open, identity.user_id, identity.csrf_token]);
  const active = configuration?.connections.filter(item => !item.revoked) ?? [];
  const selectedClient = configuration?.configured_clients.find(item => item.client_id === client);

  return <details className="agent-panel" onToggle={event => {
    // Nested proposal details must not reload the panel or clear mutation feedback.
    if (event.target === event.currentTarget) setOpen(event.currentTarget.open);
  }}>
    <summary>Connect your agent · private proposals</summary>
    <p>Your agent runs in its own environment. KeepTabs never invokes an AI provider. Delivered text may be retained outside KeepTabs.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    <button className="secondary" disabled={busy} onClick={() => void perform(load)}>Refresh agent access</button>
    {configuration && <>
      {!configuration.policy.enabled && <p>Agent access is disabled for this workspace.</p>}
      <section aria-label="Agent consent">
        <h3>Allow a configured connection</h3>
        <label>Configured public client<select aria-label="Configured public client" value={client} onChange={event => { setClient(event.target.value); setAllowProposals(false); }}>
          {configuration.configured_clients.map(item => <option key={item.client_id}>{item.client_id}</option>)}
        </select></label>
        {selectedClient && <p className="field-help">Registered callback: <code>{selectedClient.redirect_uri}</code>. This registration does not attest software identity. Other local software can impersonate a public client.</p>}
        <label className="check"><input type="checkbox" checked={allowProposals} disabled={!configuration.policy.allow_proposals} onChange={event => setAllowProposals(event.target.checked)} />Also allow private proposals for browser review</label>
        <p className="field-help">Read only by default. No existing records are exposed until you grant a specific version below. Replacing consent revokes the previous connection and its grants. The same configured client may reconnect using its existing refresh credential; revoke it at your identity provider to invalidate that credential.</p>
        <button disabled={busy || !client || !configuration.policy.enabled} onClick={() => void perform(async () => {
          await api('/api/mcp/connections', 'POST', { client_id: client, allow_proposals: allowProposals });
          setAllowProposals(false); await load(); setMessage('Connection allowed. Connect your configured client, then grant record versions.');
        })}>Allow this connection</button>
      </section>
      <section aria-label="Record disclosure">
        <h3>Grant an exact private version</h3>
        <label>Connection<select aria-label="Connection" value={connection} onChange={event => setConnection(event.target.value)}><option value="">Choose a connection</option>{active.map(item => <option key={item.id} value={item.id}>{item.client_id} · {item.allow_proposals ? 'Read + propose' : 'Read only'}</option>)}</select></label>
        <label>Record version<select aria-label="Record version" value={record} onChange={event => setRecord(event.target.value)}><option value="">Choose a record</option>{records.map(item => <option key={item.id} value={item.id}>{item.title} · Version {item.version}</option>)}</select></label>
        {recordCursor && <button className="text-button" disabled={busy} onClick={() => void perform(async () => { const page = await api<{ records: RecordOption[]; next_cursor: string | null }>(`/api/records?limit=50&cursor=${encodeURIComponent(recordCursor)}`); setRecords(current => [...current, ...page.records]); setRecordCursor(page.next_cursor); })}>Load more record choices</button>}
        <button disabled={busy || !connection || !record} onClick={() => void perform(async () => {
          const selected = records.find(item => item.id === record); if (!selected) return;
          await api(`/api/mcp/connections/${connection}/grants`, 'POST', { record_id: selected.id, expected_version: selected.version });
          await load(); setMessage('Only this version is granted. Editing it requires a new grant.');
        })}>Grant this version</button>
        {configuration.grants.map(item => <p key={`${item.connection_id}:${item.record_id}`} className="grant-row"><span>{configuration.connections.find(conn => conn.id === item.connection_id)?.client_id} · {records.find(row => row.id === item.record_id)?.title ?? item.record_id} · Version {item.version}{item.version !== item.current_version ? ' · Stale: unavailable to agent' : ''}</span><button className="text-button" disabled={busy} onClick={() => void perform(async () => { await api(`/api/mcp/connections/${item.connection_id}/grants/${item.record_id}`, 'DELETE', {}); await load(); })}>Revoke version grant</button></p>)}
        {active.map(item => <p key={item.id} className="grant-row"><span>{item.client_id}</span><button className="text-button" disabled={busy} onClick={() => void perform(async () => { await api(`/api/mcp/connections/${item.id}/revoke`, 'POST', {}); await load(); })}>Revoke connection</button></p>)}
      </section>
      <section aria-label="Private proposals"><h3>Private proposals</h3><p>Untrusted submissions remain separate until you accept them. Acceptance creates a private record version and grants no agent access automatically.</p>
        {proposals.length === 0 && <p>No pending proposals.</p>}
        {proposals.map(item => <details key={item.id} className="proposal" onToggle={event => {
          if (event.target === event.currentTarget && event.currentTarget.open && item.target_record_id) void perform(async () => {
            const current = await api<RecordOption & { description: string }>(`/api/records/${item.target_record_id}`);
            setComparisons(values => ({ ...values, [item.id]: current }));
          });
        }}><summary>{item.title} · {item.target_record_id ? `Update to version ${item.expected_version}` : 'New record proposal'}</summary>
          <p className="field-help">Submitted connection: {item.connection_id}{item.target_record_id && <> · Target: {item.target_record_id}</>}</p>
          {item.target_record_id && comparisons[item.id] && <section aria-label="Current record"><h4>Current record · Version {comparisons[item.id].version}</h4><p>{comparisons[item.id].title}</p><pre>{comparisons[item.id].description}</pre>{comparisons[item.id].version !== item.expected_version && <p>This proposal is stale and cannot be accepted.</p>}</section>}
          <p className="field-help">Full replacement text below.{item.target_record_id && <> Acceptance replaces the target title and description; an empty description clears it.</>}</p><pre>{item.description}</pre>
          <button disabled={busy || !!(item.target_record_id && comparisons[item.id]?.version !== item.expected_version)} onClick={() => void perform(async () => { await api(`/api/mcp/proposals/${item.id}/accept`, 'POST', { expected_version: 1 }); await load(); onAccepted(); setMessage('Accepted privately. Grant the new version separately if an agent should read it.'); })}>Accept private {item.target_record_id ? 'update' : 'record'}</button>
          <button className="text-button" disabled={busy} onClick={() => { if (window.confirm('Permanently delete this proposal payload? Database backups and previously delivered copies are outside this deletion.')) void perform(async () => { await api(`/api/mcp/proposals/${item.id}`, 'DELETE', { expected_version: 1 }); await load(); }); }}>Delete proposal permanently</button>
        </details>)}
      </section>
    </>}
  </details>;
}
