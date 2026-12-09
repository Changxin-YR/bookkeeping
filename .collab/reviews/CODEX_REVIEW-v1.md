# CODEX_REVIEW — design v1

Reviewed files: `.collab/design/current/PRD.md`, `.collab/design/current/TECH_SPEC.md`, `.collab/design/current/API_SPEC.md`, `.collab/design/current/UI_SPEC.md`, `.collab/design/current/PAGE_STRUCTURE.md`, `.collab/design/current/DESIGN_SYSTEM.md`, `.collab/design/current/ACCEPTANCE_CRITERIA.md`

## Summary

当前设计已经明确了金额以分存储、UTC+8 月度边界、流水与账户余额同事务更新、预览暂存和统一统计引擎等关键方向。但数据库的租户边界、流水修改并发、批次撤销语义、外部流水身份、退款关联和导入提交校验仍有闭环缺口，按现状施工会出现余额漂移、跨用户引用、重复导入或误删用户修正流水。解析器和 Capacitor 联调契约也需要补齐真实字段变体、原生日期类型、CORS/HTTPS 和 Token 生命周期。结论为需要修改设计后再进入实现。

## Issues

### CR-001 租户隔离没有落到外键与导入资源边界

- Severity: BLOCKER
- Location: `PRD.md` §2；`TECH_SPEC.md` §3 的 `transactions`、`merchant_rules`、`keyword_rules`、`payment_account_mappings`、`budgets`、`import_staging_rows`；`API_SPEC.md` §6
- Evidence: 设计要求所有业务数据按 `user_id` 严格隔离，但 `transactions.account_id`、`to_account_id`、`category_id`、`import_batch_id` 都是只按单列 ID 引用，`merchant_rules.category_id`、`keyword_rules.category_id`、`payment_account_mappings.account_id`、`budgets.category_id` 也没有证明被引用对象属于同一用户。`import_staging_rows` 没有 `user_id`，导入接口也没有写出 staging row、账户、分类和批次的逐项归属校验。
- Impact: 任何一个服务层漏加 `user_id` 条件，用户 A 就可能把用户 B 的账户或分类挂到自己的流水上，甚至提交或撤销用户 B 的批次。数据库不会阻止跨用户余额变更，直接违反 `AC-SYNC-02`。
- Recommendation: 为所有用户拥有的引用建立统一的租户约束策略。可以为相关表增加 `UNIQUE (user_id, id)` 并使用复合外键，导入 staging 通过所属 batch 继承用户边界。服务层所有资源查询同时带 `user_id`，尤其是 preview、commit、rollback 和批量修改接口，并加入用户 A/B 的集成测试。不要只依赖前端隐藏 ID。
- Category: security / api-data
- Needs user decision: no

### CR-002 流水修改与删除缺少流水行锁，会导致余额漂移

- Severity: BLOCKER
- Location: `TECH_SPEC.md` §4.1；`PRD.md` §4 系统不变量第 3 条；`ACCEPTANCE_CRITERIA.md` AC-LED-01
- Evidence: `net_delta = balance_deltas(new_tx) - balance_deltas(old_tx)` 只规定了账户行按 ID 升序锁定，没有规定先对被修改或删除的 `transactions` 行执行 `FOR UPDATE`，也没有版本号。假设旧支出为 100，账户余额为 900，两个并发请求分别把它改成 200 和 300。两个请求都读到旧值 100，随后依次拿到账户锁并应用 -100 与 -200，最终流水为 300 但余额为 600，正确余额应为 700。
- Impact: 账户行锁只能串行化增量，不能保证增量基于最终的旧流水计算。并发编辑、删除与批次撤销会把 `current_balance` 推离流水重算结果，`AC-LED-01` 失败且后续所有统计和备份都继承错误。
- Recommendation: 单笔 PUT/DELETE 先锁定目标流水并读取旧值，再按账户 ID 升序锁定所有受影响账户，最后更新流水和余额。批次操作先锁定 batch，再按流水 ID 顺序锁定成员流水，最后按账户 ID 升序锁账户。若使用乐观并发控制，则增加版本字段并在更新条件中校验版本，不能只依赖 `updated_at` 展示字段。补充两个并发编辑、编辑与删除、编辑与 rollback 的集成测试。
- Category: logic / performance
- Needs user decision: no

