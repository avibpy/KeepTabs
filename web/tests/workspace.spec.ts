import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

const accounts = JSON.parse(readFileSync('../.context/local/test-accounts.json', 'utf8'));

test('trusted TLS, real OIDC, private landing page and revocable logout', async ({ page, context }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.locator('#username').fill(accounts.alice.username);
  await page.locator('#password').fill(accounts.alice.password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('heading', { name: 'Room for what’s on your mind.' })).toBeVisible();
  const session = (await context.cookies()).find(cookie => cookie.name === '__Host-keeptabs-session');
  expect(session?.secure).toBe(true);
  expect(session?.httpOnly).toBe(true);
  expect(session?.sameSite).toBe('Lax');
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
  expect(await page.evaluate(() => Object.keys(sessionStorage))).toEqual([]);
  await page.screenshot({ path: '../.context/slice2-auth-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: '../.context/slice2-auth-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Sign out of workspace' }).click();
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test('logout without a CSRF token leaves the current session active', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.locator('#username').fill(accounts.bob.username);
  await page.locator('#password').fill(accounts.bob.password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('heading', { name: 'Room for what’s on your mind.' })).toBeVisible();
  const status = await page.evaluate(async () => (await fetch('/auth/logout', { method: 'POST' })).status);
  expect(status).toBe(403);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Room for what’s on your mind.' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out of workspace' }).click();
});
