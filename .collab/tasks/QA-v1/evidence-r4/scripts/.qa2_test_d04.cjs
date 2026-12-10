const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const page = await ctx.newPage();
  const errors=[]; page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8720/login', { waitUntil: 'networkidle' });
  await page.locator('input[autocomplete="username"]').fill('qa_admin');
  await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
  await page.locator('button[type="submit"]').click();
  await page.waitForURL('**/dashboard');
  await page.goto('http://127.0.0.1:8720/transactions/32/edit', { waitUntil: 'networkidle' });
  await page.waitForTimeout(800);
  const body=(await page.locator('body').innerText()).replace(/\s+/g,' ');
  console.log(JSON.stringify({fallback: body.includes('当前保留历史分类'), amount: await page.locator('input[placeholder="0.00"]').inputValue(), merchant: await page.locator('input[placeholder="商户或对方名称"]').inputValue(), errors}, null, 2));
  await browser.close();
})().catch(e=>{console.error(e);process.exit(1);});
