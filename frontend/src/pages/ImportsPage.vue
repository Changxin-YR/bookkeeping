<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ApiError, apiRequest } from "@/api/client";
import type {
  ImportBatchListResponse,
  ImportBatchOut,
  ImportCommitRequest,
  ImportCommitResponse,
  ImportPreviewResponse,
  ImportRollbackResponse,
  ImportRowOut,
  ImportSource,
  MatchSource,
} from "@/api/types";
import { useAccountsStore } from "@/stores/accounts";
import { useCategoriesStore } from "@/stores/categories";
import { generateIdempotencyKey } from "@/utils/idempotency";
import { formatTxAmount, formatYuan } from "@/utils/money";
import { formatUtc8Day, formatUtc8Time } from "@/utils/time";

const accountsStore = useAccountsStore();
const categoriesStore = useCategoriesStore();

const activeTab = ref<"NEW" | "HISTORY">("NEW");

// Step 1: Upload
const uploadSource = ref<ImportSource>("WECHAT");
const selectedFile = ref<File | null>(null);
const uploading = ref(false);
const errorMessage = ref("");
const successMessage = ref("");

// Step 2: Preview state
const preview = ref<ImportPreviewResponse | null>(null);
const commitIdemKey = ref<string>("");
const committing = ref(false);
const abandoning = ref(false);

interface EditableRowState {
  include: boolean;
  account_id: number | null;
  to_account_id: number | null;
  category_id: number | null;
  note: string;
  remember_merchant: boolean;
  remember_transfer: boolean;
}

const rowStates = reactive<Record<number, EditableRowState>>({});
const rowErrors = reactive<Record<number, string>>({});
const payMethodMap = reactive<Record<string, { account_id: number | null; remember: boolean }>>({});

// History tab
const batches = ref<ImportBatchOut[]>([]);
const historyLoading = ref(false);
const rollbackTarget = ref<ImportBatchOut | null>(null);
const rollingBack = ref(false);
const mutatedDetail = ref<{ expected_rows: number; actual_rows: number; mutated_transaction_ids: number[] } | null>(null);

const activeAccounts = computed(() => accountsStore.items.filter((a) => !a.is_archived));
const expenseL2 = computed(() =>
  categoriesStore.byFlow("EXPENSE", false).flatMap((l1) =>
    l1.children.map((l2) => ({ id: l2.id, label: `${l1.name} / ${l2.name}` })),
  ),
);
const incomeL2 = computed(() =>
  categoriesStore.byFlow("INCOME", false).flatMap((l1) =>
    l1.children.map((l2) => ({ id: l2.id, label: `${l1.name} / ${l2.name}` })),
  ),
);

function needsAttention(row: ImportRowOut): boolean {
  if (row.is_duplicate) return false;
  const st = rowStates[row.staging_id];
  if (!st || !st.include) return false;
  if (row.id_collision || row.match_source === "UNCONFIRMED") return true;
  if (row.tx_type === "TRANSFER") {
    return st.account_id === null || st.to_account_id === null || st.account_id === st.to_account_id;
  }
  return st.account_id === null || st.category_id === null;
}

const orderedRows = computed(() => {
  if (!preview.value) return [];
  const attention: ImportRowOut[] = [];
  const normal: ImportRowOut[] = [];
  for (const row of preview.value.rows) {
    if (needsAttention(row)) {
      attention.push(row);
    } else {
      normal.push(row);
    }
  }
  return [...attention, ...normal];
});

const missingValidationCount = computed(() => {
  if (!preview.value) return 0;
  let count = 0;
  for (const row of preview.value.rows) {
    if (row.is_duplicate) continue;
    const st = rowStates[row.staging_id];
    if (!st || !st.include) continue;
    if (row.id_collision) {
      count += 1;
      continue;
    }
    if (row.tx_type === "TRANSFER") {
      if (st.account_id === null || st.to_account_id === null || st.account_id === st.to_account_id) count += 1;
    } else if (st.account_id === null || st.category_id === null) {
      count += 1;
    }
  }
  return count;
});

