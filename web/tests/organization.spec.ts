import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
const accounts = JSON.parse(readFileSync('../.context/local/test-accounts.json', 'utf8'));

test('optional organization, private filters, dashboard and historical classification', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.locator('#username').fill(accounts.alice.username);
  await page.locator('#password').fill(accounts.alice.password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('heading', { name: 'Room for what’s on your mind.' })).toBeVisible();
  const baseline = await page.evaluate(async () => (await fetch('/api/records/counts')).json());
  const token = `Organization synthetic ${Date.now()}`;
  await page.getByLabel('Title', { exact: false }).fill(token);
  await page.getByLabel('Description', { exact: false }).fill('Literal searchable phrase ' + token);
  await expect(page.getByLabel('Record type', { exact: true })).not.toBeVisible();
  await page.locator('.organization-fields summary').click();
  await page.getByLabel('Record type', { exact: true }).selectOption('commitment');
  await page.getByLabel('Status', { exact: true }).selectOption('waiting');
  await page.getByLabel('Priority', { exact: true }).selectOption('urgent');
  await page.getByLabel('Tags (comma separated)', { exact: false }).fill('Review, <b>tag</b>, ' + '😀'.repeat(24));
  await page.getByLabel('Deadline (UTC)', { exact: true }).fill('2020-01-01T10:00');
  const saving = page.waitForResponse(response => new URL(response.url()).pathname === '/api/records' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  const saved = await (await saving).json();
  expect(saved.deadline_at).toBe('2020-01-01T10:00:00Z');
  expect(saved.source.channel).toBe('browser');
  expect(saved.source.trust).toBe('untrusted');
  try {
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await expect(page.locator('[data-count="urgent"]')).toHaveText(String(baseline.urgent + 1));
  expect(await page.locator('.tag-chips b').count()).toBe(0);
  await expect(page.locator('.record-row').filter({hasText:token}).locator('.tag-chips')).toContainText('<b>tag</b>');
  await page.locator('.filters summary').click();
  await page.getByLabel('Search your records', { exact: true }).fill(('searchable phrase ' + token).toUpperCase());
  await page.getByLabel('Filter by type', { exact: true }).selectOption('commitment');
  await page.getByLabel('Filter by status', { exact: true }).selectOption('waiting');
  await page.getByLabel('Filter by priority', { exact: true }).selectOption('urgent');
  await page.getByLabel('Filter by tag', { exact: true }).fill('REVIEW');
  await page.getByLabel('Filter by deadline', { exact: true }).selectOption('overdue');
  await page.getByLabel('Deadline from (UTC, inclusive)', { exact: true }).fill('2019-01-01T00:00');
  await page.getByLabel('Deadline before (UTC, exclusive)', { exact: true }).fill('2021-01-01T00:00');
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click();
  await expect(page.locator('.record-row')).toHaveCount(1);
  for (const name of ['outstanding','urgent','overdue','waiting']) await expect(page.locator(`[data-count="${name}"]`)).toHaveText('1');
  await page.screenshot({ path: '../.context/slice3-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: '../.context/slice3-mobile.png', fullPage: true });
  await page.getByLabel('Search your records', { exact: true }).fill('not-present-%_');
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'No matching records.' })).toBeVisible();
  await page.getByRole('button', { name: 'Clear filters', exact: true }).click();
  await page.getByLabel('Filter by tag', { exact: true }).fill('😀'.repeat(24));
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click();
  await expect(page.getByText(token, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Clear filters', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Apply filters', exact: true })).toBeEnabled();
  await page.getByLabel('Status', { exact: true }).selectOption('done');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await expect(page.locator('[data-count="urgent"]')).toHaveText(String(baseline.urgent));
  expect(await page.locator('#record-status option').evaluateAll(options => options.map(option => (option as HTMLOptionElement).value))).toEqual(['open','done']);
  await page.getByRole('button', { name: 'View editing history' }).click();
  await page.getByRole('button', { name: /^Version 1 / }).click();
  await expect(page.getByLabel('Status', { exact: true })).toHaveValue('waiting');
  await expect(page.getByLabel('Status', { exact: true })).toBeDisabled();
  await expect(page.getByLabel('Deadline (UTC)', { exact: true })).toHaveValue('2020-01-01T10:00');
  await page.getByRole('button', { name: 'Back to current version' }).click();
  await expect(page.getByLabel('Status', { exact: true })).toHaveValue('done');
  await page.reload();
  await page.getByRole('button').filter({ has: page.getByText(token, { exact: true }) }).click();
  await page.locator('.organization-fields summary').click();
  await expect(page.getByLabel('Status', { exact: true })).toHaveValue('done');
  await page.getByLabel('Status', { exact: true }).selectOption('open');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await expect(page.locator('#record-status option')).toHaveCount(5);
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Permanently delete', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('permanently deleted');
  await expect(page.getByText(token, { exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
  } finally {
    await page.evaluate(async id => {
      const response = await fetch(`/api/records/${id}`);
      if (response.status === 404) return;
      const record = await response.json();
      const { csrf_token } = await (await fetch('/api/me')).json();
      const deleted = await fetch(`/api/records/${id}`, { method:'DELETE',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf_token},body:JSON.stringify({expected_version:record.version}) });
      if (deleted.status !== 204) throw new Error('Organization fixture cleanup failed');
    },saved.id);
  }
});