### CR-003 批次撤销没有定义手动修改或删除后的语义

- Severity: BLOCKER
- Location: `PRD.md` §3 模块 3；`TECH_SPEC.md` §4.1；`API_SPEC.md` §6；`UI_SPEC.md` §4.2
- Evidence: `transactions.import_batch_id` 只能标识来源批次，没有保存导入时的不可变快照、staging row 关联或版本状态。所有流水都可以通过 `PUT` 或 `DELETE` 修改，rollback 却规定“查出该批次全部 transactions，反向冲销，删除该批次流水”。设计没有说明已经被用户改分类、改金额、换账户或手动删除的流水如何处理。
- Impact: 用户修正过的导入流水会被整批撤销动作无提示删除。已经手动删除的流水不会出现在 rollback 查询结果中，返回的 `deleted_rows` 与原批次入库数不一致。rollback 与并发编辑同时发生时还会放大 CR-002 的余额风险。
- Recommendation: v1 选择一种明确且可验收的语义。推荐 rollback 在锁定 batch 和成员流水后，发现成员缺失或快照已变化就整体返回 `409 BATCH_MUTATED`，列出冲突流水，批次保持 `COMMITTED`，不做部分删除。为每条导入流水保存 `staging_id` 或不可变导入指纹，并保存导入时的核心字段快照。若产品必须支持部分撤销，则将批次状态扩展为可表达部分撤销并返回逐行结果，不能继续使用“整批撤销”这个全成功含义。
- Category: logic / api-data
- Needs user decision: yes

### CR-004 写接口幂等键缺少请求绑定、保留期和重复提交语义

- Severity: MAJOR
- Location: `TECH_SPEC.md` §3 的 `idempotency_keys`、§4.1；`API_SPEC.md` §5 和 §6；`UI_SPEC.md` §2
- Evidence: `idempotency_keys` 只有 `(user_id, idem_key, tx_id, created_at)`，没有请求指纹、接口范围、响应快照或过期策略。相同 key 携带不同金额、账户或类型时，设计会直接返回原 `tx_id`。`tx_id ON DELETE CASCADE` 会在删除流水时删除幂等记录，使同一个 key 后续又能创建新流水。导入 commit 和 rollback 没有幂等键或“重复请求返回上次结果”的契约，只有状态检查。
- Impact: 客户端重试时可能把新的用户意图静默吞掉。导入确认超时后再次提交可能得到不稳定的 409 或不同计数，前端无法判断上次是否已经成功。幂等表没有清理策略，长期运行会无限增长。
- Recommendation: 保存规范化请求哈希，key 与接口范围绑定。同 key 同 payload 返回同一结果，同 key 不同 payload 返回明确的 `409 IDEMPOTENCY_KEY_REUSED`。定义保留期和清理任务，删除流水后是否保留幂等 tombstone 要写入契约。对 import commit 至少锁定 batch 并让重复 commit 返回首次结果，或增加 commit 级幂等键。rollback 也要定义重复调用的幂等响应。
- Category: logic / api-data
- Needs user decision: no

### CR-005 `external_tx_id` 构造无法保证跨文件稳定去重

- Severity: BLOCKER
- Location: `PRD.md` §3 模块 3；`TECH_SPEC.md` §3 的 `uq_transactions_external`、§4.2；`ACCEPTANCE_CRITERIA.md` AC-IMP-05
- Evidence: 非退款行直接使用清洗后的交易单号，退款行使用 `交易单号:发生时间:金额`，同文件内重复时再按出现顺序追加 `:seq`。设计没有定义空交易单号、占位单号、同一交易单号对应多条业务记录、导出时间精度变化或文件行重排时的行为。按出现顺序追加的序号只对当前文件稳定，不能保证同一逻辑退款在另一个导出文件中得到同一个 key。
- Impact: 空单号会把多笔合法流水压到同一个唯一键，产生误跳过。文件行顺序变化会把同一笔部分退款再次导入。交易状态更新或同订单多条业务记录也可能被错误合并。`AC-IMP-05` 的重复上传和两笔部分退款验收无法稳定通过。
- Recommendation: 按平台定义事件身份。优先使用平台交易号、退款批次号或退款请求号，退款事件 key 必须包含稳定的退款事件 ID 与父订单 ID。保留 `event_type` 或等价命名空间，避免把原支付和退款混成同一字符串。没有稳定 ID 时使用规范化字段哈希并检测碰撞，碰撞行进入人工确认，不要使用文件行序号作为跨文件身份。增加空单号、重排文件、同订单多退款、重复导出和状态更新夹具。
- Category: logic / edge-case
- Needs user decision: no

