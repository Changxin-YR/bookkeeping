const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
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
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForTimeout(2000);
  console.log(JSON.stringify(errors, null, 2));
  console.log('URL', page.url());
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
