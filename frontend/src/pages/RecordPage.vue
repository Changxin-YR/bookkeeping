<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError, apiRequest } from "@/api/client";
import type { TransactionOut, TransactionPayload, TxType } from "@/api/types";
import CategoryPicker from "@/components/CategoryPicker.vue";
import { useAccountsStore } from "@/stores/accounts";
import { useCategoriesStore } from "@/stores/categories";
import { FormIdempotencyTracker } from "@/utils/idempotency";
import { centsToYuanInput, formatYuan, parseYuanToCents } from "@/utils/money";
import { isoToUtc8LocalInput, localInputToUtc8Iso, nowUtc8LocalInput } from "@/utils/time";

const route = useRoute();
const router = useRouter();
const accountsStore = useAccountsStore();
const categoriesStore = useCategoriesStore();

const editId = computed(() => {
  const raw = route.params.id;
  return typeof raw === "string" && /^\d+$/.test(raw) ? Number(raw) : null;
});
const isEdit = computed(() => editId.value !== null);

const txType = ref<TxType>("EXPENSE");
const amountText = ref("");
const accountId = ref<number | null>(null);
const toAccountId = ref<number | null>(null);
const categoryId = ref<number | null>(null);
const occurredLocal = ref(nowUtc8LocalInput());
const merchant = ref("");
const note = ref("");

const archivedCategoryFallback = ref<{ id: number; name: string; l1Name: string | null } | null>(null);
const archivedAccountFallbacks = ref<Array<{ id: number; name: string }>>([]);

const loadingInit = ref(false);
const submitting = ref(false);
const deleting = ref(false);
const confirmDelete = ref(false);
const errorMessage = ref("");
const successMessage = ref("");

const idempotency = new FormIdempotencyTracker();

const typeOptions: Array<{ value: TxType; label: string }> = [
  { value: "EXPENSE", label: "支出" },
  { value: "INCOME", label: "收入" },
  { value: "TRANSFER", label: "转账" },
  { value: "REFUND", label: "退款" },
];

const availableCategories = computed(() => {
  if (txType.value === "TRANSFER") return [];
  return categoriesStore.byFlow(txType.value === "INCOME" ? "INCOME" : "EXPENSE", false);
});

const selectableAccounts = computed(() => {
  const active = accountsStore.items.filter((a) => !a.is_archived);
  const existingIds = new Set(active.map((a) => a.id));
  const extras = archivedAccountFallbacks.value
    .filter((f) => !existingIds.has(f.id))
    .map((f) => ({
      id: f.id,
      name: `${f.name} (已停用)`,
      current_balance_cents: 0,
      is_archived: true,
    }));
  return [...active, ...extras];
});

function handleAmountInput(event: Event): void {
  const input = event.target as HTMLInputElement;
  const cleaned = input.value.replace(/[^\d.]/g, "");
  const parts = cleaned.split(".");
  if (parts.length > 2) {
    amountText.value = `${parts[0]}.${parts.slice(1).join("").slice(0, 2)}`;
  } else if (parts.length === 2) {
    amountText.value = `${parts[0]}.${parts[1].slice(0, 2)}`;
  } else {
    amountText.value = cleaned;
  }
}

function selectTxType(next: TxType): void {
  txType.value = next;
  if (next === "TRANSFER") {
    categoryId.value = null;
    if (toAccountId.value === null || toAccountId.value === accountId.value) {
      const alt = selectableAccounts.value.find((a) => a.id !== accountId.value);
      toAccountId.value = alt?.id ?? null;
    }
  } else {
    toAccountId.value = null;
    const valid = availableCategories.value.some((l1) => l1.children.some((c) => c.id === categoryId.value));
    if (!valid) {
      categoryId.value = availableCategories.value[0]?.children[0]?.id ?? null;
    }
  }
}

function buildPayload(): TransactionPayload | null {
  const cents = parseYuanToCents(amountText.value);
  if (cents === null) {
    errorMessage.value = "请输入大于 0 且最多两位小数的金额";
    return null;
  }
  if (accountId.value === null) {
    errorMessage.value = txType.value === "TRANSFER" ? "请选择转出账户" : "请选择账户";
    return null;
  }
  if (txType.value === "TRANSFER") {
    if (toAccountId.value === null || toAccountId.value === accountId.value) {
      errorMessage.value = "请选择不同的转入账户";
      return null;
    }
  } else if (categoryId.value === null) {
    errorMessage.value = "请选择二级分类";
    return null;
  }

  return {
    tx_type: txType.value,
    amount_cents: cents,
    account_id: accountId.value,
    to_account_id: txType.value === "TRANSFER" ? toAccountId.value : null,
    category_id: txType.value === "TRANSFER" ? null : categoryId.value,
    occurred_at: localInputToUtc8Iso(occurredLocal.value),
    merchant: merchant.value.trim(),
    note: note.value.trim(),
  };
}