### CR-006 退款原单配对与持久化关联不闭合

- Severity: BLOCKER
- Location: `TECH_SPEC.md` §4.2 判定顺序和 §4.3 退款回溯；`TECH_SPEC.md` §3 `transactions`；`PRD.md` §3 模块 3
- Evidence: 设计要求原消费行即使状态为“已全额退款”仍保留为 `EXPENSE`，另有退款行抵消，但退款判定只描述为“含退款状态且该行为退款入账行”，没有给出原消费行与退款入账行的确定性字段规则。原单找不到时按相同 `merchant_norm` 查最近一笔 `EXPENSE`，这在同一商户多笔订单、退款先于原单导入或跨文件导入时不具备唯一性。`parent_external_id` 只存在于 `import_staging_rows`，正式 `transactions` 没有父退款引用。
- Impact: 原消费行可能被误识别为退款，导致净支出少算或多算。最近商户回溯可能把退款归入错误分类。导入完成后无法从正式流水审计退款与原单关系，后续重新导入或修改分类也无法复用原关联。
- Recommendation: 为每个平台定义原支付行、退款行、原单状态更新的判定优先级，并明确全额退款与部分退款的原消费行都保留。正式流水保存稳定的父事件引用，或增加 `refund_of_transaction_id` 与 `parent_external_tx_id`。只有高置信度配对才自动回溯，无法确定时保留 `REFUND` 但置为待确认并要求用户选择分类。增加同商户多订单、退款先导入、跨月退款、全额和部分退款混合的验收样本。
- Category: logic / edge-case
- Needs user decision: no

### CR-007 解析器表头契约没有覆盖后续实际读取字段，且未定义 XLSX 类型值

- Severity: MAJOR
- Location: `TECH_SPEC.md` §4.2；`ACCEPTANCE_CRITERIA.md` AC-IMP-01、AC-IMP-02
- Evidence: 微信表头锚定只要求 `交易时间`、`交易类型`、`交易对方`、`收/支`、`金额(元)`，后续逻辑却读取 `当前状态`、交易单号、支付方式和商品说明。支付宝表头锚定只要求 `交易时间`、`交易分类`、`交易对方`、`收/支`、`金额`、`交易状态`，后续退款、去重和归类又依赖 `商品说明`、交易单号和支付方式。缺列或列名变体时，解析器可能已经通过表头检测，却以空字符串继续分类或生成错误 key。`openpyxl` 读取 XLSX 的日期单元格可能得到 `datetime`/`date` 或 Excel 数值，而通用时间解析只列出字符串格式。
- Impact: 不同导出渠道、字段自定义或列顺序下可能出现退款漏识别、内部划转误判、所有空单号碰撞或时间解析失败。动态表头的目标会被“检测通过后静默降级”抵消。
- Recommendation: 为微信 XLSX、微信 CSV、支付宝 CSV 分别建立字段别名和能力矩阵，区分必需列、可选列和缺失时的明确行为。必需身份/金额/时间/方向字段缺失时直接报可诊断的文件错误，商品说明等可选字段缺失时进入待确认而不是填假值。支持 Excel typed date/datetime、Excel serial date 和已带 offset 的时间值。增加列顺序变化、额外说明行、缺失可选列和字段别名夹具。
- Category: edge-case / testability
- Needs user decision: no

### CR-008 金额转分会静默截断超过两位小数的输入

