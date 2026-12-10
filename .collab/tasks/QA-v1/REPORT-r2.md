# QA-2 修复复核报告 — 极简记账 v1.0

- 复核时间：2026-12-09 14:26 ~ 14:35（Asia/Shanghai）
- 复核对象：`652b9c2 fix: resolve QA D-01/D-02/D-03`，以及上一提交 `0a4067a`（trend 参数 / Vite proxy）
- 复核结论：**PASS（通过）**。原 3 个缺陷全部关闭；全量回归无新增失败；发现 1 个遗留 P3 显示问题（D-04，不造成数据错误）。
- 代码改动：本次复核未修改任何源码；仅新增 QA 脚本、日志、截图和报告。未执行 git commit/push。

---

## 1. 修复提交核对

```
652b9c2 fix: resolve QA D-01/D-02/D-03
  backend/app/routers/transactions.py   + GET /transactions/{id}
  backend/app/services/ledger.py        + get_transaction(...)
  backend/app/services/categorizer.py   + 过滤已停用父分类的二级分类
  frontend/src/pages/DashboardPage.vue  + onMounted try/catch
  frontend/src/pages/TransactionsPage.vue + onMounted try/catch
  frontend/src/pages/ImportsPage.vue    + onMounted try/catch
  frontend/src/pages/RecordPage.vue     + 改用 GET /transactions/{id}
```

| 原缺陷 | 修复方式 | 复核结果 |
| :--- | :--- | :--- |
| D-01 401/网络错误未捕获 Promise | 三个页面 `onMounted` 包 `try/catch` 并写 `errorMessage` | **关闭**：5/5 循环 + 3 个路由均无 `pageerror` |
| D-02 归档父分类的子分类被自动归类 | `_load_categories` 只加载“自身启用且父级启用”的二级分类 | **关闭**：归档父分类行变 `UNCONFIRMED`，手动选有效分类可入库；关键词归类未受影响 |
| D-03 编辑页只查最新 200 条 | 新增 `GET /transactions/{id}`，编辑页改用单条接口 | **关闭**：252 条流水中，编辑不在最新 200 条内的历史流水正常加载 |

---

## 2. 全量回归结果

| 测试套件 | r2 结果 | 与 r1 对比 |
| :--- | :--- | :--- |
| 后端 pytest | **37 / 37 通过** | 持平 |
| 前端 vitest | **10 / 10 通过** | 持平 |
| 前端 `typecheck` | **通过** | 持平 |
| 前端 `build` | **通过**（主包 1,339.79 kB） | 持平（体积告警仍在） |
| API E2E（真实 HTTP + PG） | **443 / 443 通过** | 持平 |
| UI E2E（Chrome，桌面 + 移动） | **159 / 159 通过** | **+1**（原 D-01 失败项转为通过） |
| 最终一致性审计 | **67 / 67 通过** | **+1**（D-02 复现批次纳入审计） |
| Docker Compose + nginx | **10 / 10 通过** | 持平 |
| 备份 + 隔离恢复 + cleanup | **通过** | 持平 |
| 生产构建经 nginx Playwright 登录 | **通过，0 console error** | 持平 |
| D-02 定向复核 | **8 / 8 通过** | 新增 |
| D-03 定向复核 | **通过**（GET 单条 200；缺失/跨用户 404；编辑页金额/商户正确） | 新增 |
| D-01 定向复核 | **通过**（5/5 循环、3/3 路由无异常） | 新增 |

> UI E2E 原脚本中的“缺陷复现”检查项现已通过，说明 401 场景的未处理异常已消失。

---

## 3. 缺陷关闭证据

### D-01（关闭）

- 复现脚本：`evidence-r2/logs/repro_401_r2.log`
  - 5 次循环设置非法 Token → 刷新，`errors=[]`，均跳转 `/login?redirect=/transactions`。
- 路由脚本：`evidence-r2/logs/repro_401_routes_r2.log`
  - `/dashboard`、`/transactions`、`/imports` 分别测试，`errors=[]`。
- UI 全量：`evidence-r2/logs/ui_e2e.json` 的 `缺陷复现：失效 Token...` 项为 PASS。
- 代码核对：`DashboardPage.vue:178-186`、`TransactionsPage.vue:132-140`、`ImportsPage.vue:312-322` 均已捕获并展示错误。

### D-02（关闭）

- 证据：`evidence-r2/logs/d02_fixed.json` / `d02_fixed.log`
- 前置条件确认：`医疗健康` 一级已停用，子分类 `医疗` 仍启用（正是原缺陷触发条件）。
- 预览结果：`suggested_category_id = null`，`match_source = UNCONFIRMED`（不再建议归档父分类下的子分类）。
- 手动选择有效分类 `餐饮美食 / 外卖` 后提交：`imported_rows = 1`，随后整批撤销成功。
- 回归：`美团外卖` 仍命中 `KEYWORD_RULE`，`suggested_category_id` 指向 `餐饮美食 / 外卖`，说明修复未破坏正常归类。
- 代码核对：`categorizer.py:33-45` 同时过滤 `Category.is_archived` 与 `parent.is_archived`；商户/关键词/平台映射均从该集合取分类。

### D-03（关闭）