test('rejected, failed and delayed filters cannot mix pages or mislabel counts', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.locator('#username').fill(accounts.alice.username);
  await page.locator('#password').fill(accounts.alice.password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('button', { name: 'Apply filters', exact: true })).toBeEnabled();
  const token = `Filter recovery ${Date.now()}`;
  const ids: string[] = await page.evaluate(async token => {
    const { csrf_token } = await (await fetch('/api/me')).json();
    const ids: string[] = [];
    for (let i = 0; i < 22; i++) {
      const response = await fetch('/api/records', { method: 'POST', headers: { 'Content-Type':'application/json', 'X-CSRF-Token':csrf_token }, body:JSON.stringify({ title:token+' '+i }) });
      if (response.status !== 201) throw new Error('Synthetic fixture creation failed');
      ids.push((await response.json()).id);
    }
    return ids;
  }, token);
  try {
    await page.getByLabel('Search your records', { exact:true }).fill(token);
    await page.getByRole('button', { name:'Apply filters', exact:true }).click();
    await expect(page.locator('.record-row')).toHaveCount(20);
    await expect(page.getByRole('button', { name:'Load more records' })).toBeVisible();
    await page.locator('.record-row').first().click();
    const last = ids[ids.length-1];
    await page.evaluate(async id => {
      const { csrf_token } = await (await fetch('/api/me')).json();
      const record = await (await fetch(`/api/records/${id}`)).json();
      const response = await fetch(`/api/records/${id}`, { method:'PUT',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf_token},body:JSON.stringify({title:record.title,expected_version:record.version,record_type:'blocker',status:'waiting',priority:'high',tags:['remote']}) });
      if (!response.ok) throw new Error('Remote classification failed');
    }, last);
    await page.locator('.record-row').first().click();
    await expect(page.locator('.record-row').first().locator('.record-meta')).toHaveText('Blocker · Waiting · High');
    await page.getByLabel('Description', { exact:false }).fill('Unsaved draft survives view failures.');
    await page.locator('.filters summary').click();
    await page.getByLabel('Filter by tag', { exact:true }).fill('bad,tag');
    await page.getByRole('button', { name:'Apply filters', exact:true }).click();
    await expect(page.getByRole('heading', { name:'This view is unavailable.' })).toBeVisible();
    await expect(page.locator('.record-row')).toHaveCount(0);
    await expect(page.locator('[data-count="outstanding"]')).toHaveText('—');
    await expect(page.getByRole('button', { name:'Load more records' })).toHaveCount(0);
    await expect(page.getByLabel('Description', { exact:false })).toHaveValue('Unsaved draft survives view failures.');
    await page.getByLabel('Filter by tag', { exact:true }).fill('');
    await page.getByRole('button', { name:'Apply filters', exact:true }).click();
    await expect(page.locator('.record-row')).toHaveCount(20);
    await page.route(/\/api\/records\?/, route => route.fulfill({status:503,contentType:'application/json',body:'{"detail":"Synthetic unavailable"}'}), {times:1});
    await page.getByRole('button', { name:'Apply filters', exact:true }).click();
    await expect(page.getByRole('heading', { name:'This view is unavailable.' })).toBeVisible();
    await expect(page.locator('[data-count="outstanding"]')).toHaveText('—');
    let release: () => void = () => {};
    let started: () => void = () => {};
    const held = new Promise<void>(resolve => { release = resolve; });
    const fetched = new Promise<void>(resolve => { started = resolve; });
    await page.route(/\/api\/records\?/, async route => {
      started(); await held; await route.continue();
    }, {times:1});
    await page.getByRole('button', { name:'Apply filters', exact:true }).click();
    await fetched;
    await expect(page.getByRole('button', { name:'Save changes',exact:true })).toBeDisabled();
    await expect(page.getByRole('button', { name:'Load more records' })).toHaveCount(0);
    await expect(page.locator('.record-row')).toHaveCount(0);
    await expect(page.locator('[data-count="outstanding"]')).toHaveText('…');
    release();
    await expect(page.locator('.record-row')).toHaveCount(20);
    await expect(page.locator('[data-count="outstanding"]')).toHaveText('22');
    await expect(page.getByLabel('Description', { exact:false })).toHaveValue('Unsaved draft survives view failures.');
    await page.getByLabel('Search your records',{exact:true}).fill('   ');
    const requested = page.waitForRequest(request => new URL(request.url()).pathname === '/api/records' && request.method() === 'GET');
    await page.getByRole('button',{name:'Apply filters',exact:true}).click();
    expect(new URL((await requested).url()).searchParams.has('q')).toBe(false);
    await expect(page.getByRole('button',{name:'Apply filters',exact:true})).toBeEnabled();
  } finally {
    await page.evaluate(async ids => {
      const { csrf_token } = await (await fetch('/api/me')).json();
      for (const id of ids) {
        const existing = await fetch(`/api/records/${id}`);
        if (existing.status === 404) continue;
        const { version } = await existing.json();
        const response = await fetch(`/api/records/${id}`,{method:'DELETE',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf_token},body:JSON.stringify({expected_version:version})});
        if (response.status !== 204) throw new Error('Synthetic fixture cleanup failed');
      }
    },ids);
  }
});
