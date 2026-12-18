import { useState } from 'react';
import { label, priorities, recordTypes, statuses } from './OrganizationFields';

export type FilterValues = {
  q: string; record_type: string; status: string; priority: string; tag: string;
  deadline: string; deadline_after: string; deadline_before: string;
};
export const emptyFilters: FilterValues = { q: '', record_type: '', status: '', priority: '',
  tag: '', deadline: '', deadline_after: '', deadline_before: '' };
export function queryString(filters: FilterValues, archived: boolean) {
  const query = new URLSearchParams({ archived: String(archived) });
  for (const [key, raw] of Object.entries(filters)) {
    const value = key === 'q' || key === 'tag' ? raw.trim() : raw;
    if (value) query.set(key, key === 'deadline_after' || key === 'deadline_before' ? value + 'Z' : value);
  }
  return query.toString();
}
export function RecordFilters({ onApply, disabled, tags }: {
  onApply: (value: FilterValues) => void; disabled: boolean; tags: string[];
}) {
  const [value, setValue] = useState(emptyFilters);
  const change = (key: keyof FilterValues, next: string) => setValue(current => ({ ...current, [key]: next }));
  return <form className="filters" aria-label="Search and filter records" onSubmit={event => { event.preventDefault(); const cleaned = { ...value, q: value.q.trim(), tag: value.tag.trim() }; setValue(cleaned); onApply(cleaned); }}>
    <div className="search-row"><div><label htmlFor="record-search">Search your records</label><input id="record-search" type="search" value={value.q} maxLength={200} onChange={event => change('q', event.target.value)} placeholder="Words in a title or description" /></div><button type="submit" disabled={disabled}>Apply filters</button></div>
    <details><summary>Filter records</summary><div className="filter-grid">
      <div><label htmlFor="filter-type">Filter by type</label><select id="filter-type" value={value.record_type} onChange={event => change('record_type', event.target.value)}><option value="">All types</option>{recordTypes.map(type => <option key={type} value={type}>{label(type)}</option>)}</select></div>
      <div><label htmlFor="filter-status">Filter by status</label><select id="filter-status" value={value.status} onChange={event => change('status', event.target.value)}><option value="">All statuses</option>{statuses.map(status => <option key={status} value={status}>{label(status)}</option>)}</select></div>
      <div><label htmlFor="filter-priority">Filter by priority</label><select id="filter-priority" value={value.priority} onChange={event => change('priority', event.target.value)}><option value="">All priorities</option>{priorities.map(priority => <option key={priority} value={priority}>{label(priority)}</option>)}</select></div>
      <div><label htmlFor="filter-tag">Filter by tag</label><input id="filter-tag" value={value.tag} maxLength={64} list="private-tags" onChange={event => change('tag', event.target.value)} placeholder="Any tag" /><datalist id="private-tags">{tags.map(tag => <option key={tag} value={tag} />)}</datalist></div>
      <div><label htmlFor="filter-deadline">Filter by deadline</label><select id="filter-deadline" value={value.deadline} onChange={event => change('deadline', event.target.value)}><option value="">Any deadline</option><option value="overdue">Overdue and outstanding</option><option value="set">Has a deadline</option><option value="none">No deadline</option></select></div>
      <div><label htmlFor="filter-after">Deadline from (UTC, inclusive)</label><input id="filter-after" type="datetime-local" step="any" value={value.deadline_after} onChange={event => change('deadline_after', event.target.value)} /></div>
      <div><label htmlFor="filter-before">Deadline before (UTC, exclusive)</label><input id="filter-before" type="datetime-local" step="any" value={value.deadline_before} onChange={event => change('deadline_before', event.target.value)} /></div>
    </div></details>
    <button className="text-button" type="button" disabled={disabled} onClick={() => { setValue({ ...emptyFilters }); onApply({ ...emptyFilters }); }}>Clear filters</button>
  </form>;
}
