const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage();
  await page.goto('http://127.0.0.1:8720/login?redirect='+encodeURIComponent('//example.com'), { waitUntil: 'networkidle' });
  await page.locator('input[autocomplete="username"]').fill('qa_admin');
  await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(1200);
  console.log('redirect url', page.url(), 'hasMain', (await page.locator('main').innerText()).length>0);
  await page.goto('http://127.0.0.1:8720/not-a-real-page', { waitUntil: 'networkidle' });
  await page.waitForTimeout(800);
  console.log('404 url', page.url(), 'hasMain', (await page.locator('main').innerText()).length>0);
  await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