async function handleSubmit(): Promise<void> {
  if (submitting.value) return;
  errorMessage.value = "";
  successMessage.value = "";

  const payload = buildPayload();
  if (!payload) return;

  submitting.value = true;
  try {
    if (isEdit.value && editId.value !== null) {
      await apiRequest<TransactionOut>(`/transactions/${editId.value}`, {
        method: "PUT",
        body: payload,
      });
    } else {
      const idemKey = idempotency.getKey(JSON.stringify(payload));
      await apiRequest<TransactionOut>("/transactions", {
        method: "POST",
        body: payload,
        headers: { "Idempotency-Key": idemKey },
      });
      idempotency.reset();
    }
    try {
      await accountsStore.fetchAccounts(false);
    } catch {
      // Non-blocking refresh: transaction is already saved
    }
    successMessage.value = isEdit.value ? "已保存修改" : "记账成功";
    await router.replace("/transactions");
  } catch (err) {
    // Preserve all form inputs on network/server failure
    errorMessage.value = err instanceof ApiError ? err.message : "保存失败，请检查网络后重试";
  } finally {
    submitting.value = false;
  }
}

async function handleDelete(): Promise<void> {
  if (!isEdit.value || editId.value === null || deleting.value) return;
  deleting.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<void>(`/transactions/${editId.value}`, { method: "DELETE" });
    await accountsStore.fetchAccounts(false);
    await router.replace("/transactions");
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "删除失败，请重试";
  } finally {
    deleting.value = false;
    confirmDelete.value = false;
  }
}

async function loadInitialData(): Promise<void> {
  loadingInit.value = true;
  errorMessage.value = "";
  try {
    await Promise.all([accountsStore.fetchAccounts(false), categoriesStore.fetchCategories(false)]);

    if (isEdit.value && editId.value !== null) {
      const target = await apiRequest<TransactionOut>(`/transactions/${editId.value}`);
      txType.value = target.tx_type;
      amountText.value = centsToYuanInput(target.amount_cents);
      accountId.value = target.account_id;
      toAccountId.value = target.to_account_id;
      categoryId.value = target.category_id;
      occurredLocal.value = isoToUtc8LocalInput(target.occurred_at);
      merchant.value = target.merchant;
      note.value = target.note;

      const fallbacks: Array<{ id: number; name: string }> = [];
      if (target.account_is_archived) {
        fallbacks.push({ id: target.account_id, name: target.account_name });
      }
      if (target.to_account_id && target.to_account_name && !accountsStore.items.some((a) => a.id === target.to_account_id)) {
        fallbacks.push({ id: target.to_account_id, name: target.to_account_name });
      }
      archivedAccountFallbacks.value = fallbacks;

      const isCategoryAvailable = availableCategories.value.some((l1) =>
        l1.children.some((c) => c.id === target.category_id),
      );
      if (target.category_id && target.category_name && (target.category_is_archived || !isCategoryAvailable)) {
        archivedCategoryFallback.value = {
          id: target.category_id,
          name: target.category_name,
          l1Name: target.category_l1_name,
        };
      }
    } else {
      accountId.value = accountsStore.items[0]?.id ?? null;
      categoryId.value = availableCategories.value[0]?.children[0]?.id ?? null;
    }
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载基础数据失败";
  } finally {
    loadingInit.value = false;
  }
}

onMounted(() => {
  void loadInitialData();
});
</script>

