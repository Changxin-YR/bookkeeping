const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage();
  const external = [];
  page.on('request', r => { if (!r.url().startsWith('http://127.0.0.1:8720')) external.push(r.url()); });
  await page.goto('http://127.0.0.1:8720/login?redirect=' + encodeURIComponent('//example.com'), { waitUntil: 'networkidle' });
  await page.locator('input[autocomplete="username"]').fill('qa_admin');
  await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(2000);
  console.log(JSON.stringify({url:page.url(), external}, null, 2));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
