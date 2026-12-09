<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { ApiError, apiRequest } from "@/api/client";
import type { BudgetItem, BudgetResponse } from "@/api/types";
import { centsToYuanInput, formatYuan, parseYuanToCents } from "@/utils/money";
import { currentUtc8Month, shiftMonth } from "@/utils/time";

const month = ref(currentUtc8Month());
const loading = ref(false);
const copying = ref(false);
const errorMessage = ref("");
const data = ref<BudgetResponse | null>(null);

const editingKey = ref<string | null>(null); // "TOTAL" or String(category_l1_id)
const editInput = ref("");
const saving = ref(false);

function barColor(item: BudgetItem): string {
  if (item.status === "OVER") return "bg-[var(--semantic-expense)]";
  if (item.status === "WARNING") return "bg-[var(--semantic-warning)]";
  return "bg-[var(--brand-primary)]";
}

function barWidth(item: BudgetItem): string {
  if (item.status === "UNSET" || item.usage_percent === null || item.spent_cents <= 0) return "0%";
  return `${Math.min(100, Math.max(0, item.usage_percent))}%`;
}

async function fetchBudgets(): Promise<void> {
  loading.value = true;
  errorMessage.value = "";
  try {
    data.value = await apiRequest<BudgetResponse>(`/budgets?month=${month.value}`);
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载预算失败";
  } finally {
    loading.value = false;
  }
}

function startEdit(key: string, currentCents: number | null): void {
  editingKey.value = key;
  editInput.value = currentCents !== null ? centsToYuanInput(currentCents) : "";
  errorMessage.value = "";
}

async function saveBudget(categoryL1Id: number | null): Promise<void> {
  if (saving.value) return;
  const cents = parseYuanToCents(editInput.value);
  if (cents === null) {
    errorMessage.value = "请输入大于 0 且最多两位小数的预算金额";
    return;
  }
  saving.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<BudgetItem>("/budgets", {
      method: "PUT",
      body: { month: month.value, category_l1_id: categoryL1Id, amount_cents: cents },
    });
    editingKey.value = null;
    await fetchBudgets();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "保存预算失败";
  } finally {
    saving.value = false;
  }
}

async function clearBudget(categoryL1Id: number | null): Promise<void> {
  if (saving.value) return;
  saving.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<BudgetItem>("/budgets", {
      method: "PUT",
      body: { month: month.value, category_l1_id: categoryL1Id, amount_cents: null },
    });
    editingKey.value = null;
    await fetchBudgets();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "清除预算失败";
  } finally {
    saving.value = false;
  }
}

async function copyPrevious(): Promise<void> {
  if (copying.value) return;
  copying.value = true;
  errorMessage.value = "";
  try {
    data.value = await apiRequest<BudgetResponse>("/budgets/copy-previous", {
      method: "POST",
      body: { month: month.value },
    });
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "沿用上月预算失败";
  } finally {
    copying.value = false;
  }
}

watch(month, () => {
  editingKey.value = null;
  void fetchBudgets();
});