function matchSourceLabel(source: MatchSource): string {
  const map: Record<MatchSource, string> = {
    MERCHANT_RULE: "商户记忆",
    KEYWORD_RULE: "规则命中",
    PLATFORM_MAP: "平台映射",
    REFUND_TRACE: "退款回溯",
    UNCONFIRMED: "待确认",
    TRANSFER: "内部转账",
  };
  return map[source];
}

function handleFileChange(event: Event): void {
  const input = event.target as HTMLInputElement;
  selectedFile.value = input.files?.[0] ?? null;
}

function initPreviewState(res: ImportPreviewResponse): void {
  preview.value = res;
  commitIdemKey.value = generateIdempotencyKey();
  for (const key of Object.keys(rowStates)) delete rowStates[Number(key)];
  for (const key of Object.keys(rowErrors)) delete rowErrors[Number(key)];
  for (const key of Object.keys(payMethodMap)) delete payMethodMap[key];

  for (const method of res.unmapped_pay_methods) {
    payMethodMap[method] = { account_id: null, remember: true };
  }

  for (const row of res.rows) {
    rowStates[row.staging_id] = {
      include: !row.is_duplicate && !row.id_collision,
      account_id: row.suggested_account_id,
      to_account_id: row.suggested_to_account_id,
      category_id: row.tx_type === "TRANSFER" ? null : row.suggested_category_id,
      note: row.item_desc,
      remember_merchant: false,
      remember_transfer: false,
    };
  }
}

function applyPayMethodMapping(rawPayMethod: string): void {
  const entry = payMethodMap[rawPayMethod];
  if (!entry || entry.account_id === null || !preview.value) return;
  for (const row of preview.value.rows) {
    if (row.raw_pay_method === rawPayMethod && rowStates[row.staging_id]?.account_id === null) {
      rowStates[row.staging_id].account_id = entry.account_id;
    }
  }
}

async function handlePreviewUpload(): Promise<void> {
  if (!selectedFile.value || uploading.value) return;
  uploading.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const form = new FormData();
    form.append("source", uploadSource.value);
    form.append("file", selectedFile.value);
    const res = await apiRequest<ImportPreviewResponse>("/imports/preview", {
      method: "POST",
      body: form,
      timeoutMs: 60000,
    });
    initPreviewState(res);
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "账单解析失败，请检查文件格式";
  } finally {
    uploading.value = false;
  }
}

async function handleAbandon(): Promise<void> {
  if (!preview.value || abandoning.value) return;
  abandoning.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<void>(`/imports/${preview.value.batch_id}`, { method: "DELETE" });
    preview.value = null;
    selectedFile.value = null;
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "放弃预览失败";
  } finally {
    abandoning.value = false;
  }
}