- Severity: MAJOR
- Location: `TECH_SPEC.md` §4.2 通用预处理；`PRD.md` §4 系统不变量第 1 条；`ACCEPTANCE_CRITERIA.md` AC-IMP-02
- Evidence: 设计规定使用 `int(Decimal(s) * 100)`，但没有检查乘 100 后是否为整数。`1.239` 会被截成 123 分，解析结果与源文件不一致。对空值、零值、括号负数、Unicode 空格和不同金额列的选择也没有统一错误语义，而正式表只接受 `amount_cents > 0`。
- Impact: 对账出现静默分差，且错误发生在解析层时不容易从总额差异定位到具体行。零金额或异常金额可能在不同路径分别变成解析错误、无效行或数据库错误。
- Recommendation: 金额清洗后要求 Decimal 的小数位不超过 2，或明确采用一种舍入规则并在预览中展示舍入结果。财务导入建议对非整数分直接报行号和原始值。统一定义空值、零值、负号、括号、收入/支出金额列和退款金额列的处理，不让 `int()` 隐式承担业务规则。
- Category: logic / edge-case
- Needs user decision: no

### CR-009 内部划转的记忆表只能记住单边账户

- Severity: MAJOR
- Location: `PRD.md` §3 模块 3；`TECH_SPEC.md` §3 `payment_account_mappings`；`UI_SPEC.md` §4.1；`API_SPEC.md` §6
- Evidence: `payment_account_mappings` 的唯一键是 `(user_id, source, raw_pay_method)`，只有一个 `account_id`。但产品和 UI 都承诺 `TRANSFER` 可记住转出账户与转入账户双边映射。`POST /imports/{batch_id}/commit` 的 `pay_method_mappings` 也只有单个 `account_id`，没有转账类型、对手账户或双边规则字段。同一原始文案在零钱提现、余额宝转入、信用卡还款等场景中不能由一个单边映射唯一确定双边账户。
- Impact: 首次人工选择可以入库，但“已记忆的自动回填”无法实现，或者错误地把同一个账户同时填到两侧。错误转入账户会让两个账户余额同时失真，直接违反 AC-IMP-04。
- Recommendation: 选择并写清一种产品语义。若 v1 不要求记忆转账对手账户，就从 UI 和 PRD 移除该承诺。若必须保留，增加按来源、规范化交易类型、原始支付方式和对手文案组成键的双边映射，并在 commit 时原子 upsert。普通付款方式映射和转账双边映射分开定义，避免复用单边表造成歧义。
- Category: api-data / logic
- Needs user decision: yes

### CR-010 导入 commit 没有规定服务端的逐行权威校验

- Severity: BLOCKER
- Location: `API_SPEC.md` §6 `POST /imports/{batch_id}/commit`；`UI_SPEC.md` §4.1；`TECH_SPEC.md` §3 `transactions` 和 §4.1
- Evidence: commit 行为只写了检查 batch 为 `PREVIEW`、保存记忆规则、插入 `include=true` 行和更新状态，没有规定 `staging_id` 必须属于该 batch 和当前用户，也没有规定请求中的 `account_id`、`to_account_id`、`category_id` 必须与 staging 行类型一致、属于当前用户、未归档且 flow type 正确。没有定义 rows 缺失、重复、未知 ID 或 `include=true` 缺少必需字段的错误。UI 禁用按钮不能替代服务端校验。
- Impact: 恶意或过期客户端可以提交别的批次行、跨用户 ID 或与预览类型不一致的字段。即使部分错误被 DDL CHECK 拒绝，API 仍可能返回 500 或部分写入，而不是可处理的 400/409。批次状态与余额结果会变得不可预测。
- Recommendation: commit 先锁定 batch 并在同一事务内加载全部请求行，验证 batch、用户、行集合、类型、账户、分类、归档状态、转账双边和记忆规则，再执行任何写入。明确 rows 是“完整决策集”还是允许省略，未知/重复/跨 batch 行返回稳定错误码和行级 detail。校验失败时批次、规则、流水和余额全部不变。
- Category: api-data / security
- Needs user decision: no

### CR-011 两级分类和预算层级只写在注释/API中，没有形成完整约束