onMounted(() => {
  void fetchBudgets();
});
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-xl font-bold text-[var(--text-primary)]">月度预算管理</h1>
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
        <button
          type="button"
          :disabled="copying"
          class="h-9 px-3.5 rounded-lg bg-[var(--brand-primary)] text-white text-sm font-medium disabled:opacity-60"
          @click="copyPrevious"
        >
          {{ copying ? "复制中..." : "沿用上月预算" }}
        </button>
      </div>
    </div>

    <div
      v-if="errorMessage"
      role="alert"
      class="px-3 py-2.5 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm"
    >
      {{ errorMessage }}
    </div>

    <div v-if="loading && !data" class="py-12 text-center text-sm text-[var(--text-secondary)]">加载预算中...</div>

    <template v-else-if="data">
      <!-- Total budget card -->
      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <h2 class="text-base font-semibold">月度总预算</h2>
            <span
              v-if="data.total.status === 'WARNING'"
              class="px-2 py-0.5 rounded-full text-xs font-medium bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)]"
            >
              即将超支
            </span>
            <span
              v-else-if="data.total.status === 'OVER'"
              class="px-2 py-0.5 rounded-full text-xs font-medium bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)]"
            >
              已超支 {{ formatYuan(Math.abs(data.total.remaining_cents ?? 0)) }}
            </span>
          </div>

          <div v-if="editingKey === 'TOTAL'" class="flex items-center gap-2">
            <input
              v-model="editInput"
              type="text"
              inputmode="decimal"
              placeholder="输入预算金额"
              class="h-9 w-32 px-2.5 rounded-lg border border-[var(--border-default)] text-sm tabular-nums"
            />
            <button
              type="button"
              :disabled="saving"
              class="h-9 px-3 rounded-lg bg-[var(--brand-primary)] text-white text-xs font-semibold"
              @click="saveBudget(null)"
            >
              保存
            </button>
            <button type="button" class="h-9 px-2.5 rounded-lg bg-[var(--bg-subtle)] text-xs" @click="editingKey = null">
              取消
            </button>
          </div>
          <div v-else class="flex items-center gap-3 text-xs">
            <button
              type="button"
              class="text-[var(--brand-primary)] font-medium hover:underline"
              @click="startEdit('TOTAL', data.total.budget_cents)"
            >
              {{ data.total.status === "UNSET" ? "立即设置" : "编辑总预算" }}
            </button>
            <button
              v-if="data.total.status !== 'UNSET'"
              type="button"
              class="text-[var(--semantic-expense)] hover:underline"
              @click="clearBudget(null)"
            >
              清除
            </button>
          </div>
        </div>

        <div v-if="data.total.status === 'UNSET'" class="text-sm text-[var(--text-secondary)]">
          本月暂未设置总预算（当前净支出 {{ formatYuan(data.total.spent_cents) }}）
        </div>
        <template v-else>
          <div class="flex flex-wrap justify-between text-sm tabular-nums">
            <span>
              已消耗 <strong>{{ formatYuan(data.total.spent_cents) }}</strong> / 预算 {{ formatYuan(data.total.budget_cents ?? 0) }}
            </span>
            <span v-if="data.total.spent_cents < 0" class="text-[var(--semantic-refund)]">
              已用 0%（含退款冲减） · 剩余 {{ formatYuan(data.total.remaining_cents ?? 0) }}
            </span>
            <span v-else-if="data.total.status === 'OVER'" class="text-[var(--semantic-expense)] font-semibold">
              已超支 {{ formatYuan(Math.abs(data.total.remaining_cents ?? 0)) }}（{{ data.total.usage_percent }}%）
            </span>
            <span v-else class="text-[var(--text-secondary)]">
              剩余 {{ formatYuan(data.total.remaining_cents ?? 0) }}（已用 {{ data.total.usage_percent }}%）
            </span>
          </div>
          <div class="w-full h-2.5 rounded-full bg-[var(--bg-subtle)] overflow-hidden">
            <div class="h-full rounded-full transition-all" :class="barColor(data.total)" :style="{ width: barWidth(data.total) }" />
          </div>
        </template>
      </div>

      <!-- Category budgets list -->
      <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] divide-y divide-[var(--border-default)]">
        <div class="px-5 py-3 bg-[var(--bg-subtle)] text-xs font-semibold text-[var(--text-secondary)]">
          一级分类预算（与月度净支出同源，退款自动回补）
        </div>
        <div
          v-for="item in data.categories"
          :key="item.category_l1_id ?? 'none'"
          class="p-4 space-y-2"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <span class="font-medium text-sm text-[var(--text-primary)]">{{ item.category_l1_name }}</span>
              <span
                v-if="item.is_archived"
                class="px-2 py-0.5 rounded-full text-xs bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)]"
              >
                (已停用)
              </span>
              <span
                v-if="item.status === 'WARNING'"
                class="px-2 py-0.5 rounded-full text-xs bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)]"
              >
                即将超支
              </span>
              <span
                v-else-if="item.status === 'OVER'"
                class="px-2 py-0.5 rounded-full text-xs bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)]"
              >
                已超支 {{ formatYuan(Math.abs(item.remaining_cents ?? 0)) }}
              </span>
            </div>

            <div v-if="editingKey === String(item.category_l1_id)" class="flex items-center gap-2">
              <input
                v-model="editInput"
                type="text"
                inputmode="decimal"
                class="h-8 w-28 px-2 rounded border border-[var(--border-default)] text-xs tabular-nums"
              />
              <button
                type="button"
                :disabled="saving"
                class="h-8 px-3 rounded bg-[var(--brand-primary)] text-white text-xs font-medium"
                @click="saveBudget(item.category_l1_id)"
              >
                保存
              </button>
              <button type="button" class="h-8 px-2 rounded bg-[var(--bg-subtle)] text-xs" @click="editingKey = null">
                取消
              </button>
            </div>
            <div v-else class="flex items-center gap-3 text-xs">
              <button
                v-if="!item.is_archived"
                type="button"
                class="text-[var(--brand-primary)] hover:underline"
                @click="startEdit(String(item.category_l1_id), item.budget_cents)"
              >
                {{ item.status === "UNSET" ? "设置预算" : "修改" }}
              </button>
              <span v-else class="text-[var(--text-muted)]">已停用只读</span>
              <button
                v-if="item.status !== 'UNSET'"
                type="button"
                class="text-[var(--semantic-expense)] hover:underline"
                @click="clearBudget(item.category_l1_id)"
              >
                清除预算
              </button>
            </div>
          </div>

          <div class="flex justify-between text-xs tabular-nums text-[var(--text-secondary)]">
            <span>净支出 {{ formatYuan(item.spent_cents) }}</span>
            <span v-if="item.status === 'UNSET'">未设预算</span>
            <span v-else-if="item.spent_cents < 0" class="text-[var(--semantic-refund)]">
              已用 0%（含退款冲减） · 预算 {{ formatYuan(item.budget_cents ?? 0) }} · 剩余 {{ formatYuan(item.remaining_cents ?? 0) }}
            </span>
            <span v-else>
              预算 {{ formatYuan(item.budget_cents ?? 0) }} · 已用 {{ item.usage_percent }}%
            </span>
          </div>

          <div v-if="item.status !== 'UNSET'" class="w-full h-2 rounded-full bg-[var(--bg-subtle)] overflow-hidden">
            <div class="h-full rounded-full transition-all" :class="barColor(item)" :style="{ width: barWidth(item) }" />
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
