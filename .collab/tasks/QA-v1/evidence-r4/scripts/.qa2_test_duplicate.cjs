const { chromium } = require('playwright-core');
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('http://127.0.0.1:8720/login', { waitUntil: 'networkidle' });
  await page.locator('input[autocomplete="username"]').fill('qa_admin');
  await page.locator('input[autocomplete="current-password"]').fill('QaPassw0rd!2026');
  await page.locator('button[type="submit"]').click();
  await page.waitForURL('**/dashboard');
  await page.locator('a[href="/record"]').first().click();
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(800);
  await page.locator('input[placeholder="0.00"]').fill('11.11');
  await page.locator('input[placeholder="商户或对方名称"]').fill('R3-06复核');
  await page.route('**/api/v1/accounts?include_archived=false', route => route.abort('failed'));
  await page.getByRole('button', { name: '保存' }).click();
  await page.waitForTimeout(2000);
  const urlAfter = page.url();
  const bodyAfter = (await page.locator('body').innerText()).replace(/\s+/g,' ');
  await page.unroute('**/api/v1/accounts?include_archived=false');
  const login = await fetch('http://127.0.0.1:18001/api/v1/auth/login', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'qa_admin',password:'QaPassw0rd!2026'})});
  const token=(await login.json()).access_token;
  const r = await fetch('http://127.0.0.1:18001/api/v1/transactions?keyword='+encodeURIComponent('R3-06复核')+'&page_size=10',{headers:{Authorization:'Bearer '+token}});
  const data=await r.json();
  console.log(JSON.stringify({urlAfter, onRecord: bodyAfter.includes('金额（元）'), countAfterFirst:data.total, errors}, null, 2));
  // if still record, retry to see duplicate
  if (urlAfter.includes('/record')) {
    await page.getByRole('button', { name: '保存' }).click();
    await page.waitForTimeout(1500);
    const r2 = await fetch('http://127.0.0.1:18001/api/v1/transactions?keyword='+encodeURIComponent('R3-06复核')+'&page_size=10',{headers:{Authorization:'Bearer '+token}});
    console.log('after retry', (await r2.json()).total);
  }
  for (const item of data.items) await fetch('http://127.0.0.1:18001/api/v1/transactions/'+item.id,{method:'DELETE',headers:{Authorization:'Bearer '+token}});
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
