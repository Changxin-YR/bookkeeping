<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ApiError, apiRequest } from "@/api/client";
import type { MonthlyStatsResponse, TransactionListResponse, TransactionOut, TxType } from "@/api/types";
import { useAccountsStore } from "@/stores/accounts";
import { useCategoriesStore } from "@/stores/categories";
import { formatTxAmount, formatYuan } from "@/utils/money";
import { currentUtc8Month, formatUtc8Day, formatUtc8Time, shiftMonth } from "@/utils/time";

const router = useRouter();
const accountsStore = useAccountsStore();
const categoriesStore = useCategoriesStore();

const month = ref(currentUtc8Month());
const filterTxType = ref<TxType | "">("");
const filterAccountId = ref<number | "">("");
const filterKeyword = ref("");

const page = ref(1);
const pageSize = 50;
const loading = ref(false);
const errorMessage = ref("");
const items = ref<TransactionOut[]>([]);
const total = ref(0);
const scopeNetExpenseCents = ref(0);
const scopeIncomeCents = ref(0);
const monthlyStats = ref<MonthlyStatsResponse | null>(null);

const selectedIds = ref<number[]>([]);
const batchCategoryId = ref<number | null>(null);
const batchSubmitting = ref(false);

const groupedByDay = computed(() => {
  const groups: Array<{ day: string; rows: TransactionOut[] }> = [];
  const map = new Map<string, TransactionOut[]>();
  for (const row of items.value) {
    const day = formatUtc8Day(row.occurred_at);
    const list = map.get(day);
    if (list) {
      list.push(row);
    } else {
      const next = [row];
      map.set(day, next);
      groups.push({ day, rows: next });
    }
  }
  return groups;
});

const allL2Categories = computed(() =>
  categoriesStore.tree.flatMap((l1) =>
    l1.is_archived ? [] : l1.children.filter((l2) => !l2.is_archived).map((l2) => ({ ...l2, l1Name: l1.name })),
  ),
);

function amountClass(txType: TxType): string {
  if (txType === "EXPENSE") return "text-[var(--semantic-expense)]";
  if (txType === "INCOME") return "text-[var(--semantic-income)]";
  if (txType === "REFUND") return "text-[var(--semantic-refund)]";
  return "text-[var(--semantic-transfer)]";
}

function txTypeLabel(txType: TxType): string {
  if (txType === "EXPENSE") return "支出";
  if (txType === "INCOME") return "收入";
  if (txType === "REFUND") return "退款";
  return "转账";
}

async function fetchData(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  selectedIds.value = [];
  try {
    if (page.value < 1) page.value = 1;
    const params = new URLSearchParams({
      month: month.value,
      page: String(page.value),
      page_size: String(pageSize),
    });
    if (filterTxType.value) params.set("tx_type", filterTxType.value);
    if (filterAccountId.value !== "") params.set("account_id", String(filterAccountId.value));
    if (filterKeyword.value.trim()) params.set("keyword", filterKeyword.value.trim());

    const [txRes, statsRes] = await Promise.all([
      apiRequest<TransactionListResponse>(`/transactions?${params.toString()}`),
      apiRequest<MonthlyStatsResponse>(`/stats/monthly?month=${month.value}`),
    ]);
    const maxPage = Math.max(1, Math.ceil(txRes.total / pageSize));
    if (page.value > maxPage) {
      page.value = maxPage;
      return await fetchData();
    }
    items.value = txRes.items;
    total.value = txRes.total;
    scopeNetExpenseCents.value = txRes.scope_net_expense_cents;
    scopeIncomeCents.value = txRes.scope_income_cents;
    monthlyStats.value = statsRes;
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载流水失败";
  } finally {
    loading.value = false;
  }
}

function toggleSelect(id: number): void {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((x) => x !== id);
  } else {
    selectedIds.value = [...selectedIds.value, id];
  }
}