- 数据构造：新增 201 条最新流水，使账本共 252 条；历史基线流水（id=1，2026-08-15）不在最新 200 条内。
- API：`GET /transactions/1` → `200`，金额 `1000`，商户 `历史基线`；缺失 id → `404 NOT_FOUND`；跨用户 → `404 NOT_FOUND`。
- UI：直接打开 `/transactions/1/edit` → 金额 `10.00`、商户 `历史基线`，页面不再出现“未找到该笔流水”，`pageerror=[]`。
- 四种流水类型的 `GET /transactions/{id}` 均返回 200（EXPENSE/INCOME/REFUND/TRANSFER），见 `evidence-r2/logs/get_single_types.log`。
- 测试结束后已删除 201 条压测流水，最终总数恢复；最终一致性审计 67/67。
- 代码核对：`RecordPage.vue:190-193` 已改为 `apiRequest<TransactionOut>(\`/transactions/${editId.value}\`)`；`ledger.get_transaction` 按 `user_id` 限定，跨用户 404。

---

## 4. 新增遗留问题（P3，不阻塞）

### D-04 编辑“父分类已停用、子分类启用”的历史流水时，分类选择器显示空白

**复现**

1. 使用一条历史流水：`聚会`（id=36），其父级 `人情往来` 已停用，子分类本身仍启用。
2. 列表/单条接口返回 `category_is_archived = false`（只检查了子分类）。
3. 打开 `/transactions/32/edit`：
   - 页面没有出现“当前保留历史分类：人情往来 / 聚会 (已停用)”提示；
   - 分类选择器没有选中任何二级分类（`selected` 按钮数为 0）；
   - 直接保存备注后，`category_id` 仍为 36，数据未丢失。

**原因**

- `backend/app/services/ledger.py:318`：
  ```python
  "category_is_archived": category.is_archived if category is not None else None,
  ```
  只取子分类自身状态，未 OR 父级 `category_l1.is_archived`。
- `frontend/src/pages/RecordPage.vue:210` 依赖该字段设置 `archivedCategoryFallback`，因此归档父级场景不会显示回退提示。

**影响**

- 无数据损坏；保存时原分类保留，后端也允许“历史分类不变”的编辑。
- 但用户会误以为分类丢失，且无法从 UI 看到当前分类，属于可用性缺陷。

**建议**

```python
"category_is_archived": (
    category.is_archived or (category_l1 is not None and category_l1.is_archived)
) if category is not None else None,
```

同时可给列表/下钻的“已停用分类”展示补上父级归档判断。

**证据**：`evidence-r2/logs/archived_parent_edit.log`

---

## 5. 部署与备份复核（修复后重新执行）

- Compose 三容器重新构建并启动成功（`evidence-r2/logs/compose_up_r2.log`）。
- `compose_e2e.py`：10/10，经 nginx 的登录、账户、记账、余额、CORS、11MB/13MB 限制全部通过。
- 生产构建经 nginx 的 Playwright 登录：KPI 正常，`ERRORS []`（`compose_ui_r2.log`）。
- `pg_dump -Fc | gzip -9`：9,929 字节非空，`gzip -t` 通过。
- `pg_restore` 到 `bk_restore_verify`：成功，核心表可读（1 用户 / 1 账户 / 1 流水），临时库销毁。
- `cleanup-expired`：正常执行。
- 复核结束后已 `docker compose down -v`，删除测试 `.env` 和测试镜像。

---

## 6. 回归风险检查

| 检查项 | 结果 |
| :--- | :--- |
| 修复是否影响 4 种流水的创建/编辑/删除 | 否；API E2E 443 项 + UI 159 项通过 |
| 修复是否影响导入自动归类 | 否；D-02 复核确认关键词/平台映射仍正常，新增 `UNCONFIRMED` 更符合预期 |
| 修复是否影响 GET 列表/统计/预算 | 否；三数相等、预算同源、余额恒等式 67/67 |
| 新增 `GET /transactions/{id}` 是否泄露跨用户数据 | 否；跨用户 404，查询按 `user_id` 限定 |
| `onMounted` catch 是否吞掉真实错误 | 否；仍写入 `errorMessage`，401 仍由统一 handler 清 Token 并跳转 |
| 前端类型/构建 | 通过 |
| 容器部署/备份脚本 | 通过 |

---

## 7. 最终结论

- **原 D-01/D-02/D-03 全部修复并验证关闭。**
- **全量回归 37 后端 + 10 前端 + 443 API + 159 UI + 67 一致性 + 10 部署全部通过。**
- 唯一遗留为 **D-04（P3）归档父分类编辑显示空白**：不影响余额、统计、导入入库或保存结果，建议下一轮小修。
- 发布判断：**通过**。核心记账、账单导入、统计复盘、预算、移动端同步、容器部署与备份恢复均可正常使用。

---

## 8. r2 证据索引

全部位于 `.collab/tasks/QA-v1/evidence-r2/`：

- `logs/api_e2e.json` / `api_e2e_r2.log`：443 条 API 断言
- `logs/ui_e2e.json` / `ui_e2e_r2.log`：159 条 UI 断言
- `logs/integrity.json` / `integrity_r2_final.log`：67 条一致性审计
- `logs/pytest_r2.log`、`vitest_r2.log`、`typecheck_r2.log`、`build_r2.log`
- `logs/repro_401_r2.log`、`repro_401_routes_r2.log`：D-01 关闭证据
- `logs/d02_fixed.json` / `.log`：D-02 关闭证据
- `logs/d03_setup.json` / `.log`、`d03_ui.json` / `.log`、`get_single_types.log`：D-03 关闭证据
- `logs/archived_parent_edit.log`：D-04 遗留问题证据
- `logs/compose_e2e.json`、`compose_e2e_r2.log`、`compose_up_r2.log`、`compose_ui_r2.log`
- `scripts/`：r2 定向复核脚本
