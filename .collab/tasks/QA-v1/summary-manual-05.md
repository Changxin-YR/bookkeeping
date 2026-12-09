# summary-manual-05 — R4 复核问题全量修复 + 回归

- 时间：2026-12-09 15:43 ~ 16:15（Asia/Shanghai）
- 基线：`5b64b00` 之上的未提交修复树（含 R3-13~R3-18 初版改动）
- 结论：**R4-01~R4-07、R3-13~R3-18 全部处理完成；全量回归通过；另修复了 5 个回归/健壮性问题。**
- 源码改动：有；未执行 `git commit`。

---

## 1. 逐项关闭情况

| ID | 修复内容 | 验证 |
| :--- | :--- | :--- |
| **R4-01** | `parsers/base.py` 新增 `legacy_hash_row()`（严格复刻 652b9c2 的 6 字段算法）；`_mutated_ids()` 同时接受新/旧指纹，升级前批次可撤销，旧批次改商户/备注仍受保护（旧指纹本就不覆盖这些字段） | `test_legacy_import_fingerprint_can_still_be_rolled_back` |
| **R4-02** | `ImportsPage` 预览 60s、提交/撤销 120s；`nginx.conf` `proxy_read_timeout 120s`（登录 location 同样 120s） | 5,000 行实测：预览 1.47s、提交 13.42s、撤销 3.52s |
| **R4-03** | 新增 `scripts/build-android-debug.cjs`（设置 `VITE_ALLOW_CLEARTEXT_HTTP=true` + `CAPACITOR_CLEARTEXT=true`，build 后 `cap sync`）；`capacitor.config.ts` debug 用 `androidScheme: http` + `cleartext: true`；CORS 默认补 `http://localhost`；README 说明手动构建变量与 CORS | debug 构建允许 `http://10.0.2.2:8000`；release 构建提示“生产环境仅允许 https”；`cap sync` 会翻转/恢复 `network_security_config.xml` |
| **R4-04** | `TransactionsPage.applyFilters()` 重置 `page=1`；`fetchData` 按 `ceil(total/pageSize)` 夹取页码；Dashboard 下钻改为 50/页并夹取页码、增加翻页控件 | 浏览器定向用例：50 行→第 2 页 8 行→筛选退款 5 行，列表非空、分页器按规则隐藏 |
| **R4-05** | 超长 `external_tx_id`/父单号改为 `HASH:<sha256>`（69 字符），不再截断；`is_hash_id` 同步标记；暂存写入也统一走 `fit_external_id()`，杜绝其他路径再次截断 | 两个仅尾部不同的 200 字符单号提交 `imported_rows=2`，无静默丢弃 |
| **R4-06** | 分类删除加 `window.confirm`；账户/分类新建、重命名空名称改为可见错误提示 | UI E2E 删除确认/取消用例通过 |
| **R4-07** | 新增 `frontend/.dockerignore`、`backend/.dockerignore`（分别排除 `node_modules/dist/android` 与 `.venv/__pycache__` 等） | Docker 构建 context：前端 **22.30 kB**（原约 227 MB）、后端 **23.41 kB**；两镜像均构建成功 |
| **R3-13** | 登录失败限流（30 次/5 分钟/IP+用户名，成功清零，内存 Map 有上限）；Nginx 安全头 + 登录 `limit_req` + `server_tokens off`；备份 `umask 077`/`chmod`/可选 GPG 加密，恢复脚本支持 `.gpg`；Android `allowBackup=false`；JWT 增加 `jti` + `ver`，`auth_sessions` 表支持按会话吊销，新增 `POST /auth/logout`，`cleanup-expired` 清理过期会话 | pytest 限流/登出用例；`nginx -t` 通过；实际响应头验证；`bash -n` 两个部署脚本通过 |
| **R3-14** | 模型补齐命名约定、`JSONB`、`SET NULL (col)`、复合 FK、DESC 索引；新增迁移 `0002_user_token_version`、`0003_auth_sessions` | `alembic check` → **No new upgrade operations detected** |
| **R3-15** | 预览解析放入 `run_in_threadpool`；单用户活跃 PREVIEW 上限 5（`TOO_MANY_PREVIEW_BATCHES`）；按 `Content-Length` 提前 413 | pytest 预览上限用例；API E2E 既有预览生命周期全部通过 |
| **R3-16** | `MAX_AMOUNT_CENTS = 1e15`，交易/账户期初/预算金额 schema 上限校验；账单解析 `AMOUNT_TOO_LARGE` 422 | `test_amount_upper_bound_is_validated`（交易/账户均 422，不再 500） |
| **R3-17** | `mark_collisions()` 对“同商户单号 + 等额 + 不同时间”的退款按时间戳消歧；同刻重复仍判碰撞 | `test_equal_refund_collisions_are_disambiguated_by_timestamp`（3 条入库、3 个唯一单号） |
| **R3-18** | 路由全部改为懒加载；ECharts 改为 `echarts/core` 按需注册（Bar/Pie/Grid/Legend/Tooltip/Canvas）；移除 `user-scalable=no / maximum-scale=1` | 首屏 `index` 126.04 kB（gzip 48.90 kB）；Dashboard 由 1,141 kB 降至 541.88 kB（gzip 184.91 kB）；UI E2E 图表渲染通过 |