async function applyBatchCategory(): Promise<void> {
  if (selectedIds.value.length === 0 || batchCategoryId.value === null || batchSubmitting.value) return;
  batchSubmitting.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<{ updated_count: number }>("/transactions/batch-category", {
      method: "POST",
      body: { transaction_ids: selectedIds.value, category_id: batchCategoryId.value },
    });
    batchCategoryId.value = null;
    await fetchData();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "批量修改分类失败";
  } finally {
    batchSubmitting.value = false;
  }
}

function resetFilters(): void {
  filterTxType.value = "";
  filterAccountId.value = "";
  filterKeyword.value = "";
  page.value = 1;
  void fetchData();
}

function applyFilters(): void {
  page.value = 1;
  void fetchData();
}

watch(month, () => {
  page.value = 1;
  void fetchData();
});

onMounted(async () => {
  try {
    await Promise.all([accountsStore.fetchAccounts(false), categoriesStore.fetchCategories(false)]);
    await fetchData();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载基础数据失败";
  }
});
</script>

<template>
  <div class="space-y-4">
    <!-- Month switcher + unified backend monthly stats strip -->
    <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
      <div class="flex items-center gap-2">
        <button
          type="button"
          class="min-w-[36px] min-h-[36px] rounded-lg bg-[var(--bg-subtle)] text-sm font-semibold"
          @click="month = shiftMonth(month, -1)"
        >
          ‹
        </button>
        <input
          v-model="month"
          type="month"
          class="h-9 px-2.5 rounded-lg border border-[var(--border-default)] text-sm font-semibold tabular-nums"
        />
        <button
          type="button"
          class="min-w-[36px] min-h-[36px] rounded-lg bg-[var(--bg-subtle)] text-sm font-semibold"
          @click="month = shiftMonth(month, 1)"
        >
          ›
        </button>
      </div>

      <div v-if="monthlyStats" class="flex items-center gap-5 text-sm">
        <div>
          <span class="text-[var(--text-secondary)] mr-1.5">净支出</span>
          <span class="font-bold tabular-nums text-[var(--semantic-expense)]">
            {{ formatYuan(monthlyStats.net_expense_cents) }}
          </span>
        </div>
        <div>
          <span class="text-[var(--text-secondary)] mr-1.5">总收入</span>
          <span class="font-bold tabular-nums text-[var(--semantic-income)]">
            {{ formatYuan(monthlyStats.income_cents) }}
          </span>
        </div>
      </div>
    </div>

    <!-- Desktop / filter bar -->
    <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-3 flex flex-wrap items-center gap-2">
      <select v-model="filterTxType" class="h-9 px-2.5 rounded-lg border border-[var(--border-default)] text-sm">
        <option value="">全部类型</option>
        <option value="EXPENSE">支出</option>
        <option value="INCOME">收入</option>
        <option value="REFUND">退款</option>
        <option value="TRANSFER">转账</option>
      </select>

      <select v-model="filterAccountId" class="h-9 px-2.5 rounded-lg border border-[var(--border-default)] text-sm">
        <option value="">全部账户</option>
        <option v-for="acc in accountsStore.items" :key="acc.id" :value="acc.id">{{ acc.name }}</option>
      </select>

      <input
        v-model="filterKeyword"
        type="text"
        placeholder="搜索商户或备注"
        class="h-9 px-3 rounded-lg border border-[var(--border-default)] text-sm flex-1 min-w-[140px]"
        @keyup.enter="applyFilters"
      />

      <button
        type="button"
        class="h-9 px-4 rounded-lg bg-[var(--brand-primary)] text-white text-sm font-medium"
        @click="applyFilters"
      >
        筛选
      </button>
      <button
        type="button"
        class="h-9 px-3 rounded-lg bg-[var(--bg-subtle)] text-sm text-[var(--text-secondary)]"
        @click="resetFilters"
      >
        重置
      </button>
    </div>

    <!-- Batch category bar (desktop) -->
    <div
      v-if="selectedIds.length > 0"
      class="bg-blue-50 border border-blue-200 rounded-xl p-3 flex flex-wrap items-center gap-3 text-sm"
    >
      <span class="font-medium text-[var(--brand-primary)]">已选 {{ selectedIds.length }} 条</span>
      <select
        v-model="batchCategoryId"
        class="h-9 px-2.5 rounded-lg border border-[var(--border-default)] bg-white text-sm"
      >
        <option :value="null" disabled>选择新二级分类</option>
        <option v-for="c in allL2Categories" :key="c.id" :value="c.id">
          [{{ c.flow_type === "EXPENSE" ? "支出" : "收入" }}] {{ c.l1Name }} / {{ c.name }}
        </option>
      </select>
      <button
        type="button"
        :disabled="batchCategoryId === null || batchSubmitting"
        class="h-9 px-4 rounded-lg bg-[var(--brand-primary)] text-white font-medium disabled:opacity-50"
        @click="applyBatchCategory"
      >
        {{ batchSubmitting ? "应用中..." : "应用修改" }}
      </button>
    </div>

    <div
      v-if="errorMessage"
      role="alert"
      class="px-3 py-2.5 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm flex items-center justify-between"
    >
      <span>{{ errorMessage }}</span>
      <button type="button" class="underline font-medium" @click="fetchData">重试</button>
    </div>

    <div v-if="loading" class="py-12 text-center text-sm text-[var(--text-secondary)]">
      加载流水中...
    </div>

    <div
      v-else-if="items.length === 0"
      class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] py-12 px-4 text-center space-y-3"
    >
      <p class="text-sm text-[var(--text-secondary)]">当前筛选条件下暂无流水</p>
      <div class="flex justify-center gap-2">
        <RouterLink
          to="/record"
          class="h-9 px-4 rounded-lg bg-[var(--brand-primary)] text-white text-sm font-medium inline-flex items-center"
        >
          记一笔
        </RouterLink>
        <button
          type="button"
          class="h-9 px-4 rounded-lg bg-[var(--bg-subtle)] text-sm font-medium"
          @click="resetFilters"
        >
          重置筛选
        </button>
      </div>
    </div>

    <template v-else>
      <div class="text-xs text-[var(--text-secondary)] px-1 flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <span>共 {{ total }} 笔</span>
          <template v-if="total > pageSize">
            <button
              type="button"
              :disabled="page <= 1"
              class="px-2 py-0.5 rounded bg-[var(--bg-subtle)] disabled:opacity-40"
              @click="page -= 1; fetchData()"
            >
              上一页
            </button>
            <span class="tabular-nums">{{ page }} / {{ Math.ceil(total / pageSize) }}</span>
            <button
              type="button"
              :disabled="page * pageSize >= total"
              class="px-2 py-0.5 rounded bg-[var(--bg-subtle)] disabled:opacity-40"
              @click="page += 1; fetchData()"
            >
              下一页
            </button>
          </template>
        </div>
        <span class="tabular-nums">
          筛选范围净支出 {{ formatYuan(scopeNetExpenseCents) }} · 收入 {{ formatYuan(scopeIncomeCents) }}
        </span>
      </div>

      <!-- Mobile daily-grouped list -->
      <div class="md:hidden space-y-3">
        <section
          v-for="group in groupedByDay"
          :key="group.day"
          class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] overflow-hidden"
        >
          <div class="px-3.5 py-2 bg-[var(--bg-subtle)] text-xs font-semibold text-[var(--text-secondary)] tabular-nums">
            {{ group.day }}
          </div>
          <div class="divide-y divide-[var(--border-default)]">
            <button
              v-for="tx in group.rows"
              :key="tx.id"
              type="button"
              class="w-full px-3.5 py-3 flex items-center justify-between text-left hover:bg-[var(--bg-subtle)]/50"
              @click="router.push(`/transactions/${tx.id}/edit`)"
            >
              <div class="min-w-0 pr-3">
                <div class="flex items-center gap-1.5">
                  <span class="text-sm font-medium text-[var(--text-primary)] truncate">
                    {{ tx.tx_type === "TRANSFER" ? "账户互转" : tx.category_name ?? "未分类" }}
                  </span>
                  <span
                    v-if="tx.tx_type === 'REFUND'"
                    class="px-1.5 py-0.5 rounded-full text-[11px] font-medium bg-teal-50 text-[var(--semantic-refund)]"
                  >
                    退款
                  </span>
                </div>
                <div class="text-xs text-[var(--text-secondary)] truncate mt-0.5">
                  {{ formatUtc8Time(tx.occurred_at) }} ·
                  {{
                    tx.tx_type === "TRANSFER"
                      ? `${tx.account_name} → ${tx.to_account_name ?? ""}`
                      : tx.account_name
                  }}
                  <span v-if="tx.merchant || tx.note"> · {{ tx.merchant || tx.note }}</span>
                </div>
              </div>
              <div class="text-sm font-bold tabular-nums shrink-0" :class="amountClass(tx.tx_type)">
                {{ formatTxAmount(tx.tx_type, tx.amount_cents) }}
              </div>
            </button>
          </div>
        </section>
      </div>

      <!-- Desktop table -->
      <div class="hidden md:block bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="bg-[var(--bg-subtle)] text-xs text-[var(--text-secondary)]">
            <tr>
              <th class="px-3 py-2.5 w-10">选</th>
              <th class="px-3 py-2.5">时间</th>
              <th class="px-3 py-2.5">类型</th>
              <th class="px-3 py-2.5">分类</th>
              <th class="px-3 py-2.5">商户 / 备注</th>
              <th class="px-3 py-2.5">账户</th>
              <th class="px-3 py-2.5 text-right">金额</th>
              <th class="px-3 py-2.5 text-right">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[var(--border-default)]">
            <tr v-for="tx in items" :key="tx.id" class="hover:bg-[var(--bg-subtle)]/40">
              <td class="px-3 py-2.5">
                <input
                  v-if="tx.tx_type !== 'TRANSFER'"
                  type="checkbox"
                  :checked="selectedIds.includes(tx.id)"
                  @change="toggleSelect(tx.id)"
                />
              </td>
              <td class="px-3 py-2.5 tabular-nums text-[var(--text-secondary)] whitespace-nowrap">
                {{ formatUtc8Day(tx.occurred_at) }} {{ formatUtc8Time(tx.occurred_at) }}
              </td>
              <td class="px-3 py-2.5">
                <span class="px-2 py-0.5 rounded-full text-xs bg-[var(--bg-subtle)]">{{ txTypeLabel(tx.tx_type) }}</span>
              </td>
              <td class="px-3 py-2.5">
                <template v-if="tx.tx_type === 'TRANSFER'">—</template>
                <template v-else>
                  {{ tx.category_l1_name ? `${tx.category_l1_name} / ` : "" }}{{ tx.category_name }}
                </template>
              </td>
              <td class="px-3 py-2.5 max-w-[240px] truncate">
                {{ [tx.merchant, tx.note].filter(Boolean).join(" · ") || "—" }}
              </td>
              <td class="px-3 py-2.5 whitespace-nowrap">
                {{
                  tx.tx_type === "TRANSFER"
                    ? `${tx.account_name} → ${tx.to_account_name ?? ""}`
                    : tx.account_name
                }}
              </td>
              <td class="px-3 py-2.5 text-right font-semibold tabular-nums whitespace-nowrap" :class="amountClass(tx.tx_type)">
                {{ formatTxAmount(tx.tx_type, tx.amount_cents) }}
              </td>
              <td class="px-3 py-2.5 text-right whitespace-nowrap">
                <button
                  type="button"
                  class="text-[var(--brand-primary)] hover:underline text-xs font-medium"
                  @click="router.push(`/transactions/${tx.id}/edit`)"
                >
                  编辑
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>