<template>
  <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-4 sm:p-6 space-y-5">
    <div v-if="loadingInit" class="py-12 text-center text-sm text-[var(--text-secondary)]">
      加载中...
    </div>

    <template v-else>
      <div class="grid grid-cols-4 gap-1.5 p-1 rounded-xl bg-[var(--bg-subtle)]">
        <button
          v-for="opt in typeOptions"
          :key="opt.value"
          type="button"
          class="min-h-[40px] rounded-lg text-sm font-semibold transition-colors"
          :class="
            txType === opt.value
              ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)] shadow-xs'
              : 'text-[var(--text-secondary)]'
          "
          @click="selectTxType(opt.value)"
        >
          {{ opt.label }}
        </button>
      </div>

      <div
        v-if="errorMessage"
        role="alert"
        class="px-3 py-2.5 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm"
      >
        {{ errorMessage }}
      </div>

      <div
        v-if="successMessage"
        class="px-3 py-2.5 rounded-lg bg-[var(--semantic-income-bg)] text-[var(--semantic-income)] text-sm"
      >
        {{ successMessage }}
      </div>

      <div>
        <label class="block text-xs font-medium text-[var(--text-secondary)] mb-1">金额（元）</label>
        <div class="flex items-center border-b-2 border-[var(--border-default)] focus-within:border-[var(--brand-primary)] pb-1">
          <span class="text-2xl font-bold text-[var(--text-secondary)] mr-2">¥</span>
          <input
            :value="amountText"
            type="text"
            inputmode="decimal"
            placeholder="0.00"
            class="w-full text-[28px] font-bold tabular-nums bg-transparent focus:outline-none text-[var(--text-primary)]"
            @input="handleAmountInput"
          />
        </div>
      </div>

      <div v-if="txType !== 'TRANSFER'">
        <label class="block text-xs font-medium text-[var(--text-secondary)] mb-2">分类</label>
        <CategoryPicker
          v-model="categoryId"
          :categories="availableCategories"
          :archived-fallback="archivedCategoryFallback"
        />
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-medium text-[var(--text-secondary)] mb-1">
            {{ txType === "TRANSFER" ? "转出账户" : "账户" }}
          </label>
          <select
            v-model="accountId"
            class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm"
          >
            <option :value="null" disabled>请选择账户</option>
            <option v-for="acc in selectableAccounts" :key="acc.id" :value="acc.id">
              {{ acc.name }} ({{ formatYuan(acc.current_balance_cents) }})
            </option>
          </select>
        </div>

        <div v-if="txType === 'TRANSFER'">
          <label class="block text-xs font-medium text-[var(--text-secondary)] mb-1">转入账户</label>
          <select
            v-model="toAccountId"
            class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm"
          >
            <option :value="null" disabled>请选择转入账户</option>
            <option v-for="acc in selectableAccounts" :key="acc.id" :value="acc.id">
              {{ acc.name }} ({{ formatYuan(acc.current_balance_cents) }})
            </option>
          </select>
        </div>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-medium text-[var(--text-secondary)] mb-1">日期时间（UTC+8）</label>
          <input
            v-model="occurredLocal"
            type="datetime-local"
            class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm tabular-nums"
          />
        </div>
        <div>
          <label class="block text-xs font-medium text-[var(--text-secondary)] mb-1">交易对方（可选）</label>
          <input
            v-model="merchant"
            type="text"
            maxlength="128"
            placeholder="商户或对方名称"
            class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm"
          />
        </div>
      </div>

      <div>
        <label class="block text-xs font-medium text-[var(--text-secondary)] mb-1">备注（可选）</label>
        <input
          v-model="note"
          type="text"
          maxlength="200"
          placeholder="写点备注..."
          class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm"
        />
      </div>

      <div class="pt-2 flex gap-3">
        <button
          v-if="isEdit"
          type="button"
          :disabled="deleting || submitting"
          class="h-12 px-5 rounded-lg border border-[var(--semantic-expense)] text-[var(--semantic-expense)] text-sm font-semibold disabled:opacity-50"
          @click="confirmDelete = true"
        >
          删除
        </button>

        <button
          type="button"
          :disabled="submitting"
          class="flex-1 h-12 rounded-lg bg-[var(--brand-primary)] hover:bg-[var(--brand-primary-hover)] disabled:opacity-60 text-white text-base font-semibold transition-colors"
          @click="handleSubmit"
        >
          {{ submitting ? "保存中..." : "保存" }}
        </button>
      </div>
    </template>

    <div
      v-if="confirmDelete"
      class="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
    >
      <div class="w-full max-w-xs bg-[var(--bg-surface)] rounded-xl p-5 space-y-4 shadow-lg">
        <h2 class="text-base font-semibold text-[var(--text-primary)]">确认删除该笔流水？</h2>
        <p class="text-sm text-[var(--text-secondary)]">删除后将同步回退关联账户余额，不可恢复。</p>
        <div class="flex gap-2 justify-end">
          <button
            type="button"
            class="h-10 px-4 rounded-lg bg-[var(--bg-subtle)] text-sm font-medium"
            @click="confirmDelete = false"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="deleting"
            class="h-10 px-4 rounded-lg bg-[var(--semantic-expense)] text-white text-sm font-semibold disabled:opacity-60"
            @click="handleDelete"
          >
            {{ deleting ? "删除中..." : "确认删除" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
