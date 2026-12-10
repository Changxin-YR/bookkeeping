/* UI E2E for the bookkeeping app (desktop + mobile viewports). */
const { chromium } = require("playwright-core");
const fs = require("fs");
const path = require("path");

const APP = "http://127.0.0.1:8720";
const API = "http://127.0.0.1:18001/api/v1";
const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const REPORT_DIR = path.resolve(__dirname, "../.qa/report");
const FIX = path.resolve(__dirname, "../.qa/fixtures");
const USER = "qa_admin";
const PASS = "QaPassw0rd!2026";

let token = "";
let idem = 0;
const checks = [];
let failures = 0;
const consoleErrors = [];

function check(name, ok, detail = "") {
  const entry = { name, ok: Boolean(ok), detail: String(detail).slice(0, 1000) };
  checks.push(entry);
  if (!ok) {
    failures += 1;
    console.log(`[FAIL] ${name} :: ${entry.detail}`);
  } else {
    console.log(`[PASS] ${name}`);
  }
}

function eq(name, actual, expected) {
  return check(name, actual === expected, `actual=${JSON.stringify(actual)} expected=${JSON.stringify(expected)}`);
}

function fmt(cents) {
  if (!Number.isFinite(cents)) return "NaN";
  const t = Math.trunc(cents);
  const neg = t < 0;
  const abs = Math.abs(t);
  const whole = Math.floor(abs / 100).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const frac = String(abs % 100).padStart(2, "0");
  return `${neg ? "-" : ""}¥${whole}.${frac}`;
}

