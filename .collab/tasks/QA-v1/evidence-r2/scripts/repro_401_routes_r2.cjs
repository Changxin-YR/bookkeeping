const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  for (const route of ['dashboard','transactions','imports']) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto('http://127.0.0.1:8720/login', { waitUntil: 'networkidle' });
    await page.evaluate(() => window.localStorage.setItem('bk_access_token', 'invalid-token-for-qa'));
    await page.goto('http://127.0.0.1:8720/' + route, { waitUntil: 'networkidle' });
    await page.waitForTimeout(1500);
    console.log(route, 'url=' + page.url(), 'errors=' + JSON.stringify(errors));
    await ctx.close();
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
