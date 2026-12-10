const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto('http://127.0.0.1:8720/login', { waitUntil: 'networkidle' });
  await page.locator('input[autocomplete="username"]').fill('qa_admin');
  await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
  await page.locator('button[type="submit"]').click();
  await page.waitForURL('**/dashboard');
  for (const route of ['dashboard','transactions','imports','budgets','accounts','categories','record']) {
    const errors = [];
    const handler = e => errors.push(e.stack.split('\n').slice(0,4).join(' | '));
    page.on('pageerror', handler);
    await page.evaluate(() => window.localStorage.setItem('bk_access_token', 'invalid-token-for-qa'));
    await page.goto('http://127.0.0.1:8720/' + route, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1500);
    console.log(route, '=>', page.url(), '\n  ', JSON.stringify(errors));
    page.off('pageerror', handler);
    // relogin for next route
    if (page.url().includes('/login')) {
      await page.locator('input[autocomplete="username"]').fill('qa_admin');
      await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
      await page.locator('button[type="submit"]').click();
      await page.waitForURL(/\/(dashboard|transactions)/);
    }
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