async function handleCommit(): Promise<void> {
  if (!preview.value || committing.value || missingValidationCount.value > 0) return;
  committing.value = true;
  errorMessage.value = "";
  for (const key of Object.keys(rowErrors)) delete rowErrors[Number(key)];

  const nonDuplicateRows = preview.value.rows.filter((r) => !r.is_duplicate);
  const payload: ImportCommitRequest = {
    pay_method_mappings: Object.entries(payMethodMap)
      .filter(([, v]) => v.account_id !== null)
      .map(([raw_pay_method, v]) => ({
        raw_pay_method,
        account_id: v.account_id!,
        remember: v.remember,
      })),
    rows: nonDuplicateRows.map((r) => {
      const st = rowStates[r.staging_id];
      return {
        staging_id: r.staging_id,
        include: st.include,
        account_id: st.account_id,
        to_account_id: r.tx_type === "TRANSFER" ? st.to_account_id : null,
        category_id: r.tx_type === "TRANSFER" ? null : st.category_id,
        note: st.note,
        remember_merchant: st.remember_merchant,
        remember_transfer: st.remember_transfer,
      };
    }),
  };

  try {
    const res = await apiRequest<ImportCommitResponse>(`/imports/${preview.value.batch_id}/commit`, {
      method: "POST",
      body: payload,
      headers: { "Idempotency-Key": commitIdemKey.value },
      timeoutMs: 120000,
    });
    successMessage.value = `批次 #${res.batch_id} 入库完成：新增 ${res.imported_rows} 条，跳过 ${res.skipped_rows} 条`;
    preview.value = null;
    selectedFile.value = null;
    activeTab.value = "HISTORY";
    await Promise.all([fetchBatches(), accountsStore.fetchAccounts(false)]);
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.code === "IMPORT_VALIDATION_FAILED" && Array.isArray(err.detail)) {
        for (const item of err.detail as Array<{ staging_id?: number; message?: string }>) {
          if (item.staging_id) {
            rowErrors[item.staging_id] = item.message ?? "校验失败";
          }
        }
        errorMessage.value = "部分行校验未通过，请查看高亮错误提示";
      } else if (err.code === "PREVIEW_EXPIRED") {
        errorMessage.value = "当前预览已超过 24 小时有效期，请重新上传解析";
      } else {
        errorMessage.value = err.message;
      }
    } else {
      errorMessage.value = "确认入库失败，请重试";
    }
  } finally {
    committing.value = false;
  }
}

async function fetchBatches(): Promise<void> {
  historyLoading.value = true;
  errorMessage.value = "";
  try {
    const res = await apiRequest<ImportBatchListResponse>("/imports/batches");
    batches.value = res.items;
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载批次历史失败";
  } finally {
    historyLoading.value = false;
  }
}

async function confirmRollback(): Promise<void> {
  if (!rollbackTarget.value || rollingBack.value) return;
  rollingBack.value = true;
  errorMessage.value = "";
  mutatedDetail.value = null;
  try {
    const res = await apiRequest<ImportRollbackResponse>(`/imports/${rollbackTarget.value.batch_id}/rollback`, {
      method: "POST",
      headers: { "Idempotency-Key": generateIdempotencyKey() },
      timeoutMs: 120000,
    });
    successMessage.value = `批次 #${res.batch_id} 已整批撤销，删除 ${res.deleted_rows} 条流水并精确回退账户余额`;
    rollbackTarget.value = null;
    await Promise.all([fetchBatches(), accountsStore.fetchAccounts(false)]);
  } catch (err) {
    if (err instanceof ApiError && err.code === "BATCH_MUTATED") {
      errorMessage.value = "撤销已拒绝：该批次存在导入后被手动修改或删除的流水";
      mutatedDetail.value = err.detail as {
        expected_rows: number;
        actual_rows: number;
        mutated_transaction_ids: number[];
      };
      rollbackTarget.value = null;
    } else {
      errorMessage.value = err instanceof ApiError ? err.message : "批次撤销失败";
    }
  } finally {
    rollingBack.value = false;
  }
}

