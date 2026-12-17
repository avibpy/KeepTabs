import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const accounts = JSON.parse(readFileSync('../.context/local/test-accounts.json', 'utf8'));
async function login(page: Page, who: 'alice' | 'bob' = 'alice') {
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.locator('#username').fill(accounts[who].username);
  await page.locator('#password').fill(accounts[who].password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('heading', { name: 'Room for what’s on your mind.' })).toBeVisible();
}
async function purge(page: Page) {
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Permanently delete', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Record and all saved versions permanently deleted.');
}

test('capture, immutable history, conflict recovery, archive and permanent deletion', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await login(page);
  const title = `<img src=x onerror=alert(1)><a href="https://invalid.example">Synthetic ${Date.now()}</a>`;
  const hostile = '<script>window.attacked=true</script> https://invalid.example';
  await page.getByLabel('Title', { exact: false }).fill(title);
  await page.getByLabel('Description', { exact: false }).fill(hostile);
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  const row = page.getByRole('button').filter({ has: page.getByText(title, { exact: true }) });
  await expect(row).toBeVisible();
  expect(await page.evaluate(() => 'attacked' in window)).toBe(false);
  await expect(page.locator('.record-row strong').filter({ hasText: title })).toHaveText(title);
  expect(await page.locator('.record-list img, .record-list script, .record-list a').count()).toBe(0);
  expect(await page.locator('.editor a[href="https://invalid.example"]').count()).toBe(0);
  await page.reload();
  await row.click();
  await expect(page.getByLabel('Description', { exact: false })).toHaveValue(hostile);
  await page.getByLabel('Description', { exact: false }).fill('Updated synthetic description.');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await page.getByRole('button', { name: 'View editing history' }).click();
  await page.getByRole('button', { name: /^Version 1 / }).click();
  await expect(page.getByLabel('Description', { exact: false })).toHaveValue(hostile);
  await expect(page.getByLabel('Description', { exact: false })).toHaveAttribute('readonly', '');
  await page.getByRole('button', { name: 'Back to current version' }).click();
  await expect(page.getByLabel('Description', { exact: false })).toHaveValue('Updated synthetic description.');
  // Another tab saves version 3 while this editor still holds version 2.
  const response = await page.evaluate(async (title) => {
    const { csrf_token } = await (await fetch('/api/me')).json();
    const { records } = await (await fetch('/api/records')).json();
    const item = records.find((item: { title: string }) => item.title === title);
    return (await fetch(`/api/records/${item.id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf_token }, body: JSON.stringify({ title, description: 'Changed in another tab.', expected_version: item.version }) })).status;
  }, title);
  expect(response).toBe(200);
  await page.getByLabel('Description', { exact: false }).fill('Draft must survive a conflict.');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('This record changed elsewhere.');
  await expect(page.getByLabel('Description', { exact: false })).toHaveValue('Draft must survive a conflict.');
  await page.getByRole('button', { name:'Apply filters', exact:true }).click();
  await expect(page.getByRole('button', { name:'Reload latest version' })).toBeVisible();
  await expect(page.getByRole('button', { name:'Reload latest version' })).toBeEnabled();
  await page.getByRole('button', { name: 'Reload latest version' }).click();
  await expect(page.getByLabel('Description', { exact: false })).toHaveValue('Changed in another tab.');
  await page.screenshot({ path: '../.context/slice2-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: '../.context/slice2-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Archive record', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Archived. Find it in Archive.');
  await page.getByRole('button', { name: 'Archive', exact: true }).click();
  await row.click();
  await expect(page.getByLabel('Description', { exact: false })).toHaveAttribute('readonly', '');
  await page.getByRole('button', { name: 'View editing history' }).click();
  await expect(page.getByRole('button', { name: /^Version 4 · Archived / })).toBeVisible();
  await purge(page);
  await expect(row).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('records survive logout and a new authenticated browser session', async ({ page, browser }) => {
  await login(page, 'bob');
  const title = `Durable synthetic note ${Date.now()}`;
  await page.getByLabel('Title', { exact: false }).fill(title);
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await page.getByRole('button', { name: 'Sign out of workspace' }).click();
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible();
  const context = await browser.newContext();
  const fresh = await context.newPage();
  await login(fresh, 'bob');
  await fresh.getByRole('button').filter({ has: fresh.getByText(title, { exact: true }) }).click();
  await expect(fresh.getByLabel('Title', { exact: false })).toHaveValue(title);
  expect(await fresh.evaluate(() => Object.keys(localStorage))).toEqual([]);
  expect(await fresh.evaluate(() => Object.keys(sessionStorage))).toEqual([]);
  await purge(fresh);
  await context.close();
});


test('revoked session keeps a draft through fresh OIDC sign-in in another tab', async ({ page }) => {
  await login(page);
  const title = `Draft through reauthentication ${Date.now()}`;
  await page.getByLabel('Title', { exact: false }).fill(title);
  await page.getByLabel('Description', { exact: false }).fill('Unsaved synthetic draft.');
  const settings = JSON.parse(readFileSync('../.context/local/settings.json', 'utf8'));
  execFileSync('uv', ['run', '--no-sync', 'python', '-m', 'keeptabs.manage', 'revoke-sessions', '--issuer', settings.oidc_issuer, '--subject', '11111111-1111-4111-8111-111111111111'], { cwd: '..', env: { ...process.env, PYTHONPATH: 'src' }, stdio: 'pipe' });
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Sign in again');
  await expect(page.getByLabel('Title', { exact: false })).toHaveValue(title);
  const popupPromise = page.waitForEvent('popup');
  await page.getByRole('link', { name: 'Sign in in a new tab' }).click();
  const popup = await popupPromise;
  await popup.getByRole('button', { name: 'Sign in', exact: true }).click();
  await popup.locator('#password').waitFor();
  if (await popup.locator('#username').isVisible()) await popup.locator('#username').fill(accounts.alice.username);
  await popup.locator('#password').fill(accounts.alice.password);
  await popup.locator('#kc-login').click();
  await expect(popup.getByRole('heading', { name: 'Room for what’s on your mind.' })).toBeVisible();
  await page.getByRole('button', { name: 'I’ve signed in — continue' }).click();
  await expect(page.getByRole('status')).toHaveText('Session refreshed. Your draft is ready.');
  await expect(page.getByLabel('Description', { exact: false })).toHaveValue('Unsaved synthetic draft.');
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await purge(page);
  await popup.close();
});

test('CSRF rotation preserves drafts and a changed account cannot render into a stale workspace', async ({ page, browser }) => {
  await login(page);
  const title = `Draft through token rotation ${Date.now()}`;
  await page.getByLabel('Title', { exact: false }).fill(title);
  const freshContext = await browser.newContext();
  const fresh = await freshContext.newPage();
  await login(fresh);
  await page.context().addCookies((await freshContext.cookies()).filter(cookie => cookie.name === '__Host-keeptabs-session'));
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('sign-in may have changed');
  await expect(page.getByLabel('Title', { exact: false })).toHaveValue(title);
  await page.getByRole('button', { name: 'I’ve signed in — continue' }).click();
  await expect(page.getByRole('status')).toHaveText('Session refreshed. Your draft is ready.');
  await expect(page.getByLabel('Title', { exact: false })).toHaveValue(title);
  await page.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Saved to your inbox.');
  await purge(page);
  const bobContext = await browser.newContext();
  const bob = await bobContext.newPage();
  await login(bob, 'bob');
  const bobTitle = `Bob workspace sentinel ${Date.now()}`;
  await bob.getByLabel('Title', { exact: false }).fill(bobTitle);
  await bob.getByRole('button', { name: 'Add to inbox', exact: true }).click();
  await expect(bob.getByRole('status')).toHaveText('Saved to your inbox.');
  await page.context().addCookies((await bobContext.cookies()).filter(cookie => cookie.name === '__Host-keeptabs-session'));
  await page.getByRole('button', { name: 'Archive', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('signed-in account changed');
  await page.getByRole('button', { name: 'Inbox', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('signed-in account changed');
  await expect(page.getByText(bobTitle, { exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'I’ve signed in — continue' }).click();
  await expect(page.getByText(bobTitle, { exact: true })).toBeVisible();
  await expect(page.getByLabel('Title', { exact: false })).toHaveValue('');
  await page.getByRole('button').filter({ has: page.getByText(bobTitle, { exact: true }) }).click();
  await purge(page);
  await freshContext.close();
  await bobContext.close();
});
