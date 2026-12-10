const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  for (let i = 0; i < 5; i++) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push({ message: e.message, stack: e.stack }));
    await page.goto('http://127.0.0.1:8720/login', { waitUntil: 'networkidle' });
    await page.locator('input[autocomplete="username"]').fill('qa_admin');
    await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
    await page.locator('button[type="submit"]').click();
    await page.waitForURL('**/transactions');
    await page.evaluate(() => window.localStorage.setItem('bk_access_token', 'invalid-token-for-qa'));
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    console.log('iter', i, 'errors', JSON.stringify(errors), 'url', page.url());
    await ctx.close();
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