- Severity: MAJOR
- Location: `TECH_SPEC.md` §3 `categories`、`transactions`、`budgets`；`API_SPEC.md` §4、§7
- Evidence: `categories.parent_id` 只引用 `categories(id)`，没有数据库级别的同用户、父分类为一级分类、父子 `flow_type` 一致约束。`transactions` 的 CHECK 只要求非 `TRANSFER` 时 `category_id IS NOT NULL`，没有保证目标是二级分类。`budgets.category_id` 也没有保证目标是支出类一级分类，尽管 API 字段名是 `category_l1_id`。
- Impact: 服务层任一遗漏就能产生一级分类挂流水、收入分类挂支出、跨用户或跨类型父子关系。统计 JOIN、批量改分类、预算聚合会得到无法解释的结果，甚至让一级分类总和与月度总数不等。
- Recommendation: 明确数据库和服务层各自承担的约束。至少在所有写路径统一校验同用户、父级为一级、flow type 一致、流水分类为二级、预算分类为支出一级。若设计声称数据库硬保护，则增加复合外键和必要的约束触发器，禁止通过直接 SQL 或并发写入绕过两级结构。预算表字段统一命名为 `category_l1_id` 或明确 `category_id` 的层级含义。
- Category: api-data / logic
- Needs user decision: no

### CR-012 物理删除 API 与实际外键依赖不一致

- Severity: MAJOR
- Location: `API_SPEC.md` §3、§4；`TECH_SPEC.md` §3 的 `ON DELETE` 约束
- Evidence: API 只以“存在历史流水”作为账户或分类物理删除条件。但账户被 `payment_account_mappings.account_id ON DELETE RESTRICT` 引用时，即使没有流水也不能删除。分类被 `merchant_rules`、`keyword_rules`、`budgets` 引用时同样会被 RESTRICT 阻止。一级分类存在子分类时，`categories.parent_id ON DELETE RESTRICT` 也会阻止删除父分类，即使整个子树没有流水。
- Impact: API 宣称返回 204 的请求会落成未处理的外键异常或不稳定的 409。用户无法删除无历史流水但有旧映射/预算的资源，前端也没有可解释的处理路径。
- Recommendation: 把“被引用”定义为所有依赖，而不是只有 transactions。推荐在服务层以统一的依赖检查返回明确 409，并提供删除规则/映射/预算或先归档的操作。若允许删除父分类，必须在同一事务中明确删除无流水子分类，否则 API 应要求先删除子分类。所有外键冲突都要映射为稳定业务错误码。
- Category: api-data / feasibility
- Needs user decision: yes

### CR-013 归档对象的新写入、历史展示和资产总额口径未闭合

- Severity: MAJOR
- Location: `PRD.md` §3 模块 5；`API_SPEC.md` §3、§4、§7；`UI_SPEC.md` §2、§5、§7；`TECH_SPEC.md` §4.4
- Evidence: UI 新建记账只展示未归档分类，编辑历史分类时保留已停用分类。账户接口默认不返回归档账户，但没有说明 `total_balance_cents` 是否包含被隐藏账户。统计接口的分类列表和预算列表也没有说明是否保留已归档一级分类。API 没有禁止新流水、导入 commit、支付方式映射或预算继续指向归档账户/分类。
- Impact: 一个仍有余额的归档账户可能从总资产中消失。归档分类如果在报表中被过滤，一级分类之和会少于月度总净支出。新导入可能自动回填已归档对象，导致用户无法在正常 UI 中修正或出现历史与新写入口径不一致。
- Recommendation: 明确归档只影响新写入口和默认列表，不影响历史 JOIN、统计和审计展示。账户总资产要么包含所有账户余额，要么归档前强制余额为零并写入约束。新建、编辑、导入、规则和预算写入统一拒绝归档对象，历史流水仍返回名称与“已停用”标记。统计和预算接口明确是否返回已归档分类，并保证与三数相等规则一致。
- Category: logic / api-data
- Needs user decision: yes

### CR-014 预览批次没有生命周期，重复标记也可能过期

