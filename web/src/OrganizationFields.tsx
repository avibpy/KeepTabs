export const recordTypes = ['note', 'task', 'commitment', 'decision', 'question', 'blocker'] as const;
export const statuses = ['open', 'in_progress', 'waiting', 'done', 'cancelled'] as const;
export const priorities = ['urgent', 'high', 'normal', 'low'] as const;
export function label(value: string) {
  return value.replaceAll('_', ' ').replace(/^./, character => character.toUpperCase());
}
export type Organization = {
  record_type: string; status: string; priority: string; tags: string[]; deadline_at: string | null;
};
export type DraftOrganization = Omit<Organization, 'tags'> & { tags_text: string };
export function draftFrom(value?: Organization | null): DraftOrganization {
  return { record_type: value?.record_type ?? 'note', status: value?.status ?? 'open',
    priority: value?.priority ?? 'normal', tags_text: value?.tags.join(', ') ?? '',
    deadline_at: value?.deadline_at ?? null };
}
export function payload(value: DraftOrganization): Organization {
  return { record_type: value.record_type, status: value.status, priority: value.priority,
    tags: value.tags_text.split(',').map(tag => tag.trim()).filter(Boolean),
    deadline_at: value.deadline_at };
}
export function utcInput(value: string | null) { return value?.replace(/(?:Z|\+00:00)$/, '').replace(/(\.\d{3})\d+$/, '$1') ?? ''; }
export function OrganizationFields({ value, onChange, allowed, disabled }: {
  value: DraftOrganization; onChange: (value: DraftOrganization) => void;
  allowed: readonly string[]; disabled: boolean;
}) {
  const change = (field: keyof DraftOrganization, next: string | null) => onChange({ ...value, [field]: next });
  return <details className="organization-fields">
    <summary>Organize <span>{label(value.record_type)} · {label(value.status)} · {label(value.priority)}</span></summary>
    <p className="field-help">Optional. Capture first, organize when it helps.</p>
    <div className="classification-grid">
      <div><label htmlFor="record-type">Record type</label><select id="record-type" value={value.record_type} disabled={disabled} onChange={event => change('record_type', event.target.value)}>{recordTypes.map(type => <option key={type} value={type}>{label(type)}</option>)}</select></div>
      <div><label htmlFor="record-status">Status</label><select id="record-status" value={value.status} disabled={disabled} onChange={event => change('status', event.target.value)}>{statuses.filter(status => allowed.includes(status) || status === value.status).map(status => <option key={status} value={status}>{label(status)}</option>)}</select></div>
      <div><label htmlFor="record-priority">Priority</label><select id="record-priority" value={value.priority} disabled={disabled} onChange={event => change('priority', event.target.value)}>{priorities.map(priority => <option key={priority} value={priority}>{label(priority)}</option>)}</select></div>
    </div>
    <label htmlFor="record-tags">Tags (comma separated) <span>Up to 10 · 32 characters each</span></label>
    <input id="record-tags" value={value.tags_text} disabled={disabled} onChange={event => change('tags_text', event.target.value)} placeholder="work, follow-up" maxLength={700} autoComplete="off" />
    <label htmlFor="record-deadline">Deadline (UTC)</label>
    <input id="record-deadline" type="datetime-local" step="any" value={utcInput(value.deadline_at)} disabled={disabled} onChange={event => change('deadline_at', event.target.value ? event.target.value + 'Z' : null)} />
    <p className="field-help">Enter UTC, not local wall time. Leave blank for no deadline.{value.deadline_at && <> Local equivalent: {new Date(value.deadline_at).toLocaleString(undefined, { timeZoneName: 'short' })}.</>}</p>
    {value.deadline_at && /\.\d{4,}/.test(value.deadline_at) && <p className="field-help">Exact saved instant: {value.deadline_at}. Editing this field uses millisecond precision.</p>}
    {allowed.length === 2 && value.status !== 'open' && <p className="field-help">Reopen a closed record before moving it to another status.</p>}
  </details>;
}
