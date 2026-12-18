import { test as base, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';

export const test = base.extend<{ loginBudget: void }>({
  loginBudget: [async ({}, use) => {
    const seconds = Number(execFileSync('uv',['run','--no-sync','python','-m','tests.browser_rate_budget'],{cwd:'..',env:{...process.env,PYTHONPATH:'src'},encoding:'utf8'}));
    if (!Number.isFinite(seconds) || seconds < 0 || seconds > 61) throw new Error('Invalid local rate budget');
    if (seconds > 0) await new Promise(resolve => setTimeout(resolve,seconds*1000));
    await use();
  },{auto:true,timeout:70000}],
});
export { expect };