- Severity: MINOR
- Location: `TECH_SPEC.md` §3 `import_batches`、`import_staging_rows`；`API_SPEC.md` §6；`UI_SPEC.md` §4
- Evidence: batch 只有 `PREVIEW`、`COMMITTED`、`ROLLED_BACK` 三种状态，没有过期、放弃预览或清理接口。历史接口只返回后两种状态，长期未提交的 staging rows 会持续占用数据库。`is_duplicate` 在 preview 时对照正式表计算，另一个并发批次在 preview 后提交时，原标记就不再是最终事实。
- Impact: 预览垃圾数据无限增长，旧预览可能引用已归档或已删除的账户/分类。用户看到“非重复”后提交时可能变成 skipped，摘要与最终结果不一致。
- Recommendation: 增加明确的 PREVIEW TTL、清理任务和过期错误码，或提供放弃预览接口。把 preview duplicate 标记定义为提示值，commit 在锁定 batch 后重新做最终冲突判断并返回权威 imported/skipped 计数。不要把过期预览静默当作可提交。
- Category: performance / api-data
- Needs user decision: no

### CR-015 统一统计引擎没有定义可复用的筛选范围，三数严格相等可能被接口破坏

- Severity: BLOCKER
- Location: `PRD.md` §4 系统不变量第 5 条和 §3 模块 4；`TECH_SPEC.md` §4.4；`API_SPEC.md` §5、§7；`ACCEPTANCE_CRITERIA.md` AC-STAT-01、AC-STAT-03
- Evidence: `GET /transactions` 支持类型、一级/二级分类、账户、关键字、批次和分页，响应又声称 `net_expense_cents` 与统一统计引擎按相同筛选条件计算。`stats/monthly` 只接收 month，预算只接收 month，没有定义这些筛选如何复用。没有说明列表聚合是整套筛选结果还是当前页，账户筛选命中转入账户时如何处理，归档分类是否参与分类总和也没有契约。
- Impact: 页面可能显示当前页的流水和全筛选结果的总额，或把归档分类从分类列表过滤后造成一级分类之和少于总净支出。下钻、批量改分类和预算会出现不同口径，直接违反 AC-STAT-01。
- Recommendation: 定义一个后端共享的交易范围查询契约，明确时间边界、类型、分类、账户两侧、关键字、批次、归档维度和分页顺序。所有聚合先应用同一范围再分页，响应字段明确是全范围聚合还是当前页聚合。月度总览、列表、下钻和预算都复用同一 SQL/服务函数，并增加带归档分类、退款为负、转账双边账户和筛选分页的相等性测试。
- Category: logic / testability
- Needs user decision: no

### CR-016 预算 DDL、API 和负数净支出展示没有完全对齐

- Severity: MAJOR
- Location: `TECH_SPEC.md` §3 `budgets`、§4.4；`API_SPEC.md` §7；`UI_SPEC.md` §6；`DESIGN_SYSTEM.md` §3.2
- Evidence: API 使用 `category_l1_id`，DDL 使用泛化的 `category_id` 且没有 L1/EXPENSE 约束。API 用 `amount_cents: null` 表示清除，但 DDL 是 `NOT NULL`，没有定义是 DELETE、软删除还是 upsert。`copy-previous` 的行为写成“覆盖或跳过由服务端显式覆盖目标月配置”，没有请求参数或固定语义。统计引擎对 `budget_cents` 为空的 `UNSET` 分支没有写入公式。净支出为负时 UI 将进度置 0%，API 的 `remaining_cents` 是否返回大于预算的数值也未定义。
- Impact: 客户端无法稳定实现清除预算和复制预算。预算可能被写到收入类或二级分类。未设预算时可能除以 null，退款大于支出时 API 与 UI 显示不同。
- Recommendation: 统一预算字段和层级，服务与数据库都限制为支出一级分类。明确 `amount_cents=null` 的原子删除语义和响应。为 copy-previous 选择固定的 replace 或 keep-existing 语义，必要时显式传 mode。先处理 `UNSET`，再计算消耗率。明确负数净支出的 `remaining_cents` 是数学值还是上限到预算，并让 API 与 UI 使用同一规则。
- Category: api-data / logic
- Needs user decision: yes

### CR-017 JWT 生命周期与 401 契约不完整

