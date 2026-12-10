const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await ctx.newPage();
  await page.goto('http://127.0.0.1:8721/login', { waitUntil: 'networkidle' });
  await page.getByRole('button', { name: /配置服务器地址/ }).click();
  await page.locator('input[type="url"]').fill('http://10.0.2.2:8000');
  await page.locator('input[autocomplete="username"]').fill('qa_admin');
  await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(500);
  const alert = await page.getByRole('alert').innerText().catch(()=>null);
  console.log(JSON.stringify({alert, url:page.url()}, null, 2));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
