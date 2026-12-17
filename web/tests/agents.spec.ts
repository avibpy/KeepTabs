import { test, expect } from './fixtures';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';

const accounts = JSON.parse(readFileSync('../.context/local/test-accounts.json', 'utf8'));
const settings = JSON.parse(readFileSync('../.context/local/settings.json', 'utf8'));

test('private proposal review, exact disclosure, stale grant and revocation', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  execFileSync('uv', ['run', '--no-sync', 'python', '-m', 'keeptabs.manage', 'enable-mcp', '--issuer', settings.oidc_issuer, '--subject', '11111111-1111-4111-8111-111111111111', '--allow-proposals'], {cwd:'..',env:{...process.env,PYTHONPATH:'src'}});
  await page.goto('/');
  await page.getByRole('button', {name:'Sign in',exact:true}).click();
  await page.locator('#username').fill(accounts.alice.username);
  await page.locator('#password').fill(accounts.alice.password);
  await page.locator('#kc-login').click();
  await expect(page.getByRole('heading',{name:'Room for what’s on your mind.'})).toBeVisible();
  // The signed-out /api/me 401 is expected; application errors after login are not.
  page.on('console', message => { if(message.type()==='error') errors.push(message.text()); });
  const panel = page.locator('details.agent-panel');
  await expect(panel).not.toHaveAttribute('open');
  await panel.locator(':scope > summary').click();
  await expect(panel.getByLabel('Also allow private proposals for browser review')).not.toBeChecked();
  await panel.getByLabel('Configured public client',{exact:true}).selectOption('keeptabs-claude-2-1-351');
  await panel.getByLabel('Also allow private proposals for browser review').check();
  await panel.getByRole('button',{name:'Allow this connection',exact:true}).click();
  await expect(panel.getByRole('status')).toContainText('Connection allowed');
  const proposal = JSON.parse(execFileSync('uv',['run','--no-sync','python','-m','tests.mcp_ui_fixture'],{cwd:'..',env:{...process.env,PYTHONPATH:'src'},encoding:'utf8'}));
  let recordId: string | undefined;
  try {
    await panel.getByRole('button',{name:'Refresh agent access',exact:true}).click();
    const pending = panel.locator('details.proposal').filter({hasText:proposal.title});
    await pending.locator('summary').click();
    await expect(pending.locator('pre')).toContainText('<script>untrusted()</script>');
    await expect(pending.locator('script,img')).toHaveCount(0);
    await expect(page.locator('.record-row').filter({hasText:proposal.title})).toHaveCount(0);
    const accepted = page.waitForResponse(r => r.url().endsWith('/accept') && r.request().method()==='POST');
    await pending.getByRole('button',{name:'Accept private record',exact:true}).click();
    const record = await (await accepted).json(); recordId = record.id;
    await expect(panel.getByRole('status')).toContainText('Accepted privately');
    await expect(page.locator('.record-row').filter({hasText:proposal.title})).toHaveCount(1);
    // Acceptance refreshes the inbox without remounting or duplicating the panel.
    await expect(panel).toHaveCount(1);
    await expect(panel.getByRole('status')).toContainText('Grant the new version separately');
    await panel.getByLabel('Connection',{exact:true}).selectOption({label:'keeptabs-claude-2-1-351 · Read + propose'});
    await panel.getByLabel('Record version',{exact:true}).selectOption(record.id);
    await panel.getByRole('button',{name:'Grant this version',exact:true}).click();
    await expect(panel.getByRole('status')).toContainText('Only this version is granted');
    const granted = panel.locator('.grant-row').filter({hasText:proposal.title});
    await expect(granted).toContainText('Version 1');
    const update = JSON.parse(execFileSync('uv',['run','--no-sync','python','-m','tests.mcp_ui_fixture','update',record.id,'1'],{cwd:'..',env:{...process.env,PYTHONPATH:'src'},encoding:'utf8'}));
    await panel.getByRole('button',{name:'Refresh agent access',exact:true}).click();
    const updateReview = panel.locator('details.proposal').filter({hasText:update.title});
    await updateReview.locator('summary').click();
    await expect(updateReview.getByRole('region',{name:'Current record'})).toContainText(proposal.title);
    await expect(updateReview.getByRole('region',{name:'Current record'})).toContainText('<script>untrusted()</script>');
    await expect(updateReview).toContainText('an empty description clears it');
    await expect(updateReview.getByRole('button',{name:'Accept private update',exact:true})).toBeEnabled();
    await page.locator('.record-row').filter({hasText:proposal.title}).click();
    await expect(page.locator('.source-note')).toContainText('executable identity unverified');
    await page.getByLabel('Title',{exact:false}).fill(proposal.title+' edited');
    await page.getByRole('button',{name:'Save changes',exact:true}).click();
    await panel.getByRole('button',{name:'Refresh agent access',exact:true}).click();
    await expect(granted).toContainText('Stale: unavailable to agent');
    await updateReview.locator('summary').click();
    await updateReview.locator('summary').click();
    await expect(updateReview).toContainText('This proposal is stale');
    await expect(updateReview.getByRole('button',{name:'Accept private update',exact:true})).toBeDisabled();
    await granted.getByRole('button',{name:'Revoke version grant',exact:true}).click();
    await expect(granted).toHaveCount(0);
    await page.setViewportSize({width:390,height:844});
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({path:'../.context/slice4-mobile.png',fullPage:true});
    expect(errors).toEqual([]);
  } finally {
    await page.evaluate(async ({id,proposal}) => {
      const {csrf_token} = await (await fetch('/api/me')).json();
      if (id) {
        const record = await (await fetch(`/api/records/${id}`)).json();
        const response = await fetch(`/api/records/${id}`,{method:'DELETE',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf_token},body:JSON.stringify({expected_version:record.version})});
        if(response.status!==204)throw new Error('Synthetic accepted record cleanup failed');
      } else {
        const response = await fetch(`/api/mcp/proposals/${proposal}`,{method:'DELETE',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf_token},body:JSON.stringify({expected_version:1})});
        if(response.status!==204)throw new Error('Synthetic proposal cleanup failed');
      }
    },{id:recordId,proposal:proposal.id});
  }
  await page.getByRole('button',{name:'Sign out of workspace'}).click();
  await expect(page.getByRole('button',{name:'Sign in',exact:true})).toBeVisible();
  await expect(page.locator('details.agent-panel')).toHaveCount(0);
  await expect(page.getByText(proposal.title,{exact:false})).toHaveCount(0);

});