- Severity: MAJOR
- Location: `TECH_SPEC.md` §1；`API_SPEC.md` §2；`PAGE_STRUCTURE.md` §2；`PRD.md` §3 模块 2
- Evidence: 技术栈只指定 JWT HS256，登录响应只有 `access_token` 和 `token_type`，没有 `exp`、`iat`、有效期或 `expires_in`。前端却要求 401 时统一清理 Token 并提示过期。没有定义时钟偏差、服务重启、密钥轮换或无刷新 Token 的过期行为。
- Impact: 实现者可能生成永不过期 Token，或在 Token 过期时无法让客户端预知和恢复。不同端会出现“仍保存登录态但每次请求 401”的状态，安全验收与联调结果不一致。
- Recommendation: 明确 JWT 必需 claims、有效期、时钟容忍、401 错误码和客户端清理规则。v1 若不做 refresh token，就明确重新登录流程并在登录响应返回 `expires_in`。密钥配置、启动校验和轮换策略至少写出可执行边界，不要让 `PyJWT` 默认行为决定安全契约。
- Category: security / api-data
- Needs user decision: no

### CR-018 Capacitor 本地联调与生产 HTTPS/CORS 契约不完整

- Severity: MAJOR
- Location: `UI_SPEC.md` §1；`TECH_SPEC.md` §5；`PAGE_STRUCTURE.md` §2；`ACCEPTANCE_CRITERIA.md` AC-AND-01、AC-AND-03
- Evidence: 登录页只允许本地 `http://localhost` 和 `http://10.0.2.2`，没有物理 Android 设备访问局域网服务时的地址策略。技术规格提到 debug 允许 cleartext，却没有写 Android manifest 的 `usesCleartextTraffic`、Network Security Config 的允许域名和构建变体边界。动态 serverUrl 让原生 WebView 的 `capacitor://localhost` 请求跨域访问 API，但 CORS 允许源没有定义。切换 serverUrl 后是否清理旧 Token 也没有规定。
- Impact: 模拟器、真机和桌面浏览器会出现不同的登录结果。debug 可能被 cleartext 策略拦截，生产可能误放行 HTTP，CORS 会导致页面看似能打开但 API 请求失败。切换到另一台服务器时旧 Token 可能被发送到新地址。
- Recommendation: 写出 web、Android emulator、Android physical device 三种 base URL 规则，明确 debug 允许的 host 和生产只允许 HTTPS。配置并验证 `capacitor://localhost` 与网页 origin 的 CORS allowlist，禁止通配符携带敏感请求。serverUrl 变化时原子清除旧 Token 或把 Token 绑定到 server origin。把 Network Security Config、manifest、构建变体和 AC-AND-01 的真机/模拟器矩阵写入验收。
- Category: feasibility / security
- Needs user decision: no

### CR-019 API 错误码和状态冲突不足以驱动前端状态机

- Severity: MAJOR
- Location: `API_SPEC.md` §1、§2、§4、§6、§7；`UI_SPEC.md` §4、§5；`PAGE_STRUCTURE.md` §2
- Evidence: 全局错误格式要求 `detail`，登录失败示例却省略 `detail`。设计只示例了账户/分类删除错误，没有为 batch 已提交、预览过期、幂等 key 复用、批次已修改、导入行缺字段、归档对象写入、预算复制冲突等定义稳定错误码。commit 只返回两个计数，rollback 只返回删除条数，没有冲突或逐行结果结构。
- Impact: 前端只能依赖中文 message 或状态码猜测下一步，无法区分“可重试”“需要重新预览”“需要用户处理冲突”和“已成功可安全刷新”。异常路径容易重复提交或错误地清空预览表单。
- Recommendation: 统一错误 envelope，明确 `detail` 是否可省略及其类型。为所有状态冲突和财务写入失败定义稳定 code、HTTP status、可重试性和资源状态。导入 commit 至少返回逐行错误或冲突 ID，rollback 返回冲突列表和批次最终状态。前端只依赖 code 驱动状态机，中文 message 只做展示。
- Category: api-data / feasibility
- Needs user decision: no

### CR-020 分类准确率验收不可复现，正则规则也缺少安全边界