onMounted(async () => {
  try {
    await Promise.all([
      accountsStore.fetchAccounts(false),
      categoriesStore.fetchCategories(false),
      fetchBatches(),
    ]);
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载基础数据失败";
  }
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-xl font-bold text-[var(--text-primary)]">微信 & 支付宝账单导入</h1>
      <div class="flex bg-[var(--bg-subtle)] p-1 rounded-lg text-sm">
        <button
          type="button"
          class="px-3.5 py-1.5 rounded-md font-medium"
          :class="activeTab === 'NEW' ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
          @click="activeTab = 'NEW'"
        >
          新建导入
        </button>
        <button
          type="button"
          class="px-3.5 py-1.5 rounded-md font-medium"
          :class="activeTab === 'HISTORY' ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
          @click="activeTab = 'HISTORY'; fetchBatches()"
        >
          导入批次历史
        </button>
      </div>
    </div>

    <div
      v-if="errorMessage"
      role="alert"
      class="px-3.5 py-3 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm space-y-1"
    >
      <div class="font-medium">{{ errorMessage }}</div>
      <div v-if="mutatedDetail" class="text-xs">
        期望条数 {{ mutatedDetail.expected_rows }}，当前剩余 {{ mutatedDetail.actual_rows }}，冲突流水 ID：
        {{ mutatedDetail.mutated_transaction_ids.join(", ") || "存在已删流水" }}
      </div>
    </div>

    <div
      v-if="successMessage"
      class="px-3.5 py-3 rounded-lg bg-[var(--semantic-income-bg)] text-[var(--semantic-income)] text-sm"
    >
      {{ successMessage }}
    </div>

    <!-- Tab 1: New Import -->
    <template v-if="activeTab === 'NEW'">
      <!-- Step 1: Upload -->
      <div
        v-if="!preview"
        class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-6 space-y-4"
      >
        <div class="flex gap-3">
          <button
            type="button"
            class="px-4 py-2 rounded-lg border text-sm font-medium"
            :class="
              uploadSource === 'WECHAT'
                ? 'border-[var(--brand-primary)] bg-blue-50 text-[var(--brand-primary)]'
                : 'border-[var(--border-default)] text-[var(--text-secondary)]'
            "
            @click="uploadSource = 'WECHAT'"
          >
            微信账单（.xlsx / .csv）
          </button>
          <button
            type="button"
            class="px-4 py-2 rounded-lg border text-sm font-medium"
            :class="
              uploadSource === 'ALIPAY'
                ? 'border-[var(--brand-primary)] bg-blue-50 text-[var(--brand-primary)]'
                : 'border-[var(--border-default)] text-[var(--text-secondary)]'
            "
            @click="uploadSource = 'ALIPAY'"
          >
            支付宝账单（.csv）
          </button>
        </div>

        <div class="border-2 border-dashed border-[var(--border-default)] rounded-xl p-6 text-center space-y-3">
          <input
            type="file"
            :accept="uploadSource === 'WECHAT' ? '.xlsx,.csv' : '.csv'"
            class="text-sm"
            @change="handleFileChange"
          />
          <p class="text-xs text-[var(--text-secondary)]">
            单文件上限 10 MB / 10,000 行；预览阶段不会写入正式账本，支持先核对金额与映射再入库。
          </p>
        </div>

        <button
          type="button"
          :disabled="!selectedFile || uploading"
          class="h-10 px-5 rounded-lg bg-[var(--brand-primary)] hover:bg-[var(--brand-primary-hover)] disabled:opacity-50 text-white text-sm font-semibold"
          @click="handlePreviewUpload"
        >
          {{ uploading ? "解析预览中..." : "解析预览" }}
        </button>
      </div>

      <!-- Step 2: Preview -->
      <div v-else class="space-y-4">
        <!-- Summary cards -->
        <div class="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-3.5">
            <div class="text-xs text-[var(--text-secondary)]">有效支出</div>
            <div class="text-base font-bold tabular-nums text-[var(--semantic-expense)] mt-0.5">
              {{ formatYuan(preview.summary.expense_cents) }}
            </div>
          </div>
          <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-3.5">
            <div class="text-xs text-[var(--text-secondary)]">有效收入</div>
            <div class="text-base font-bold tabular-nums text-[var(--semantic-income)] mt-0.5">
              {{ formatYuan(preview.summary.income_cents) }}
            </div>
          </div>
          <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-3.5">
            <div class="text-xs text-[var(--text-secondary)]">退款冲减</div>
            <div class="text-base font-bold tabular-nums text-[var(--semantic-refund)] mt-0.5">
              {{ formatYuan(preview.summary.refund_cents) }}
            </div>
          </div>
          <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-3.5">
            <div class="text-xs text-[var(--text-secondary)]">无效 / 重复 / 转账</div>
            <div class="text-sm font-semibold tabular-nums mt-1">
              {{ preview.summary.invalid_rows }} / {{ preview.summary.duplicate_rows_hint }} / {{ preview.summary.transfer_count }}
            </div>
          </div>
          <div class="bg-[var(--semantic-warning-bg)] rounded-xl border border-amber-200 p-3.5">
            <div class="text-xs text-[var(--semantic-warning)]">待确认 / 碰撞</div>
            <div class="text-base font-bold tabular-nums text-[var(--semantic-warning)] mt-0.5">
              {{ preview.summary.unconfirmed_count }} / {{ preview.summary.collision_count }}
            </div>
          </div>
        </div>

        <!-- Payment method mapping panel -->
        <div
          v-if="preview.unmapped_pay_methods.length > 0"
          class="bg-[var(--semantic-warning-bg)] rounded-xl border border-amber-200 p-4 space-y-2.5"
        >
          <div class="text-sm font-semibold text-[var(--semantic-warning)]">
            未映射支付方式（选择后自动回填下方空账户）
          </div>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            <div
              v-for="method in preview.unmapped_pay_methods"
              :key="method"
              class="bg-white rounded-lg p-2.5 flex items-center gap-2 border border-amber-200 text-xs"
            >
              <span class="font-medium truncate flex-1">{{ method }}</span>
              <select
                v-model="payMethodMap[method].account_id"
                class="h-8 px-2 rounded border border-[var(--border-default)]"
                @change="applyPayMethodMapping(method)"
              >
                <option :value="null">选择账户</option>
                <option v-for="acc in activeAccounts" :key="acc.id" :value="acc.id">{{ acc.name }}</option>
              </select>
              <label class="inline-flex items-center gap-1 shrink-0">
                <input v-model="payMethodMap[method].remember" type="checkbox" />
                记住
              </label>
            </div>
          </div>
        </div>

        <!-- Preview table (unconfirmed / attention rows pinned on top) -->
        <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] overflow-x-auto">
          <table class="w-full text-xs text-left">
            <thead class="bg-[var(--bg-subtle)] text-[var(--text-secondary)]">
              <tr>
                <th class="px-2.5 py-2.5">导入</th>
                <th class="px-2.5 py-2.5">时间</th>
                <th class="px-2.5 py-2.5">类型 / 归类来源</th>
                <th class="px-2.5 py-2.5">交易对方 / 商品说明</th>
                <th class="px-2.5 py-2.5 text-right">金额</th>
                <th class="px-2.5 py-2.5">账户（转账为双边）</th>
                <th class="px-2.5 py-2.5">分类与记忆</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--border-default)]">
              <tr
                v-for="row in orderedRows"
                :key="row.staging_id"
                :class="
                  rowErrors[row.staging_id]
                    ? 'bg-[var(--semantic-expense-bg)]'
                    : needsAttention(row)
                      ? 'bg-[var(--semantic-warning-bg)]'
                      : row.is_duplicate
                        ? 'opacity-50'
                        : ''
                "
              >
                <td class="px-2.5 py-2">
                  <input
                    v-if="!row.is_duplicate"
                    v-model="rowStates[row.staging_id].include"
                    type="checkbox"
                  />
                  <span v-else class="text-[11px] text-[var(--text-muted)]">重复</span>
                </td>
                <td class="px-2.5 py-2 tabular-nums whitespace-nowrap text-[var(--text-secondary)]">
                  {{ formatUtc8Day(row.occurred_at) }} {{ formatUtc8Time(row.occurred_at) }}
                </td>
                <td class="px-2.5 py-2 whitespace-nowrap space-y-1">
                  <div class="font-semibold">{{ row.tx_type }}</div>
                  <span
                    class="inline-block px-1.5 py-0.5 rounded-full text-[11px]"
                    :class="
                      row.match_source === 'UNCONFIRMED' || row.id_collision
                        ? 'bg-amber-100 text-[var(--semantic-warning)]'
                        : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                    "
                  >
                    {{ row.id_collision ? "ID碰撞-待确认" : matchSourceLabel(row.match_source) }}
                  </span>
                </td>
                <td class="px-2.5 py-2 max-w-[220px]">
                  <div class="font-medium truncate">{{ row.merchant || "—" }}</div>
                  <div class="text-[var(--text-secondary)] truncate">{{ row.item_desc || row.raw_tx_kind }}</div>
                  <div v-if="rowErrors[row.staging_id]" class="text-[var(--semantic-expense)] font-medium mt-0.5">
                    {{ rowErrors[row.staging_id] }}
                  </div>
                </td>
                <td class="px-2.5 py-2 text-right font-semibold tabular-nums whitespace-nowrap">
                  {{ formatTxAmount(row.tx_type, row.amount_cents) }}
                </td>
                <td class="px-2.5 py-2 space-y-1">
                  <select
                    v-model="rowStates[row.staging_id].account_id"
                    :disabled="row.is_duplicate || !rowStates[row.staging_id].include"
                    class="h-8 px-1.5 rounded border border-[var(--border-default)] bg-white w-36"
                  >
                    <option :value="null">{{ row.tx_type === "TRANSFER" ? "选转出账户" : "选账户" }}</option>
                    <option v-for="acc in activeAccounts" :key="acc.id" :value="acc.id">{{ acc.name }}</option>
                  </select>
                  <template v-if="row.tx_type === 'TRANSFER'">
                    <select
                      v-model="rowStates[row.staging_id].to_account_id"
                      :disabled="row.is_duplicate || !rowStates[row.staging_id].include"
                      class="block h-8 px-1.5 rounded border border-[var(--border-default)] bg-white w-36"
                    >
                      <option :value="null">选转入账户</option>
                      <option v-for="acc in activeAccounts" :key="acc.id" :value="acc.id">{{ acc.name }}</option>
                    </select>
                    <label class="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                      <input v-model="rowStates[row.staging_id].remember_transfer" type="checkbox" />
                      记住双边映射
                    </label>
                  </template>
                </td>
                <td class="px-2.5 py-2 space-y-1">
                  <template v-if="row.tx_type !== 'TRANSFER'">
                    <select
                      v-model="rowStates[row.staging_id].category_id"
                      :disabled="row.is_duplicate || !rowStates[row.staging_id].include"
                      class="h-8 px-1.5 rounded border border-[var(--border-default)] bg-white w-40"
                    >
                      <option :value="null">请选择分类</option>
                      <option
                        v-for="opt in row.tx_type === 'INCOME' ? incomeL2 : expenseL2"
                        :key="opt.id"
                        :value="opt.id"
                      >
                        {{ opt.label }}
                      </option>
                    </select>
                    <label
                      class="block text-[11px] text-[var(--text-secondary)]"
                      title="勾选后将作为该商户后续导入的默认分类"
                    >
                      <input v-model="rowStates[row.staging_id].remember_merchant" type="checkbox" class="mr-1" />
                      记住该商户默认分类
                    </label>
                  </template>
                  <span v-else class="text-[var(--text-muted)]">内部转账无分类</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Bottom action bar -->
        <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-4 flex flex-wrap items-center justify-between gap-3">
          <div class="text-sm">
            <span v-if="missingValidationCount > 0" class="text-[var(--semantic-expense)] font-medium">
              还有 {{ missingValidationCount }} 条待入库记录缺少账户/分类或存在碰撞，请修正或取消勾选
            </span>
            <span v-else class="text-[var(--semantic-income)] font-medium">
              所有已勾选记录已就绪，可确认入库
            </span>
          </div>
          <div class="flex gap-2">
            <button
              type="button"
              :disabled="abandoning || committing"
              class="h-10 px-4 rounded-lg bg-[var(--bg-subtle)] text-sm font-medium"
              @click="handleAbandon"
            >
              {{ abandoning ? "放弃中..." : "放弃本次预览" }}
            </button>
            <button
              type="button"
              :disabled="committing || missingValidationCount > 0"
              class="h-10 px-5 rounded-lg bg-[var(--brand-primary)] hover:bg-[var(--brand-primary-hover)] disabled:opacity-50 text-white text-sm font-semibold"
              @click="handleCommit"
            >
              {{ committing ? "入库中..." : "确认入库" }}
            </button>
          </div>
        </div>
      </div>
    </template>

    <!-- Tab 2: History -->
    <div v-else class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] overflow-x-auto">
      <div v-if="historyLoading" class="py-10 text-center text-sm text-[var(--text-secondary)]">加载批次历史中...</div>
      <div v-else-if="batches.length === 0" class="py-10 text-center text-sm text-[var(--text-secondary)]">暂无历史导入批次</div>
      <table v-else class="w-full text-sm text-left">
        <thead class="bg-[var(--bg-subtle)] text-xs text-[var(--text-secondary)]">
          <tr>
            <th class="px-4 py-2.5">批次 ID</th>
            <th class="px-4 py-2.5">平台</th>
            <th class="px-4 py-2.5">文件名</th>
            <th class="px-4 py-2.5">入库 / 跳过</th>
            <th class="px-4 py-2.5">状态</th>
            <th class="px-4 py-2.5 text-right">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-[var(--border-default)]">
          <tr v-for="b in batches" :key="b.batch_id">
            <td class="px-4 py-2.5 tabular-nums font-medium">#{{ b.batch_id }}</td>
            <td class="px-4 py-2.5">{{ b.source === "WECHAT" ? "微信" : "支付宝" }}</td>
            <td class="px-4 py-2.5 max-w-[260px] truncate">{{ b.filename }}</td>
            <td class="px-4 py-2.5 tabular-nums">{{ b.imported_rows }} / {{ b.skipped_rows }}</td>
            <td class="px-4 py-2.5">
              <span
                class="px-2 py-0.5 rounded-full text-xs font-medium"
                :class="
                  b.status === 'COMMITTED'
                    ? 'bg-[var(--semantic-income-bg)] text-[var(--semantic-income)]'
                    : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                "
              >
                {{ b.status }}
              </span>
            </td>
            <td class="px-4 py-2.5 text-right">
              <button
                v-if="b.status === 'COMMITTED'"
                type="button"
                class="text-xs font-medium text-[var(--semantic-expense)] hover:underline"
                @click="rollbackTarget = b"
              >
                整批撤销
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Rollback confirmation modal -->
    <div v-if="rollbackTarget" class="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
      <div class="w-full max-w-sm bg-[var(--bg-surface)] rounded-xl p-5 space-y-4 shadow-lg">
        <h2 class="text-base font-semibold">确认撤销批次 #{{ rollbackTarget.batch_id }}？</h2>
        <p class="text-sm text-[var(--text-secondary)]">
          将删除该批次全部 {{ rollbackTarget.imported_rows }} 条流水并精确回退关联账户余额。若其中任意流水曾被手动修改或删除，系统将拒绝撤销并列出冲突项。
        </p>
        <div class="flex justify-end gap-2">
          <button type="button" class="h-9 px-4 rounded-lg bg-[var(--bg-subtle)] text-sm" @click="rollbackTarget = null">
            取消
          </button>
          <button
            type="button"
            :disabled="rollingBack"
            class="h-9 px-4 rounded-lg bg-[var(--semantic-expense)] text-white text-sm font-semibold disabled:opacity-60"
            @click="confirmRollback"
          >
            {{ rollingBack ? "撤销中..." : "确认撤销" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