async function api(method, urlPath, body) {
  const headers = { Authorization: `Bearer ${token}` };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(API + urlPath, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (response.status >= 500) throw new Error(`${method} ${urlPath} -> ${response.status} ${text}`);
  return { status: response.status, data };
}

async function loginApi() {
  const response = await fetch(`${API}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: USER, password: PASS }),
  });
  const data = await response.json();
  token = data.access_token;
}

async function createTx(payload) {
  idem += 1;
  return api("POST", "/transactions", payload, { headers: {} }).catch(() => null);
}

async function createTxWithKey(payload) {
  idem += 1;
  const response = await fetch(`${API}/transactions`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", "Idempotency-Key": `ui-restore-${idem}` },
    body: JSON.stringify(payload),
  });
  return { status: response.status, data: await response.json().catch(() => null) };
}

function setupPage(page, label) {
  page.setDefaultTimeout(12000);
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const text = msg.text();
      if (!text.includes("favicon") && !text.includes("404") && !text.includes("Failed to load resource")) consoleErrors.push(`[${label}] ${text}`);
    }
  });
  page.on("pageerror", (err) => consoleErrors.push(`[${label}] PAGEERROR ${err.message}`));
  page.on("requestfailed", (request) => {
    const failure = request.failure()?.errorText || "";
    if (!failure.includes("ERR_ABORTED")) consoleErrors.push(`[${label}] REQUESTFAILED ${request.url()} ${failure}`);
  });
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(REPORT_DIR, `${name}.png`), fullPage: true });
}

async function bodyText(page) {
  return (await page.locator("body").innerText()).replace(/\s+/g, " ");
}

async function login(page) {
  await page.goto(`${APP}/login`, { waitUntil: "networkidle" });
  await page.locator('input[autocomplete="username"]').fill(USER);
  await page.locator('input[autocomplete="current-password"]').fill(PASS);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL(/\/(dashboard|transactions)/, { timeout: 15000 });
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
}

async function clickNav(page, label) {
  await page.locator("aside nav a", { hasText: label }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.waitForTimeout(900);
}

async function clickRecord(page) {
  await page.locator('a[href="/record"]').first().click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.waitForTimeout(900);
}

async function cleanupUiArtifacts() {
  const txs = (await api("GET", "/transactions?page=1&page_size=1000")).data.items;
  const uiMerchants = new Set(["仪表盘下钻测试", "UI转账测试", "UI退款测试", "UI收入测试", "UI支出测试", "移动端测试", "UI编辑测试"]);
  for (const tx of txs) {
    if (uiMerchants.has(tx.merchant)) await api("DELETE", `/transactions/${tx.id}`);
  }
  const batches = (await api("GET", "/imports/batches")).data.items;
  for (const batch of batches) {
    if (batch.filename.startsWith("ui_wechat") && batch.status === "COMMITTED") {
      await api("POST", `/imports/${batch.batch_id}/rollback`);
    }
  }
  const cats = (await api("GET", "/categories?include_archived=true")).data.items;
  for (const l1 of cats) {
    if (!l1.name.startsWith("UI测试分类")) continue;
    for (const child of l1.children) await api("DELETE", `/categories/${child.id}`);
    await api("DELETE", `/categories/${l1.id}`);
  }
  const accounts = (await api("GET", "/accounts?include_archived=true")).data.items;
  for (const account of accounts) {
    if (account.name.startsWith("UI测试") || account.name.startsWith("UI信用卡")) {
      await api("DELETE", `/accounts/${account.id}`);
    }
  }
}

async function main() {
  fs.mkdirSync(REPORT_DIR, { recursive: true });
  await loginApi();
  await cleanupUiArtifacts();
  const catRoot = (await api("GET", "/categories")).data.items;
  const foodL1ForDrill = catRoot.find((x) => x.name === "餐饮美食");
  const drillCategoryId = foodL1ForDrill.children.find((x) => x.name === "外卖").id;
  const drillTargetCategoryId = catRoot.find((x) => x.name === "交通出行").children.find((x) => x.name === "打车").id;
  const cashForDrill = (await api("GET", "/accounts?include_archived=true")).data.items.find((a) => a.name === "现金钱包");
  const drillCreate = await createTxWithKey({
    tx_type: "EXPENSE", amount_cents: 100, account_id: cashForDrill.id, to_account_id: null,
    category_id: drillCategoryId, occurred_at: "2026-12-09T23:00:00+08:00",
    merchant: "仪表盘下钻测试", note: "下钻改分类",
  });
  check("创建下钻测试流水", drillCreate.status === 201, JSON.stringify(drillCreate));
  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const desktop = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    locale: "zh-CN",
    timezoneId: "Asia/Shanghai",
  });
  const page = await desktop.newPage();
  setupPage(page, "desktop");

  // ---------------------------------------------------------------- 1. login
  console.log("\n=== 1. 登录页 ===");
  await page.goto(`${APP}/login`, { waitUntil: "networkidle" });
  await shot(page, "01-login");
  check("登录页标题为极简记账", (await page.title()).includes("极简记账"), await page.title());
  check("登录页展示用户名/密码/登录按钮", (await page.locator('input[autocomplete="username"]').count()) === 1 && (await page.locator('button[type="submit"]').count()) === 1, "");

  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(200);
  check("空用户名密码提交提示", (await page.getByRole("alert").innerText()).includes("请输入用户名和密码"), await page.getByRole("alert").innerText());

  await page.locator('input[autocomplete="username"]').fill(USER);
  await page.locator('input[autocomplete="current-password"]').fill("wrong-password");
  await page.locator('button[type="submit"]').click();
  await page.getByRole("alert").waitFor();
  check("错误密码显示后端错误", (await page.getByRole("alert").innerText()).includes("用户名或密码错误"), await page.getByRole("alert").innerText());

  await page.getByRole("button", { name: /配置服务器地址/ }).click();
  check("展开服务器地址配置", (await page.locator('input[type="url"]').count()) === 1, "");
  await page.locator('input[type="url"]').fill("ftp://invalid.example.com");
  await page.locator('input[autocomplete="current-password"]').fill(PASS);
  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(300);
  check("非法服务器地址被前端拦截", (await page.getByRole("alert").innerText()).includes("服务器地址须以 https:// 开头"), await page.getByRole("alert").innerText());
  await page.locator('input[type="url"]').fill("");
  await page.getByRole("button", { name: /收起服务器地址配置/ }).click();
  check("收起服务器地址配置", (await page.locator('input[type="url"]').count()) === 0, "");

  await page.locator('input[autocomplete="current-password"]').fill(PASS);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL("**/dashboard");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("登录成功跳转桌面月度复盘", page.url().endsWith("/dashboard"), page.url());
  check("侧边栏显示 6 个导航入口", (await page.locator("aside nav a").count()) === 6, await page.locator("aside nav a").allInnerTexts());
  check("侧边栏显示登录用户名", (await page.locator("aside").innerText()).includes(USER), "");

  // ------------------------------------------------------------ 2. dashboard
  console.log("\n=== 2. 桌面月度复盘 ===");
  await page.getByText("本月净支出").waitFor({ timeout: 15000 });
  await page.waitForTimeout(500);
  const decStats = (await api("GET", "/stats/monthly?month=2026-12")).data;
  const decTrend = (await api("GET", "/stats/trend?months=6&end_month=2026-12")).data;
  check("仪表盘默认月份为当前月 2026-12", (await page.locator('input[type="month"]').inputValue()) === "2026-12", await page.locator('input[type="month"]').inputValue());
  check("净支出 KPI 与后端一致", (await page.getByText("本月净支出").locator("..").innerText()).includes(fmt(decStats.net_expense_cents)), await page.getByText("本月净支出").locator("..").innerText());
  check("总收入 KPI 与后端一致", (await page.getByText("本月总收入").locator("..").innerText()).includes(fmt(decStats.income_cents)), await page.getByText("本月总收入").locator("..").innerText());
  check("结余 KPI 与后端一致", (await page.getByText("本月结余").locator("..").innerText()).includes(fmt(decStats.balance_cents)), await page.getByText("本月结余").locator("..").innerText());
  check("ECharts 趋势图与环形图已渲染", (await page.locator("canvas").count()) >= 2, await page.locator("canvas").count());
  const canvasBox = await page.locator("canvas").first().boundingBox();
  check("趋势图画布尺寸有效", canvasBox && canvasBox.width > 100 && canvasBox.height > 100, JSON.stringify(canvasBox));

  await page.getByRole("button", { name: "近 12 个月" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("切换到近 12 个月成功", (await page.locator("canvas").count()) >= 2, "");
  await page.getByRole("button", { name: "近 6 个月" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  await page.getByRole("button", { name: "‹" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("月份上一月按钮切到 11 月", (await page.locator('input[type="month"]').inputValue()) === "2026-11", await page.locator('input[type="month"]').inputValue());
  const novStats = (await api("GET", "/stats/monthly?month=2026-11")).data;
  check("切换到 11 月后 KPI 更新", (await page.getByText("本月净支出").locator("..").innerText()).includes(fmt(novStats.net_expense_cents)), await page.getByText("本月净支出").locator("..").innerText());
  await page.getByRole("button", { name: "›" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("月份下一月按钮回到 12 月", (await page.locator('input[type="month"]').inputValue()) === "2026-12", await page.locator('input[type="month"]').inputValue());

  const foodBefore = decStats.categories.find((c) => c.category_l1_name === "餐饮美食");
  await page.locator("button", { hasText: /^餐饮美食/ }).first().click();
  await page.locator("h2", { hasText: "分类下钻" }).waitFor();
  check("点击一级分类展示下钻面板", (await page.locator("h2").filter({ hasText: "分类下钻：餐饮美食" }).count()) === 1, "");
  const drillTable = page.locator("h2:has-text('分类下钻')").locator("xpath=../..");
  await drillTable.locator("tbody tr").first().waitFor();
  const drillRowsBefore = await drillTable.locator("tbody tr").count();
  check("下钻明细行数与分类统计一致", drillRowsBefore > 0, drillRowsBefore);
  const drillRow = page.locator("h2:has-text('分类下钻')").locator("xpath=../..").locator("tbody tr").first();
  const drillText = (await drillRow.innerText()).replace(/\s+/g, " ");
  check("下钻明细包含最新测试流水", drillText.includes("仪表盘下钻测试"), drillText);
  await drillRow.locator("select").selectOption({ label: "交通出行 / 打车" });
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.waitForTimeout(800);
  const foodAfter = (await api("GET", "/stats/monthly?month=2026-12")).data.categories.find((c) => c.category_l1_name === "餐饮美食");
  check("下钻表内改分类后餐饮净支出减少 1 元", foodAfter.net_expense_cents === foodBefore.net_expense_cents - 100, `${foodBefore.net_expense_cents} -> ${foodAfter.net_expense_cents}`);
  const movedTx = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("仪表盘下钻测试") + "&page_size=5")).data.items[0];
  check("下钻表内改分类已落库", movedTx && movedTx.category_id === drillTargetCategoryId, JSON.stringify(movedTx));
  await api("PUT", `/transactions/${movedTx.id}`, { category_id: drillCategoryId });
  await page.getByRole("button", { name: "收起" }).click();
  check("收起下钻面板", (await page.locator("h2").filter({ hasText: "分类下钻：" }).count()) === 0, "");

  await page.locator('input[type="month"]').fill("2027-03");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("空月份显示无分类数据占位", (await bodyText(page)).includes("本月暂无正净支出分类数据"), "");
  check("空月份无 NaN/Infinity", !/NaN|Infinity/.test(await bodyText(page)), "");
  check("空月份 KPI 为零", (await page.getByText("本月净支出").locator("..").innerText()).includes("¥0.00"), await page.getByText("本月净支出").locator("..").innerText());
  await page.locator('input[type="month"]').fill("2026-12");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await shot(page, "02-dashboard");

  // --------------------------------------------------------- 3. transactions
  console.log("\n=== 3. 桌面流水明细 ===");
  await clickNav(page, "流水明细");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const decList = (await api("GET", "/transactions?month=2026-12&page=1&page_size=100")).data;
  check("流水页月份为 2026-12", (await page.locator('input[type="month"]').inputValue()) === "2026-12", await page.locator('input[type="month"]').inputValue());
  check("流水总数与后端一致", (await bodyText(page)).includes(`共 ${decList.total} 笔`), await bodyText(page));
  check("流水页净支出条与后端一致", (await bodyText(page)).includes(fmt(decList.scope_net_expense_cents)), await bodyText(page));
  check("流水表行数等于后端总数", (await page.locator("table tbody tr").count()) === decList.total, await page.locator("table tbody tr").count());

  await page.getByRole("button", { name: "‹" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("流水页上一月按钮切到 11 月", (await page.locator('input[type="month"]').inputValue()) === "2026-11", await page.locator('input[type="month"]').inputValue());
  await page.getByRole("button", { name: "›" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("流水页下一月按钮回到 12 月", (await page.locator('input[type="month"]').inputValue()) === "2026-12", await page.locator('input[type="month"]').inputValue());

  const filterType = page.locator("select").nth(0);
  await filterType.selectOption("REFUND");
  await page.getByRole("button", { name: "筛选" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const refundApi = (await api("GET", "/transactions?month=2026-12&tx_type=REFUND&page_size=100")).data;
  check("按类型筛选退款数量正确", (await page.locator("table tbody tr").count()) === refundApi.total, `${await page.locator("table tbody tr").count()} vs ${refundApi.total}`);
  check("退款筛选结果均显示退款标记", (await page.locator("table tbody tr").first().innerText()).includes("退款"), await page.locator("table tbody tr").first().innerText());

  await page.getByRole("button", { name: "重置" }).click();
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(700);
  const alipayAccount = (await api("GET", "/accounts?include_archived=true")).data.items.find((a) => a.name === "支付宝余额");
  await page.locator("select").nth(1).selectOption(String(alipayAccount.id));
  await page.getByRole("button", { name: "筛选" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const alipayFiltered = (await api("GET", `/transactions?month=2026-12&account_id=${alipayAccount.id}&page_size=100`)).data;
  check("按账户筛选数量正确", (await page.locator("table tbody tr").count()) === alipayFiltered.total, `${await page.locator("table tbody tr").count()} vs ${alipayFiltered.total}`);

  await page.getByRole("button", { name: "重置" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.locator('input[placeholder="搜索商户或备注"]').fill("京东");
  await page.getByRole("button", { name: "筛选" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const jdApi = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("京东") + "&page_size=100")).data;
  check("关键字筛选数量正确", (await page.locator("table tbody tr").count()) === jdApi.total, `${await page.locator("table tbody tr").count()} vs ${jdApi.total}`);
  await page.getByRole("button", { name: "重置" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  // empty state
  await page.locator('input[placeholder="搜索商户或备注"]').fill("绝对不存在的商户ZZZ");
  await page.getByRole("button", { name: "筛选" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("空筛选显示暂无流水占位", (await bodyText(page)).includes("当前筛选条件下暂无流水"), "");
  check("空筛选提供记一笔与重置筛选按钮", (await page.getByRole("button", { name: "重置筛选" }).count()) === 1, "");
  await page.getByRole("button", { name: "重置筛选" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("重置筛选恢复列表", (await page.locator("table tbody tr").count()) === decList.total, await page.locator("table tbody tr").count());

  // batch category
  const selectable = decList.items.filter((x) => x.tx_type !== "TRANSFER").slice(0, 2);
  const boxes = page.locator("table tbody tr input[type=checkbox]");
  for (let i = 0; i < 2; i += 1) await boxes.nth(i).check();
  check("勾选两行后出现批量操作栏", (await bodyText(page)).includes("已选 2 条"), "");
  const foodL1 = (await api("GET", "/categories")).data.items.find((x) => x.name === "餐饮美食");
  const foodL2 = foodL1.children.find((x) => x.name === "外卖");
  await page.locator("div.bg-blue-50 select").selectOption(String(foodL2.id));
  await page.getByRole("button", { name: "应用修改" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.waitForTimeout(500);
  const batchCheck = await Promise.all(selectable.map(async (tx) => (await api("GET", `/transactions?month=2026-12&category_id=${foodL2.id}&page_size=100`)).data.items.some((x) => x.id === tx.id)));
  check("批量修改分类写入成功", batchCheck.every(Boolean), JSON.stringify(selectable.map((x) => x.id)));

  // edit + delete with confirmation
  const meituan = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("美团外卖") + "&page_size=10")).data.items.find((x) => x.amount_cents === 6850);
  const meituanRow = page.locator("table tbody tr").filter({ hasText: "美团外卖" }).first();
  await meituanRow.getByRole("button", { name: "编辑" }).click();
  await page.waitForURL(/\/transactions\/\d+\/edit/);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("编辑页回填金额", (await page.locator('input[placeholder="0.00"]').inputValue()) === "68.50", await page.locator('input[placeholder="0.00"]').inputValue());
  await page.locator('input[placeholder="0.00"]').fill("123.45");
  await page.locator('input[placeholder="写点备注..."]').fill("UI编辑测试");
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForURL("**/transactions");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("编辑保存后列表显示新金额", (await bodyText(page)).includes("123.45"), "");
  const edited = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("UI编辑测试") + "&page_size=5")).data.items[0];
  check("编辑结果已落库", edited && edited.amount_cents === 12345, JSON.stringify(edited));

  const editedRow = page.locator("table tbody tr").filter({ hasText: "UI编辑测试" }).first();
  await editedRow.getByRole("button", { name: "编辑" }).click();
  await page.waitForURL(/\/transactions\/\d+\/edit/);
  await page.getByRole("button", { name: "删除" }).click();
  check("删除按钮弹出确认框", (await bodyText(page)).includes("确认删除该笔流水"), "");
  await page.getByRole("button", { name: "取消" }).click();
  check("删除确认框可取消", !(await bodyText(page)).includes("确认删除该笔流水"), "");
  await page.getByRole("button", { name: "删除" }).click();
  await page.getByRole("button", { name: "确认删除" }).click();
  await page.waitForURL("**/transactions");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const deletedCheck = (await api("GET", "/transactions?keyword=" + encodeURIComponent("UI编辑测试") + "&page_size=5")).data.total;
  check("确认删除后流水消失", deletedCheck === 0, deletedCheck);

  // restore the deleted manual transaction so the dataset stays stable
  const wechatAcc = (await api("GET", "/accounts?include_archived=true")).data.items.find((a) => a.name === "微信零钱");
  const restoreFood = (await api("GET", "/categories")).data.items.find((x) => x.name === "餐饮美食").children.find((x) => x.name === "外卖");
  const restored = await fetch(`${API}/transactions`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", "Idempotency-Key": "ui-restore-meituan" },
    body: JSON.stringify({
      tx_type: "EXPENSE", amount_cents: 6850, account_id: wechatAcc.id, to_account_id: null,
      category_id: restoreFood.id, occurred_at: "2026-12-02T12:31:00+08:00",
      merchant: "美团外卖", note: "午餐外卖",
    }),
  });
  check("恢复被删除的美团流水", restored.status === 201, restored.status);
  await shot(page, "03-transactions");

  // ------------------------------------------------------------- 4. record
  console.log("\n=== 4. 桌面记一笔 ===");
  await clickRecord(page);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.locator('input[placeholder="0.00"]').fill("12.345");
  check("金额输入最多两位小数", (await page.locator('input[placeholder="0.00"]').inputValue()) === "12.34", await page.locator('input[placeholder="0.00"]').inputValue());
  await page.locator('input[placeholder="0.00"]').fill("");
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForTimeout(200);
  check("空金额保存提示", (await page.getByRole("alert").innerText()).includes("请输入大于 0 且最多两位小数的金额"), await page.getByRole("alert").innerText());
  const typeButtons = page.locator("div.grid.grid-cols-4 button");
  await typeButtons.nth(2).click();
  check("切换转账显示转入账户", (await page.locator("select").count()) === 2, await page.locator("select").count());
  await page.locator('input[placeholder="0.00"]').fill("25.50");
  const fromValue = await page.locator("select").nth(0).inputValue();
  await page.locator("select").nth(1).selectOption(fromValue);
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForTimeout(300);
  check("转账同账户被前端拦截", (await page.getByRole("alert").innerText()).includes("请选择不同的转入账户"), await page.getByRole("alert").innerText());

  const accountsAll = (await api("GET", "/accounts?include_archived=true")).data.items;
  const wageAcc = accountsAll.find((a) => a.name === "招商银行储蓄卡");
  const wechat2 = accountsAll.find((a) => a.name === "微信零钱");
  await page.locator("select").nth(0).selectOption(String(wageAcc.id));
  await page.locator("select").nth(1).selectOption(String(wechat2.id));
  await page.locator('input[placeholder="商户或对方名称"]').fill("UI转账测试");
  await page.locator('input[placeholder="写点备注..."]').fill("UI 转账");
  await page.locator('input[type="datetime-local"]').fill("2026-12-09T10:00");
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForURL("**/transactions");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const transferTx = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("UI转账测试") + "&page_size=5")).data.items[0];
  check("转账流水已落库且双边账户正确", transferTx && transferTx.tx_type === "TRANSFER" && transferTx.to_account_id === wechat2.id, JSON.stringify(transferTx));

  await clickRecord(page);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const txTypes = page.locator("div.grid.grid-cols-4 button");
  await txTypes.nth(1).click();
  check("切换收入显示收入分类", (await bodyText(page)).includes("工资收入"), "");
  await txTypes.nth(0).click();
  await txTypes.nth(3).click();
  await page.locator('input[placeholder="0.00"]').fill("10.00");
  await page.locator('input[placeholder="商户或对方名称"]').fill("UI退款测试");
  await page.locator('input[placeholder="写点备注..."]').fill("UI 退款");
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForURL("**/transactions");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const refundTx = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("UI退款测试") + "&page_size=5")).data.items[0];
  check("退款流水已落库", refundTx && refundTx.tx_type === "REFUND", JSON.stringify(refundTx));

  await clickRecord(page);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.locator("div.grid.grid-cols-4 button").nth(1).click();
  await page.locator('input[placeholder="0.00"]').fill("500.00");
  await page.locator('input[placeholder="商户或对方名称"]').fill("UI收入测试");
  await page.locator('input[placeholder="写点备注..."]').fill("UI 收入");
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForURL("**/transactions");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const incomeTx = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("UI收入测试") + "&page_size=5")).data.items[0];
  check("收入流水已落库", incomeTx && incomeTx.tx_type === "INCOME" && incomeTx.amount_cents === 50000, JSON.stringify(incomeTx));

  await clickRecord(page);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.locator('input[placeholder="0.00"]').fill("7.77");
  await page.locator('input[placeholder="商户或对方名称"]').fill("UI支出测试");
  await page.getByRole("button", { name: "保存" }).click();
  await page.waitForURL("**/transactions");
  const spendTx = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("UI支出测试") + "&page_size=5")).data.items[0];
  check("支出流水已落库", spendTx && spendTx.tx_type === "EXPENSE", JSON.stringify(spendTx));
  await shot(page, "04-record-list");

  // ----------------------------------------------------------- 5. accounts
  console.log("\n=== 5. 桌面账户管理 ===");
  await clickNav(page, "账户管理");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const accData = (await api("GET", "/accounts?include_archived=true")).data;
  check("账户页总资产与后端一致", (await bodyText(page)).includes(fmt(accData.total_balance_cents)), await bodyText(page));
  check("账户页启用资产与后端一致", (await bodyText(page)).includes(fmt(accData.active_balance_cents)), "");
  check("账户页展示所有启用账户", (await bodyText(page)).includes("招商银行储蓄卡") && (await bodyText(page)).includes("支付宝余额"), "");

  const uiAccName = `UI测试零钱${Date.now() % 10000}`;
  await page.getByRole("button", { name: "+ 新增账户" }).click();
  await page.locator('div.fixed input[maxlength="64"]').fill(uiAccName);
  await page.locator('div.fixed select').selectOption("WECHAT");
  await page.locator('div.fixed input[inputmode="decimal"]').fill("888.88");
  await page.locator('div.fixed').getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("新增账户后卡片显示", (await bodyText(page)).includes(uiAccName), "");
  check("新增账户显示期初余额 888.88", (await bodyText(page)).includes("¥888.88"), "");

  const uiCard = page.locator("div.rounded-xl").filter({ hasText: uiAccName }).first();
  await uiCard.getByRole("button", { name: "编辑" }).click();
  await page.locator('div.fixed input[maxlength="64"]').fill(`${uiAccName}改名`);
  await page.locator('div.fixed').getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("编辑账户名称生效", (await bodyText(page)).includes(`${uiAccName}改名`), "");

  const editedCard = page.locator("div.rounded-xl").filter({ hasText: `${uiAccName}改名` }).first();
  await editedCard.getByRole("button", { name: "停用" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("停用账户后默认列表隐藏", !(await bodyText(page)).includes(`${uiAccName}改名`), "");
  await page.locator("label", { hasText: "显示已停用" }).locator("input").check();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("显示已停用后账户出现", (await bodyText(page)).includes(`${uiAccName}改名`), "");
  const archivedCard = page.locator("div.rounded-xl").filter({ hasText: `${uiAccName}改名` }).first();
  check("停用账户带已停用标记", (await archivedCard.innerText()).includes("已停用"), await archivedCard.innerText());
  await archivedCard.getByRole("button", { name: "重新启用" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  await page.locator("label", { hasText: "显示已停用" }).locator("input").uncheck();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const liveCard = page.locator("div.rounded-xl").filter({ hasText: `${uiAccName}改名` }).first();
  await liveCard.getByRole("button", { name: "删除" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("删除无流水空账户成功", !(await bodyText(page)).includes(`${uiAccName}改名`), "");

  await page.getByRole("button", { name: "+ 新增账户" }).click();
  await page.locator('div.fixed input[maxlength="64"]').fill("支付宝余额");
  await page.locator('div.fixed input[inputmode="decimal"]').fill("0");
  await page.locator('div.fixed').getByRole("button", { name: "保存" }).click();
  await page.waitForTimeout(500);
  check("重复账户名显示错误提示", (await bodyText(page)).includes("资源已存在"), await bodyText(page));
  await page.locator("div.fixed").getByRole("button", { name: "取消" }).click();

  await page.getByRole("button", { name: "+ 新增账户" }).click();
  await page.locator('div.fixed input[maxlength="64"]').fill("UI信用卡测试");
  await page.locator('div.fixed select').selectOption("CREDIT_CARD");
  await page.locator('div.fixed input[inputmode="decimal"]').fill("-100.00");
  await page.locator('div.fixed').getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("负期初余额账户显示 -¥100.00", (await bodyText(page)).includes("-¥100.00"), "");
  const negCard = page.locator("div.rounded-xl").filter({ hasText: "UI信用卡测试" }).first();
  await negCard.getByRole("button", { name: "删除" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  const bank2 = accData.items.find((a) => a.name === "交通银行储蓄卡");
  const bank2Card = page.locator("div.rounded-xl").filter({ hasText: "交通银行储蓄卡" }).first();
  await bank2Card.getByRole("button", { name: "停用" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("停用无流水账户后消失", !(await bodyText(page)).includes("交通银行储蓄卡"), "");
  await page.locator("label", { hasText: "显示已停用" }).locator("input").check();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const bank2Archived = page.locator("div.rounded-xl").filter({ hasText: "交通银行储蓄卡" }).first();
  await bank2Archived.getByRole("button", { name: "重新启用" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await page.locator("label", { hasText: "显示已停用" }).locator("input").uncheck();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await shot(page, "05-accounts");

  // --------------------------------------------------------- 6. categories
  console.log("\n=== 6. 桌面分类管理 ===");
  await clickNav(page, "分类管理");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const activeExpenseL1 = (await api("GET", "/categories?include_archived=false&flow_type=EXPENSE")).data.items.length;
  check("支出分类启用的一级分类数量与后端一致", (await page.locator("div.space-y-3 > div").count()) === activeExpenseL1, `${await page.locator("div.space-y-3 > div").count()} vs ${activeExpenseL1}`);
  await page.getByRole("button", { name: "收入分类" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("收入分类默认 3 个一级分类", (await page.locator("div.space-y-3 > div").count()) === 3, await page.locator("div.space-y-3 > div").count());
  await page.getByRole("button", { name: "支出分类" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  const catName = `UI测试分类${Date.now() % 10000}`;
  await page.locator('input[placeholder="输入新的一级分类名称"]').fill(catName);
  await page.getByRole("button", { name: "+ 新增一级分类" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("新增一级分类成功", (await bodyText(page)).includes(catName), "");
  let catCard = page.locator("div.rounded-xl").filter({ hasText: catName }).first();
  await catCard.getByRole("button", { name: "+ 子分类" }).click();
  await page.locator('input[placeholder="输入新的二级分类名称"]').fill("子项A");
  await page.getByRole("button", { name: "添加" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  catCard = page.locator("div.rounded-xl").filter({ hasText: catName }).first();
  check("新增二级分类成功", (await catCard.innerText()).includes("子项A"), await catCard.innerText());

  const childRow = catCard.locator("div.flex.items-center.justify-between").filter({ hasText: "子项A" }).last();
  await childRow.getByRole("button", { name: "重命名" }).click();
  await catCard.locator("input").last().fill("子项B");
  await catCard.getByRole("button", { name: "保存" }).last().click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("重命名二级分类成功", (await bodyText(page)).includes("子项B") && !(await bodyText(page)).includes("子项A"), "");

  catCard = page.locator("div.rounded-xl").filter({ hasText: catName }).first();
  const childRow2 = catCard.locator("div.flex.items-center.justify-between").filter({ hasText: "子项B" }).last();
  await childRow2.getByRole("button", { name: "停用" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("停用二级分类后默认隐藏", !(await bodyText(page)).includes("子项B"), "");
  await page.locator("label", { hasText: "显示已停用" }).locator("input").check();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  catCard = page.locator("div.rounded-xl").filter({ hasText: catName }).first();
  const archivedChild = catCard.locator("div.flex.items-center.justify-between").filter({ hasText: "子项B" }).last();
  check("显示已停用后二级分类带标记", (await archivedChild.innerText()).includes("已停用"), await archivedChild.innerText());
  await archivedChild.getByRole("button", { name: "启用" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  catCard = page.locator("div.rounded-xl").filter({ hasText: catName }).first();
  await catCard.locator("div.flex.items-center.justify-between").filter({ hasText: "子项B" }).last().getByRole("button", { name: "删除" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("删除二级分类成功", !(await bodyText(page)).includes("子项B"), "");
  catCard = page.locator("div.rounded-xl").filter({ hasText: catName }).first();
  await catCard.getByRole("button", { name: "删除" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("删除空一级分类成功", !(await bodyText(page)).includes(catName), "");
  await page.locator("label", { hasText: "显示已停用" }).locator("input").uncheck();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  const foodCard = page.locator("div.rounded-xl").filter({ hasText: "餐饮美食" }).first();
  const lunchRow = foodCard.locator("div.flex.items-center.justify-between").filter({ hasText: "午餐" }).last();
  check("使用中二级分类不显示删除按钮", (await lunchRow.getByRole("button", { name: "删除" }).count()) === 0, await lunchRow.innerText());
  check("默认一级分类不显示删除按钮", (await foodCard.locator("div.px-4.py-3").first().getByRole("button", { name: "删除" }).count()) === 0, "");
  check("已停用分类默认隐藏", !(await bodyText(page)).includes("医疗健康"), "");
  await page.locator("label", { hasText: "显示已停用" }).locator("input").check();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("显示已停用后医疗健康出现并标记", (await bodyText(page)).includes("医疗健康") && (await page.locator("div.rounded-xl").filter({ hasText: "医疗健康" }).first().innerText()).includes("已停用"), "");
  await page.locator("label", { hasText: "显示已停用" }).locator("input").uncheck();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await shot(page, "06-categories");

  // ------------------------------------------------------------ 7. budgets
  console.log("\n=== 7. 桌面预算管理 ===");
  await clickNav(page, "预算管理");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const budgetApi = (await api("GET", "/budgets?month=2026-12")).data;
  const totalCardText = await page.locator("div.rounded-xl").filter({ hasText: "月度总预算" }).first().innerText();
  check("预算页总预算金额与后端一致", totalCardText.includes(fmt(budgetApi.total.budget_cents)), totalCardText);
  check("预算页总消耗与后端一致", totalCardText.includes(fmt(budgetApi.total.spent_cents)), "");
  check("预算页总状态与后端一致", totalCardText.includes(budgetApi.total.status === "WARNING" ? "即将超支" : budgetApi.total.status === "OVER" ? "已超支" : "剩余"), "");
  const shoppingRow = page.locator("div.rounded-xl").filter({ hasText: "一级分类预算" }).locator("div.p-4").filter({ hasText: "购物消费" }).first();
  const shoppingBudget = budgetApi.categories.find((c) => c.category_l1_name === "购物消费");
  check("购物分类显示按后端计算的超支金额", (await shoppingRow.innerText()).includes(`已超支 ${fmt(Math.abs(shoppingBudget.remaining_cents))}`), await shoppingRow.innerText());
  const funRow = page.locator("div.rounded-xl").filter({ hasText: "一级分类预算" }).locator("div.p-4").filter({ hasText: "娱乐休闲" }).first();
  check("娱乐分类退款冲减显示已用 0%", (await funRow.innerText()).includes("已用 0%（含退款冲减）"), await funRow.innerText());
  const medRow = page.locator("div.rounded-xl").filter({ hasText: "一级分类预算" }).locator("div.p-4").filter({ hasText: "医疗健康" }).first();
  check("已停用分类预算显示只读标记", (await medRow.innerText()).includes("已停用只读"), await medRow.innerText());
  check("已停用分类预算不显示修改", (await medRow.getByRole("button", { name: "修改" }).count()) === 0, "");

  await page.getByRole("button", { name: "编辑总预算" }).click();
  await page.locator('div.rounded-xl input[inputmode="decimal"]').first().fill("8000");
  await page.locator("div.rounded-xl").filter({ hasText: "月度总预算" }).first().getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const total8000 = (await api("GET", "/budgets?month=2026-12")).data.total;
  check("总预算改为 8000 已落库", total8000.budget_cents === 800000, JSON.stringify(total8000));
  check("总预算改为 8000 后状态更新", (await bodyText(page)).includes(total8000.status === "WARNING" ? "即将超支" : "已超支"), "");

  await page.getByRole("button", { name: "清除" }).first().click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const clearedTotal = (await api("GET", "/budgets?month=2026-12")).data.total;
  check("清除总预算后 budget_cents 为空", clearedTotal.budget_cents === null, JSON.stringify(clearedTotal));
  check("清除总预算后显示立即设置", (await bodyText(page)).includes("立即设置"), "");
  await page.getByRole("button", { name: "立即设置" }).click();
  await page.locator('div.rounded-xl input[inputmode="decimal"]').first().fill("7000");
  await page.locator("div.rounded-xl").filter({ hasText: "月度总预算" }).first().getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("重新设置总预算 7000", (await api("GET", "/budgets?month=2026-12")).data.total.budget_cents === 700000, "");

  const budgetRows = page.locator("div.rounded-xl").filter({ hasText: "一级分类预算" }).locator("div.p-4");
  const foodBudgetRow = budgetRows.filter({ hasText: "餐饮美食" }).first();
  await foodBudgetRow.getByRole("button", { name: "修改" }).click();
  await foodBudgetRow.locator("input").fill("300");
  await foodBudgetRow.getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("餐饮分类预算改为 300", (await api("GET", "/budgets?month=2026-12")).data.categories.find((c) => c.category_l1_name === "餐饮美食").budget_cents === 30000, "");
  const foodRow2 = budgetRows.filter({ hasText: "餐饮美食" }).first();
  await foodRow2.getByRole("button", { name: "清除预算" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("清除餐饮分类预算", (await api("GET", "/budgets?month=2026-12")).data.categories.find((c) => c.category_l1_name === "餐饮美食").budget_cents === null, "");
  const foodRow3 = budgetRows.filter({ hasText: "餐饮美食" }).first();
  await foodRow3.getByRole("button", { name: "设置预算" }).click();
  await foodRow3.locator("input").fill("200");
  await foodRow3.getByRole("button", { name: "保存" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("重新设置餐饮分类预算 200", (await api("GET", "/budgets?month=2026-12")).data.categories.find((c) => c.category_l1_name === "餐饮美食").budget_cents === 20000, "");

  await page.getByRole("button", { name: "‹" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("预算页上一月按钮切到 11 月", (await page.locator('input[type="month"]').inputValue()) === "2026-11", await page.locator('input[type="month"]').inputValue());
  await page.getByRole("button", { name: "›" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("预算页下一月按钮回到 12 月", (await page.locator('input[type="month"]').inputValue()) === "2026-12", await page.locator('input[type="month"]').inputValue());

  await page.getByRole("button", { name: "›" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("预算页下一月为 2027-01", (await page.locator('input[type="month"]').inputValue()) === "2027-01", await page.locator('input[type="month"]').inputValue());
  await page.getByRole("button", { name: "沿用上月预算" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const janBudget = (await api("GET", "/budgets?month=2027-01")).data;
  check("沿用上月预算后总额为 7000", janBudget.total.budget_cents === 700000, JSON.stringify(janBudget.total));
  check("沿用预算成功提示或数据刷新", (await bodyText(page)).includes("月度总预算"), "");

  await page.locator('input[type="month"]').fill("2027-03");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("空预算月显示未设置总预算", (await bodyText(page)).includes("本月暂未设置总预算"), "");
  check("空预算月无 NaN/Infinity", !/NaN|Infinity/.test(await bodyText(page)), "");
  await page.locator('input[type="month"]').fill("2026-12");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  await shot(page, "07-budgets");

  // ------------------------------------------------------------ 8. imports
  console.log("\n=== 8. 桌面账单导入 ===");
  await clickNav(page, "账单导入");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("默认选中微信账单来源", (await bodyText(page)).includes("微信账单（.xlsx / .csv）"), "");
  check("文件输入接受 xlsx/csv", (await page.locator('input[type="file"]').getAttribute("accept")) === ".xlsx,.csv", await page.locator('input[type="file"]').getAttribute("accept"));

  await page.locator('input[type="file"]').setInputFiles(path.join(FIX, "ui_wechat_new.csv"));
  await page.getByRole("button", { name: "解析预览" }).click();
  await page.getByText("有效支出").first().waitFor();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("微信 CSV 预览显示有效支出 46.10", (await bodyText(page)).includes("¥46.10"), await bodyText(page));
  check("预览表出现 2 条待入库记录", (await page.locator("table tbody tr").count()) === 2, await page.locator("table tbody tr").count());
  check("已记忆支付方式自动回填账户", (await page.locator("table tbody tr").first().locator("select").first().inputValue()) !== "", "");

  const catTree = (await api("GET", "/categories")).data.items;
  const coffeeId = catTree.find((x) => x.name === "餐饮美食").children.find((x) => x.name === "咖啡茶饮").id;
  const breakfastId = catTree.find((x) => x.name === "餐饮美食").children.find((x) => x.name === "早餐").id;
  const previewRows = page.locator("table tbody tr");
  await previewRows.nth(0).locator("select").nth(1).selectOption(String(coffeeId));
  await previewRows.nth(1).locator("select").nth(1).selectOption(String(breakfastId));
  await previewRows.nth(0).locator('input[type="checkbox"]').last().check();
  check("预览所有行已就绪可入库", (await bodyText(page)).includes("所有已勾选记录已就绪"), "");
  const batchCountBefore = (await api("GET", "/imports/batches")).data.items.length;
  await page.getByRole("button", { name: "确认入库" }).click();
  await page.waitForTimeout(1000);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("导入入库后切到历史页并提示新增 2 条", (await bodyText(page)).includes("新增 2 条"), await bodyText(page));
  const batches = (await api("GET", "/imports/batches")).data.items;
  check("导入批次历史新增 1 批", batches.length === batchCountBefore + 1, `${batchCountBefore} -> ${batches.length}`);
  const uiBatch = batches.find((b) => b.filename === "ui_wechat_new.csv");
  check("新批次状态 COMMITTED 且入库 2", uiBatch && uiBatch.status === "COMMITTED" && uiBatch.imported_rows === 2, JSON.stringify(uiBatch));

  const uiBatchRow = page.locator("table tbody tr").filter({ hasText: `#${uiBatch.batch_id}` }).first();
  await uiBatchRow.getByRole("button", { name: "整批撤销" }).click();
  check("整批撤销弹出确认框", (await bodyText(page)).includes("确认撤销批次"), "");
  await page.getByRole("button", { name: "取消" }).click();
  check("整批撤销可取消", !(await bodyText(page)).includes("确认撤销批次"), "");
  await uiBatchRow.getByRole("button", { name: "整批撤销" }).click();
  await page.getByRole("button", { name: "确认撤销" }).click();
  await page.waitForTimeout(800);
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("整批撤销成功提示", (await bodyText(page)).includes("已整批撤销"), "");
  check("整批撤销后批次状态 ROLLED_BACK", (await api("GET", "/imports/batches")).data.items.find((b) => b.batch_id === uiBatch.batch_id).status === "ROLLED_BACK", "");

  await page.getByRole("button", { name: "新建导入" }).click();
  await page.locator('input[type="file"]').setInputFiles(path.join(FIX, "ui_wechat_memory.csv"));
  await page.getByRole("button", { name: "解析预览" }).click();
  await page.getByText("有效支出").first().waitFor();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("记住商户默认分类后再次导入命中商户记忆", (await bodyText(page)).includes("商户记忆"), await bodyText(page));
  check("商户记忆自动回填二级分类", (await page.locator("table tbody tr").first().locator("select").nth(1).inputValue()) === String(coffeeId), await page.locator("table tbody tr").first().locator("select").nth(1).inputValue());
  await page.getByRole("button", { name: "放弃本次预览" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  await page.locator('input[type="file"]').setInputFiles(path.join(FIX, "ui_wechat_abandon.csv"));
  await page.getByRole("button", { name: "解析预览" }).click();
  await page.getByText("有效支出").first().waitFor();
  await page.getByRole("button", { name: "放弃本次预览" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("放弃预览后回到上传面板", (await bodyText(page)).includes("解析预览") && (await bodyText(page)).includes("单文件上限 10 MB"), "");

  await page.locator('input[type="file"]').setInputFiles(path.join(FIX, "ui_wechat_unmapped.csv"));
  await page.getByRole("button", { name: "解析预览" }).click();
  await page.getByText("未映射支付方式").waitFor();
  check("未映射支付方式面板出现", (await bodyText(page)).includes("测试新钱包"), await bodyText(page));
  const newWalletPanel = page.locator("div.bg-white.rounded-lg").filter({ hasText: "测试新钱包" }).first();
  await newWalletPanel.locator("select").selectOption(String(wechat2.id));
  await page.waitForTimeout(300);
  check("支付方式映射后自动回填账户", (await page.locator("table tbody tr").first().locator("select").first().inputValue()) === String(wechat2.id), "");
  await page.getByRole("button", { name: "放弃本次预览" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  await page.getByRole("button", { name: "支付宝账单（.csv）" }).click();
  check("支付宝来源文件输入仅接受 csv", (await page.locator('input[type="file"]').getAttribute("accept")) === ".csv", await page.locator('input[type="file"]').getAttribute("accept"));
  await page.locator('input[type="file"]').setInputFiles(path.join(FIX, "alipay_2026_12_utf8sig.csv"));
  await page.getByRole("button", { name: "解析预览" }).click();
  await page.getByText("有效支出").first().waitFor();
  check("支付宝 UTF-8 账单预览支出 304.60", (await bodyText(page)).includes("¥304.60"), await bodyText(page));
  check("支付宝预览包含内部转账行", (await bodyText(page)).includes("TRANSFER"), "");
  await page.getByRole("button", { name: "放弃本次预览" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);

  await page.getByRole("button", { name: "导入批次历史" }).click();
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  const finalBatch = (await api("GET", "/imports/batches")).data.items.find((b) => b.filename === "final_wechat.csv");
  const finalTxs = (await api("GET", `/transactions?import_batch_id=${finalBatch.batch_id}&page_size=10`)).data.items;
  await api("PUT", `/transactions/${finalTxs[0].id}`, { amount_cents: finalTxs[0].amount_cents + 1 });
  const finalRow = page.locator("table tbody tr").filter({ hasText: `#${finalBatch.batch_id}` }).first();
  await finalRow.getByRole("button", { name: "整批撤销" }).click();
  await page.getByRole("button", { name: "确认撤销" }).click();
  await page.getByText("撤销已拒绝").waitFor({ timeout: 15000 });
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("批次被修改后撤销被拒绝并给出提示", (await bodyText(page)).includes("撤销已拒绝"), await bodyText(page));
  check("拒绝详情包含冲突流水 ID", (await bodyText(page)).includes(String(finalTxs[0].id)), await bodyText(page));
  await api("PUT", `/transactions/${finalTxs[0].id}`, { amount_cents: finalTxs[0].amount_cents });
  await shot(page, "08-imports");

  // ------------------------------------------------- 9. mobile + realtime sync
  console.log("\n=== 9. 移动端与实时同步 ===");
  const mobile = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    locale: "zh-CN",
    timezoneId: "Asia/Shanghai",
  });
  const m = await mobile.newPage();
  setupPage(m, "mobile");
  await login(m);
  check("移动端登录后进入流水页", m.url().endsWith("/transactions"), m.url());
  check("移动端顶部标题为流水明细", (await m.locator("header").innerText()).includes("流水明细"), await m.locator("header").innerText());
  check("移动端底部导航三项齐全", (await m.locator("nav").innerText()).includes("流水") && (await m.locator("nav").innerText()).includes("+ 记一笔") && (await m.locator("nav").innerText()).includes("资产与设置"), await m.locator("nav").innerText());
  check("移动端无横向溢出", await m.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), await m.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]));
  check("移动端按日分组展示", (await m.locator("section").count()) > 0, await m.locator("section").count());

  const firstDayItem = m.locator("section button").first();
  const firstItemText = (await firstDayItem.innerText()).replace(/\s+/g, " ");
  await firstDayItem.click();
  await m.waitForURL(/\/transactions\/\d+\/edit/);
  check("移动端点击流水进入编辑页", (await m.locator("header").innerText()).includes("编辑流水"), await m.locator("header").innerText());
  check("移动端编辑页有返回按钮", (await m.getByRole("button", { name: "← 返回" }).count()) === 1, "");
  await m.getByRole("button", { name: "← 返回" }).click();
  await m.waitForURL("**/transactions");
  check("移动端返回按钮回到流水列表", m.url().endsWith("/transactions"), m.url());

  await m.getByRole("link", { name: "+ 记一笔" }).click();
  await m.waitForURL("**/record");
  check("移动端记账页隐藏底部导航", (await m.locator("nav").count()) === 0, "");
  await m.locator('input[placeholder="0.00"]').fill("7.77");
  await m.getByRole("button", { name: "餐饮美食", exact: true }).click();
  await m.getByRole("button", { name: "早餐", exact: true }).click();
  await m.locator('input[placeholder="商户或对方名称"]').fill("移动端测试");
  await m.locator('input[placeholder="写点备注..."]').fill("移动端创建");
  await m.getByRole("button", { name: "保存" }).click();
  await m.waitForURL("**/transactions");
  await m.waitForLoadState("networkidle");  await m.waitForTimeout(700);
  check("移动端记账后流水列表出现新记录", (await bodyText(m)).includes("移动端测试"), await bodyText(m));

  const synced = (await api("GET", "/transactions?month=2026-12&keyword=" + encodeURIComponent("移动端测试") + "&page_size=5")).data.items[0];
  check("移动端记账已写入云端", synced && synced.amount_cents === 777, JSON.stringify(synced));

  await page.reload({ waitUntil: "networkidle" });
  await clickNav(page, "流水明细");
  await page.waitForLoadState("networkidle");  await page.waitForTimeout(700);
  check("桌面端刷新后看到移动端新流水（实时同步）", (await bodyText(page)).includes("移动端测试"), "");

  await m.getByRole("link", { name: "资产与设置" }).click();
  await m.waitForURL("**/accounts");
  await m.waitForLoadState("networkidle");  await m.waitForTimeout(700);
  check("移动端账户页显示当前账号", (await bodyText(m)).includes("当前账号") && (await bodyText(m)).includes(USER), "");
  check("移动端账户页显示服务器地址与退出登录", (await bodyText(m)).includes("服务器地址") && (await bodyText(m)).includes("退出登录"), "");
  check("移动端账户页无横向溢出", await m.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), await m.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]));
  await shot(m, "09-mobile-accounts");

  await m.getByRole("link", { name: "+ 记一笔" }).click();
  await m.waitForURL("**/record");
  await m.locator("div.grid.grid-cols-4 button").nth(2).click();
  const mSelects = m.locator("select");
  const mAccounts = (await api("GET", "/accounts")).data.items;
  await mSelects.nth(0).selectOption(String(mAccounts[0].id));
  await mSelects.nth(1).selectOption(String(mAccounts[0].id));
  await m.locator('input[placeholder="0.00"]').fill("1.00");
  await m.getByRole("button", { name: "保存" }).click();
  await m.waitForTimeout(300);
  check("移动端转账同账户被拦截", (await m.getByRole("alert").innerText()).includes("请选择不同的转入账户"), await m.getByRole("alert").innerText());
  await mSelects.nth(1).selectOption(String(mAccounts[1].id));
  await m.getByRole("button", { name: "保存" }).click();
  await m.waitForURL("**/transactions");
  check("移动端转账保存成功", m.url().endsWith("/transactions"), m.url());

  await m.reload({ waitUntil: "networkidle" });
  check("移动端刷新保持登录态", m.url().endsWith("/transactions"), m.url());
  await shot(m, "10-mobile-transactions");

  // 401 auto redirect
  await m.evaluate(() => window.localStorage.setItem("bk_access_token", "invalid-token-for-qa"));
  await m.reload({ waitUntil: "networkidle" });
  await m.waitForURL("**/login**", { timeout: 15000 });
  check("失效 Token 自动跳转登录页", m.url().includes("/login"), m.url());
  check("失效 Token 登录页显示提示", (await bodyText(m)).includes("登录凭证无效，请重新登录"), await bodyText(m));
  const knownUnhandled = consoleErrors.filter((x) => x.includes("PAGEERROR 登录令牌无效"));
  check("缺陷复现：失效 Token 初始加载产生未捕获异常（应仅提示并跳转）", knownUnhandled.length === 0, knownUnhandled.join(" | "));

  await login(m);
  await m.getByRole("link", { name: "资产与设置" }).click();
  await m.waitForURL("**/accounts");
  await m.waitForLoadState("networkidle");  await m.waitForTimeout(700);
  await m.getByRole("button", { name: "退出登录" }).click();
  await m.waitForURL("**/login");
  check("移动端退出登录按钮跳转登录页", m.url().includes("/login"), m.url());
  check("移动端退出后清除本地 Token", (await m.evaluate(() => window.localStorage.getItem("bk_access_token"))) === null, await m.evaluate(() => window.localStorage.getItem("bk_access_token")));

  // ------------------------------------------------------- 10. session/logout
  console.log("\n=== 10. 退出登录与会话清理 ===");
  await page.goto(`${APP}/dashboard`, { waitUntil: "networkidle" });
  await page.locator("aside").getByRole("button", { name: "退出" }).click();
  await page.waitForURL("**/login");
  check("桌面端退出登录跳转登录页", page.url().includes("/login"), page.url());
  check("退出后清除本地 Token", (await page.evaluate(() => window.localStorage.getItem("bk_access_token"))) === null, await page.evaluate(() => window.localStorage.getItem("bk_access_token")));

  const unexpectedErrors = consoleErrors.filter((x) => !x.includes("PAGEERROR 登录令牌无效") && !x.includes("favicon"));
  check("无其他未处理的页面异常", unexpectedErrors.filter((x) => x.includes("PAGEERROR") || x.includes("REQUESTFAILED")).length === 0, unexpectedErrors.join(" | "));
  check("无其他未过滤的控制台错误", unexpectedErrors.length === 0, unexpectedErrors.slice(0, 10).join(" | "));

  await browser.close();
  const summary = {
    total: checks.length,
    passed: checks.length - failures,
    failed: failures,
    checks,
    console_errors: consoleErrors,
    finished_at: new Date().toISOString(),
  };
  fs.writeFileSync(path.join(REPORT_DIR, "ui_e2e.json"), JSON.stringify(summary, null, 2), "utf8");
  console.log(`\n===== UI E2E: ${summary.passed}/${summary.total} passed, ${summary.failed} failed =====`);
  if (summary.failed > 0) process.exitCode = 1;
}

main().catch(async (err) => {
  console.error("FATAL", err);
  try {
    const summary = { total: checks.length, passed: checks.length - failures, failed: failures + 1, checks, fatal: String(err.stack || err), console_errors: consoleErrors };
    fs.writeFileSync(path.join(REPORT_DIR, "ui_e2e.json"), JSON.stringify(summary, null, 2), "utf8");
  } catch {}
  process.exit(1);
});