- Severity: MAJOR
- Location: `TECH_SPEC.md` §4.3；`ACCEPTANCE_CRITERIA.md` AC-IMP-06；`PRD.md` §3 模块 3
- Evidence: AC-IMP-06 要求排除个人扫码后自动分类准确率至少 85%，记忆命中率 100%，但没有固定账单夹具、人工标签、统计分母、规则版本和“同商户”的归一化定义。`keyword_rules.is_regex` 允许用户保存正则，设计没有无效正则、优先级相同、灾难性回溯或匹配超时处理。`merchant_rules` 只按商户名和 flow type 记忆，无法表达同一商户不同商品说明需要不同分类的范围。
- Impact: 不同规则种子、真实账单版本和实现顺序会得到不同准确率，验收无法判断通过与否。坏正则可能让预览请求超时，过宽的商户记忆会把后续合法交易错误归类。
- Recommendation: 提供版本化的脱敏样本集和人工标注结果，定义准确率分母、未确认行是否排除和规则变更后的重新验收方式。保存规则时编译并拒绝无效/不安全正则，定义相同 priority 的稳定顺序。对需要商品上下文的记忆支持商户加商品特征，或把“记住商户”明确限定为商户级规则并在 UI 说明其影响。
- Category: testability / performance
- Needs user decision: yes

### CR-021 文件上传缺少资源上限和解析超时边界

- Severity: MINOR
- Location: `TECH_SPEC.md` §2、§4.2；`API_SPEC.md` §6；`ACCEPTANCE_CRITERIA.md` AC-IMP-01、AC-IMP-02
- Evidence: 预览接口没有文件大小、行数、单元格数、解析耗时或并发限制。XLSX 虽使用 `read_only=True`，CSV 和正则规则仍可能让单次请求占用大量 CPU/内存，预览 staging 也会把结果写入数据库。
- Impact: 一个异常大文件或多次并发上传就能拖慢自托管服务，造成正常记账超时。失败请求若没有清理策略，还会留下不完整批次或大量暂存行。
- Recommendation: 增加可配置的文件大小、行数和解析超时上限，超过上限返回明确 413/422。CSV 采用流式读取，预览写入失败要回滚并清理临时资源，日志记录文件大小与行数。只加必要的边界，不引入异步任务队列或插件框架。
- Category: performance / stability
- Needs user decision: no

## What NOT to change

- 保留所有金额以整数分存储，数据库使用 `BIGINT`，前端只做格式化展示，禁止用浮点数承担财务计算。
- 保留 `TRANSFER` 不进入收支统计、`REFUND` 以正金额冲减支出、退款按退款发生时间归属月份的统一口径。
- 保留 UTC+8 的月初左闭右开区间，并继续使用 `TIMESTAMPTZ` 保存实际时刻。
- 保留账户余额与流水增删改、导入提交、批次撤销处于同一数据库事务内。账户按确定顺序锁行的思路应继续使用，但必须补上流水行锁或版本校验。
- 保留数据库对已有关联历史流水的账户和分类使用 `ON DELETE RESTRICT`，历史对象采用归档并在报表中保留可追溯名称。需要修正的是所有依赖表的删除语义和归档后的新写入规则。
- 保留预览 staging 与正式 transactions 隔离，预览阶段不污染正式流水。`is_duplicate` 可以继续作为预览提示，数据库唯一索引继续作为最终去重底线，两者职责不同。
- 保留微信与支付宝解析器物理隔离、动态表头定位、结构破坏时显式报错、四级分类优先级和待确认置顶。需要补齐的是字段别名、事件身份和真实账单夹具。
- 保留前端 Loading 防连点与服务端幂等键。前者是交互反馈，后者是跨请求财务保护，不属于可互相替代的重复校验。
- 保留统一统计引擎，网页、安卓、报表、下钻和预算均从同一后端聚合口径消费。需要把筛选范围和归档维度写成共享契约。
- 保留 v1 不做离线双向合并、范围冻结和双平台导入的产品边界，避免用未定义的扩展能力掩盖当前账务闭环问题。

STATUS: CHANGES_REQUESTED