---

## 2. 本轮额外发现并修复

1. **登录失败 Map 无上限**（R3-13 引入）：唯一用户名洪泛可致内存增长。新增 `_LOGIN_MAX_TRACKED_KEYS=10_000` 与过期清理，超出时淘汰最旧键。
2. **反向代理下限流键失真**：Nginx 后 `request.client` 全是代理 IP。改为优先取 Nginx 覆写的 `X-Real-IP`，回退 socket IP。
3. **登出最长卡 15s**：`auth.logout()` 改为 4s 超时，服务器不可达时仍立即清理本地会话。
4. **部署默认 CORS 漏 `http://localhost`**：`docker-compose.yml` 与 `.env.example` 补齐，否则 Debug APK 跨域失败。
5. **ECharts 全量引入**：按需注册后 Dashboard chunk 减半，缓解 R3-18。

---

## 3. 全量回归结果

| 套件 | 结果 |
| :--- | :--- |
| 后端 pytest | **45 / 45**（原 37 + 新增 8） |
| 前端 vitest | **10 / 10** |
| 前端 typecheck | **通过** |
| 前端 production build | **通过** |
| API E2E | **443 / 443** |
| UI E2E | **159 / 159** |
| 一致性审计 | **67 / 67**（API+UI 全量后）；仅 API 数据时 **65 / 65** |
| `alembic check` | **0 漂移** |
| Docker frontend / backend 构建 | **均通过** |
| Nginx `nginx -t` + 安全头 | **通过**（`Server: nginx`，无版本号） |
| 生产镜像 + Nginx CSP + 登录/图表 | **通过**（2 个 canvas，0 CSP/console 错误） |
| 5,000 行账单提交/撤销 | **通过**（13.42s / 3.52s） |
| R4-03 debug/release URL 校验 | **debug 放行、release 拦截** |
| R4-04 筛选页码 | **50 → 8 → 5 行，无空列表** |
| 部署脚本 `bash -n` | **通过** |

主流程、余额恒等式、月度三数相等、预算消耗一致均正常。

---

## 4. 残余风险 / 说明

- 登录失败计数仍是**进程内**（单实例部署可接受）；多副本需换 Redis/DB。
- 升级后旧 JWT 不含 `jti`，会被判定无效并强制重新登录一次；这是会话吊销机制的预期代价。
- R3-08 之前已入库的 **>160 字符外部单号**曾按前缀截断；升级后新算法使用哈希，无法从旧截断值反推完整单号。此类历史数据再次导入时可能被视为新流水（支付宝/微信真实单号远短于 160，实际影响极低）。
- `merchant`(128)、`item_desc`(255)、`raw_pay_method`(128) 等仍按列宽截断；本次未改表结构，属已知展示层限制。
- Dashboard chunk 541.88 kB 仍触发 Vite 500 kB 提示（ECharts + zrender 体积），已从 1.14 MB 减半。
- GPG 加密备份只做了脚本语法与分支审查，未做真实密钥加密/解密演练；Compose 全链路未重新 `up`。
- 未执行任何 git 写操作；工作区保留全部改动供复核。

---

## 5. 证据与脚本

- `.qa/check_large.py`：5,000 行提交/撤销计时
- `.qa/check_r4_03.cjs`：debug/release 服务器地址校验
- `.qa/check_r4_04.cjs`：第 2 页筛选退款页码回归
- `.qa/check_prod_csp.cjs`：生产镜像 + Nginx CSP 下登录与图表渲染
- `.qa/reset_qa_local.py`：无 Docker 的 QA 库重建/迁移/种子
- `.qa/final_integrity.py`、`.qa/api_e2e.py`、`.qa/ui_e2e.cjs`：既有全量套件
- `.qa/report/api_e2e.json`、`.qa/report/integrity.json`：本轮报告
- 服务已停止；临时镜像 `bk-frontend-r4check` / `bk-backend-r4check` 与 `bookkeeping_test` 已删除。
