<script setup lang="ts">
import { BarChart, PieChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { ApiError, apiRequest } from "@/api/client";
import type {
  CategoryMonthlyStat,
  MonthlyStatsResponse,
  TransactionListResponse,
  TransactionOut,
  TrendResponse,
} from "@/api/types";
import { useCategoriesStore } from "@/stores/categories";
import { formatTxAmount, formatYuan } from "@/utils/money";
import { currentUtc8Month, formatUtc8Day, formatUtc8Time, shiftMonth } from "@/utils/time";

const categoriesStore = useCategoriesStore();

echarts.use([BarChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

const month = ref(currentUtc8Month());
const trendMonths = ref<6 | 12>(6);
const loading = ref(false);
const errorMessage = ref("");

const monthly = ref<MonthlyStatsResponse | null>(null);
const trend = ref<TrendResponse | null>(null);

const selectedL1 = ref<CategoryMonthlyStat | null>(null);
const drillRows = ref<TransactionOut[]>([]);
const drillLoading = ref(false);
const drillPage = ref(1);
const drillPageSize = 50;
const drillTotal = ref(0);
const updatingTxId = ref<number | null>(null);

const trendChartEl = ref<HTMLDivElement | null>(null);
const pieChartEl = ref<HTMLDivElement | null>(null);
let trendChart: echarts.ECharts | null = null;
let pieChart: echarts.ECharts | null = null;

const positiveCategories = computed(() =>
  (monthly.value?.categories ?? []).filter((c) => c.net_expense_cents > 0),
);
const nonPositiveCategories = computed(() =>
  (monthly.value?.categories ?? []).filter((c) => c.net_expense_cents <= 0),
);

const expenseL2Options = computed(() =>
  categoriesStore.byFlow("EXPENSE", false).flatMap((l1) =>
    l1.children.map((l2) => ({ id: l2.id, label: `${l1.name} / ${l2.name}` })),
  ),
);

function renderCharts(): void {
  if (trendChartEl.value && trend.value) {
    if (!trendChart) {
      trendChart = echarts.init(trendChartEl.value);
    }
    const labels = trend.value.months.map((m) => m.month);
    const expenses = trend.value.months.map((m) => Number((m.net_expense_cents / 100).toFixed(2)));
    const incomes = trend.value.months.map((m) => Number((m.income_cents / 100).toFixed(2)));
    trendChart.setOption({
      tooltip: { trigger: "axis" },
      legend: { data: ["净支出", "总收入"], bottom: 0 },
      grid: { left: 52, right: 20, top: 20, bottom: 36 },
      xAxis: { type: "category", data: labels },
      yAxis: { type: "value" },
      series: [
        { name: "净支出", type: "bar", data: expenses, itemStyle: { color: "#DC2626", borderRadius: [4, 4, 0, 0] } },
        { name: "总收入", type: "bar", data: incomes, itemStyle: { color: "#16A34A", borderRadius: [4, 4, 0, 0] } },
      ],
    });
  }

  if (pieChartEl.value && monthly.value) {
    if (!pieChart) {
      pieChart = echarts.init(pieChartEl.value);
      pieChart.on("click", (params) => {
        const data = params.data as { categoryL1Id?: number } | undefined;
        if (data?.categoryL1Id) {
          const found = monthly.value?.categories.find((c) => c.category_l1_id === data.categoryL1Id);
          if (found) {
            void selectCategory(found);
          }
        }
      });
    }
    const pieData = positiveCategories.value.map((c) => ({
      name: c.is_archived ? `${c.category_l1_name} (已停用)` : c.category_l1_name,
      value: Number((c.net_expense_cents / 100).toFixed(2)),
      categoryL1Id: c.category_l1_id,
    }));
    pieChart.setOption({
      tooltip: { trigger: "item", formatter: "{b}: ¥{c} ({d}%)" },
      series: [
        {
          type: "pie",
          radius: ["45%", "72%"],
          avoidLabelOverlap: true,
          itemStyle: { borderRadius: 6, borderColor: "#fff", borderWidth: 2 },
          data: pieData,
        },
      ],
    });
  }
}

async function fetchStats(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  try {
    const [mRes, tRes] = await Promise.all([
      apiRequest<MonthlyStatsResponse>(`/stats/monthly?month=${month.value}`),
      apiRequest<TrendResponse>(`/stats/trend?months=${trendMonths.value}&end_month=${month.value}`),
    ]);
    monthly.value = mRes;
    trend.value = tRes;

    if (selectedL1.value) {
      const updated = mRes.categories.find((c) => c.category_l1_id === selectedL1.value?.category_l1_id) ?? null;
      selectedL1.value = updated;
      if (updated) {
        await fetchDrillDown(updated.category_l1_id);
      } else {
        drillRows.value = [];
        drillTotal.value = 0;
      }
    }

    await nextTick();
    renderCharts();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载统计数据失败";
  } finally {
    loading.value = false;
  }
}

async function fetchDrillDown(categoryL1Id: number, page = drillPage.value): Promise<void> {
  drillLoading.value = true;
  try {
    if (page < 1) page = 1;
    const res = await apiRequest<TransactionListResponse>(
      `/transactions?month=${month.value}&category_l1_id=${categoryL1Id}&page=${page}&page_size=${drillPageSize}`,
    );
    const maxPage = Math.max(1, Math.ceil(res.total / drillPageSize));
    if (page > maxPage) {
      drillPage.value = maxPage;
      await fetchDrillDown(categoryL1Id, maxPage);
      return;
    }
    drillPage.value = page;
    drillTotal.value = res.total;
    drillRows.value = res.items;
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载下钻明细失败";
  } finally {
    drillLoading.value = false;
  }
}

async function selectCategory(cat: CategoryMonthlyStat): Promise<void> {
  selectedL1.value = cat;
  drillPage.value = 1;
  await fetchDrillDown(cat.category_l1_id);
}

async function changeRowCategory(tx: TransactionOut, newCategoryId: number): Promise<void> {
  if (updatingTxId.value !== null || tx.category_id === newCategoryId) return;
  updatingTxId.value = tx.id;
  errorMessage.value = "";
  try {
    await apiRequest<{ updated_count: number }>("/transactions/batch-category", {
      method: "POST",
      body: { transaction_ids: [tx.id], category_id: newCategoryId },
    });
    await fetchStats();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "修改分类失败";
  } finally {
    updatingTxId.value = null;
  }
}

function handleResize(): void {
  trendChart?.resize();
  pieChart?.resize();
}

watch([month, trendMonths], () => {
  void fetchStats();
});

onMounted(async () => {
  window.addEventListener("resize", handleResize);
  try {
    await categoriesStore.fetchCategories(false);
    await fetchStats();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载基础数据失败";
  }
});

onUnmounted(() => {
  window.removeEventListener("resize", handleResize);
  trendChart?.dispose();
  pieChart?.dispose();
  trendChart = null;
  pieChart = null;
});
</script>

<template>
  <div class="space-y-5">
    <!-- Top bar -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-xl font-bold text-[var(--text-primary)]">月度复盘</h1>
      <div class="flex items-center gap-2">
        <button
          type="button"
          class="h-9 w-9 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-default)] text-sm font-semibold"
          @click="month = shiftMonth(month, -1)"
        >
          ‹
        </button>
        <input
          v-model="month"
          type="month"
          class="h-9 px-3 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-default)] text-sm font-semibold tabular-nums"
        />
        <button
          type="button"
          class="h-9 w-9 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-default)] text-sm font-semibold"
          @click="month = shiftMonth(month, 1)"
        >
          ›
        </button>
      </div>
    </div>

    <div
      v-if="errorMessage"
      role="alert"
      class="px-3 py-2.5 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm flex items-center justify-between"
    >
      <span>{{ errorMessage }}</span>
      <button type="button" class="underline font-medium" @click="fetchStats">重试</button>
    </div>

    <!-- 3 KPI cards -->
    <div v-if="monthly" class="grid grid-cols-1 sm:grid-cols-3 gap-4">
      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5">
        <div class="text-xs text-[var(--text-secondary)]">本月净支出</div>
        <div
          class="text-2xl font-bold tabular-nums mt-1"
          :class="monthly.net_expense_cents < 0 ? 'text-[var(--semantic-refund)]' : 'text-[var(--semantic-expense)]'"
        >
          {{ formatYuan(monthly.net_expense_cents) }}
        </div>
        <div v-if="monthly.refund_cents > 0" class="text-xs text-[var(--text-secondary)] mt-1 tabular-nums">
          原始支出 {{ formatYuan(monthly.gross_expense_cents) }} - 退款 {{ formatYuan(monthly.refund_cents) }}
        </div>
      </div>

      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5">
        <div class="text-xs text-[var(--text-secondary)]">本月总收入</div>
        <div class="text-2xl font-bold tabular-nums text-[var(--semantic-income)] mt-1">
          {{ formatYuan(monthly.income_cents) }}
        </div>
      </div>

      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5">
        <div class="text-xs text-[var(--text-secondary)]">本月结余</div>
        <div class="text-2xl font-bold tabular-nums text-[var(--text-primary)] mt-1">
          {{ formatYuan(monthly.balance_cents) }}
        </div>
      </div>
    </div>

    <!-- Charts -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5">
        <div class="flex items-center justify-between mb-3">
          <h2 class="text-base font-semibold">收支趋势</h2>
          <div class="flex gap-1 bg-[var(--bg-subtle)] p-0.5 rounded-lg text-xs">
            <button
              type="button"
              class="px-2.5 py-1 rounded-md font-medium"
              :class="trendMonths === 6 ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
              @click="trendMonths = 6"
            >
              近 6 个月
            </button>
            <button
              type="button"
              class="px-2.5 py-1 rounded-md font-medium"
              :class="trendMonths === 12 ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
              @click="trendMonths = 12"
            >
              近 12 个月
            </button>
          </div>
        </div>
        <div ref="trendChartEl" class="w-full h-64" />
      </div>

      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5">
        <div class="flex items-center justify-between mb-3">
          <h2 class="text-base font-semibold">一级分类支出占比（点击下钻）</h2>
        </div>
        <div v-if="positiveCategories.length === 0 && !loading" class="h-64 flex items-center justify-center text-sm text-[var(--text-secondary)]">
          本月暂无正净支出分类数据
        </div>
        <div v-show="positiveCategories.length > 0" ref="pieChartEl" class="w-full h-64" />

        <div v-if="monthly && monthly.categories.length > 0" class="mt-3 pt-3 border-t border-[var(--border-default)] space-y-1.5">
          <button
            v-for="cat in monthly.categories"
            :key="cat.category_l1_id"
            type="button"
            class="w-full px-2.5 py-1.5 rounded-lg flex items-center justify-between text-sm hover:bg-[var(--bg-subtle)]"
            :class="selectedL1?.category_l1_id === cat.category_l1_id ? 'bg-blue-50 text-[var(--brand-primary)]' : ''"
            @click="selectCategory(cat)"
          >
            <span class="truncate">
              {{ cat.category_l1_name }}
              <span v-if="cat.is_archived" class="text-xs text-[var(--semantic-warning)]">(已停用)</span>
            </span>
            <span class="tabular-nums font-semibold">
              {{ formatYuan(cat.net_expense_cents) }}
              <span v-if="cat.net_expense_cents <= 0" class="text-xs text-[var(--semantic-refund)] ml-1">(含退款冲减)</span>
            </span>
          </button>
        </div>
      </div>
    </div>

    <!-- Non-positive notice if any -->
    <div v-if="nonPositiveCategories.length > 0" class="text-xs text-[var(--semantic-refund)] px-1">
      提示：当月存在 {{ nonPositiveCategories.length }} 个因退款冲减导致净支出 ≤ 0 的分类，已保留在上方分类清单中确保总净支出与分类加总严格相等。
    </div>

    <!-- Drill-down list -->
    <div v-if="selectedL1" class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5 space-y-3">
      <div class="flex items-center justify-between">
        <h2 class="text-base font-semibold">
          分类下钻：{{ selectedL1.category_l1_name }}（净支出 {{ formatYuan(selectedL1.net_expense_cents) }}）
        </h2>
        <button type="button" class="text-xs text-[var(--text-secondary)] hover:underline" @click="selectedL1 = null">
          收起
        </button>
      </div>

      <div v-if="drillTotal > drillPageSize" class="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
        <button
          type="button"
          class="px-2 py-0.5 rounded bg-[var(--bg-subtle)] disabled:opacity-40"
          :disabled="drillPage <= 1"
          @click="drillPage -= 1; fetchDrillDown(selectedL1.category_l1_id)"
        >
          上一页
        </button>
        <span class="tabular-nums">{{ drillPage }} / {{ Math.ceil(drillTotal / drillPageSize) }}</span>
        <button
          type="button"
          class="px-2 py-0.5 rounded bg-[var(--bg-subtle)] disabled:opacity-40"
          :disabled="drillPage * drillPageSize >= drillTotal"
          @click="drillPage += 1; fetchDrillDown(selectedL1.category_l1_id)"
        >
          下一页
        </button>
        <span>共 {{ drillTotal }} 条</span>
      </div>

      <div v-if="drillLoading" class="py-6 text-center text-sm text-[var(--text-secondary)]">加载明细中...</div>
      <div v-else-if="drillRows.length === 0" class="py-6 text-center text-sm text-[var(--text-secondary)]">暂无明细</div>
      <div v-else class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="bg-[var(--bg-subtle)] text-xs text-[var(--text-secondary)]">
            <tr>
              <th class="px-3 py-2">时间</th>
              <th class="px-3 py-2">二级分类（可直接改分类）</th>
              <th class="px-3 py-2">商户 / 备注</th>
              <th class="px-3 py-2">账户</th>
              <th class="px-3 py-2 text-right">金额</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[var(--border-default)]">
            <tr v-for="tx in drillRows" :key="tx.id">
              <td class="px-3 py-2 tabular-nums whitespace-nowrap text-[var(--text-secondary)]">
                {{ formatUtc8Day(tx.occurred_at) }} {{ formatUtc8Time(tx.occurred_at) }}
              </td>
              <td class="px-3 py-2">
                <select
                  :value="tx.category_id ?? ''"
                  :disabled="updatingTxId === tx.id"
                  class="h-8 px-2 rounded border border-[var(--border-default)] text-xs bg-white"
                  @change="changeRowCategory(tx, Number(($event.target as HTMLSelectElement).value))"
                >
                  <option v-if="tx.category_is_archived && tx.category_id" :value="tx.category_id" disabled>
                    {{ tx.category_name }} (已停用)
                  </option>
                  <option v-for="opt in expenseL2Options" :key="opt.id" :value="opt.id">{{ opt.label }}</option>
                </select>
              </td>
              <td class="px-3 py-2 max-w-[260px] truncate">{{ [tx.merchant, tx.note].filter(Boolean).join(" · ") || "—" }}</td>
              <td class="px-3 py-2 whitespace-nowrap">{{ tx.account_name }}</td>
              <td
                class="px-3 py-2 text-right font-semibold tabular-nums whitespace-nowrap"
                :class="tx.tx_type === 'REFUND' ? 'text-[var(--semantic-refund)]' : 'text-[var(--semantic-expense)]'"
              >
                {{ formatTxAmount(tx.tx_type, tx.amount_cents) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
