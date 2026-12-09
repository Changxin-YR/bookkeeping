<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { ApiError } from "@/api/client";
import type { AccountOut, AccountType } from "@/api/types";
import { useAccountsStore } from "@/stores/accounts";
import { useAuthStore } from "@/stores/auth";
import { formatYuan, parseSignedYuanToCents } from "@/utils/money";

const router = useRouter();
const accountsStore = useAccountsStore();
const auth = useAuthStore();

const includeArchived = ref(false);
const showCreateModal = ref(false);
const editingAccount = ref<AccountOut | null>(null);

const formName = ref("");
const formType = ref<AccountType>("CASH");
const formInitialBalance = ref("0.00");
const submitting = ref(false);
const errorMessage = ref("");
const modalError = ref("");

const accountTypes: Array<{ value: AccountType; label: string }> = [
  { value: "CASH", label: "现金" },
  { value: "DEBIT_CARD", label: "储蓄卡" },
  { value: "CREDIT_CARD", label: "信用卡" },
  { value: "WECHAT", label: "微信" },
  { value: "ALIPAY", label: "支付宝" },
  { value: "OTHER", label: "其他" },
];

function typeLabel(t: AccountType): string {
  return accountTypes.find((x) => x.value === t)?.label ?? t;
}

async function refresh(): Promise<void> {
  errorMessage.value = "";
  try {
    await accountsStore.fetchAccounts(includeArchived.value);
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载账户失败";
  }
}

function openCreate(): void {
  editingAccount.value = null;
  formName.value = "";
  formType.value = "DEBIT_CARD";
  formInitialBalance.value = "0.00";
  modalError.value = "";
  showCreateModal.value = true;
}

function openEdit(acc: AccountOut): void {
  editingAccount.value = acc;
  formName.value = acc.name;
  formType.value = acc.account_type;
  modalError.value = "";
  showCreateModal.value = true;
}

async function handleSave(): Promise<void> {
  if (submitting.value) return;
  if (!formName.value.trim()) {
    modalError.value = "请输入账户名称";
    return;
  }
  modalError.value = "";
  submitting.value = true;
  try {
    if (editingAccount.value) {
      await accountsStore.updateAccount(editingAccount.value.id, {
        name: formName.value.trim(),
        account_type: formType.value,
      });
    } else {
      const initialCents = parseSignedYuanToCents(formInitialBalance.value);
      if (initialCents === null) {
        modalError.value = "期初余额格式无效（最多两位小数）";
        return;
      }
      await accountsStore.createAccount({
        name: formName.value.trim(),
        account_type: formType.value,
        initial_balance_cents: initialCents,
      });
    }
    showCreateModal.value = false;
    await refresh();
  } catch (err) {
    modalError.value = err instanceof ApiError ? err.message : "保存账户失败";
  } finally {
    submitting.value = false;
  }
}

async function toggleArchive(acc: AccountOut): Promise<void> {
  errorMessage.value = "";
  try {
    await accountsStore.updateAccount(acc.id, { is_archived: !acc.is_archived });
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "操作失败";
  }
}

async function handleDelete(acc: AccountOut): Promise<void> {
  if (!window.confirm(`确认删除账户「${acc.name}」？`)) return;
  errorMessage.value = "";
  try {
    await accountsStore.deleteAccount(acc.id);
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "删除失败";
  }
}

async function handleLogout(): Promise<void> {
  await auth.logout();
  void router.replace("/login");
}

onMounted(() => {
  void refresh();
});
</script>

<template>
  <div class="space-y-4">
    <!-- Asset summary card -->
    <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-5 flex flex-wrap items-center justify-between gap-4">
      <div>
        <div class="text-xs text-[var(--text-secondary)]">总资产（含已停用账户）</div>
        <div class="text-2xl font-bold tabular-nums text-[var(--text-primary)] mt-1">
          {{ formatYuan(accountsStore.totalBalanceCents) }}
        </div>
        <div class="text-xs text-[var(--text-secondary)] mt-1 tabular-nums">
          启用账户余额：{{ formatYuan(accountsStore.activeBalanceCents) }}
        </div>
      </div>
      <div class="flex items-center gap-3">
        <label class="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
          <input v-model="includeArchived" type="checkbox" @change="refresh" />
          显示已停用
        </label>
        <button
          type="button"
          class="h-10 px-4 rounded-lg bg-[var(--brand-primary)] text-white text-sm font-semibold"
          @click="openCreate"
        >
          + 新增账户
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

    <div v-if="accountsStore.loading" class="py-10 text-center text-sm text-[var(--text-secondary)]">
      加载账户中...
    </div>

    <div v-else class="grid grid-cols-1 md:grid-cols-2 gap-3">
      <div
        v-for="acc in accountsStore.items"
        :key="acc.id"
        class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-4 flex items-center justify-between"
      >
        <div>
          <div class="flex items-center gap-2">
            <span class="font-semibold text-[var(--text-primary)]">{{ acc.name }}</span>
            <span class="px-2 py-0.5 rounded-full text-xs bg-[var(--bg-subtle)] text-[var(--text-secondary)]">
              {{ typeLabel(acc.account_type) }}
            </span>
            <span
              v-if="acc.is_archived"
              class="px-2 py-0.5 rounded-full text-xs bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)]"
            >
              已停用
            </span>
          </div>
          <div class="text-xs text-[var(--text-secondary)] mt-1 tabular-nums">
            期初：{{ formatYuan(acc.initial_balance_cents) }}
          </div>
          <div class="mt-2 flex gap-3 text-xs">
            <button type="button" class="text-[var(--brand-primary)] hover:underline" @click="openEdit(acc)">
              编辑
            </button>
            <button type="button" class="text-[var(--text-secondary)] hover:underline" @click="toggleArchive(acc)">
              {{ acc.is_archived ? "重新启用" : "停用" }}
            </button>
            <button
              v-if="!acc.has_transactions"
              type="button"
              class="text-[var(--semantic-expense)] hover:underline"
              @click="handleDelete(acc)"
            >
              删除
            </button>
          </div>
        </div>
        <div class="text-lg font-bold tabular-nums text-[var(--text-primary)]">
          {{ formatYuan(acc.current_balance_cents) }}
        </div>
      </div>
    </div>

    <!-- Mobile settings block -->
    <div class="md:hidden bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-4 space-y-3">
      <div class="flex items-center justify-between text-sm">
        <span class="text-[var(--text-secondary)]">当前账号</span>
        <span class="font-medium">{{ auth.user?.username ?? "—" }}</span>
      </div>
      <div class="flex items-center justify-between text-sm">
        <span class="text-[var(--text-secondary)]">服务器地址</span>
        <span class="font-mono text-xs text-[var(--text-secondary)] truncate max-w-[200px]">
          {{ auth.serverUrl || "同源默认" }}
        </span>
      </div>
      <button
        type="button"
        class="w-full h-11 rounded-lg border border-[var(--semantic-expense)] text-[var(--semantic-expense)] text-sm font-semibold"
        @click="handleLogout"
      >
        退出登录
      </button>
    </div>

    <!-- Create / Edit Modal -->
    <div
      v-if="showCreateModal"
      class="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
    >
      <div class="w-full max-w-sm bg-[var(--bg-surface)] rounded-xl p-5 space-y-4 shadow-lg">
        <h2 class="text-base font-semibold">
          {{ editingAccount ? "编辑账户" : "新增账户" }}
        </h2>
        <div
          v-if="modalError"
          role="alert"
          class="px-3 py-2 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-xs"
        >
          {{ modalError }}
        </div>
        <div class="space-y-3">
          <div>
            <label class="block text-xs text-[var(--text-secondary)] mb-1">账户名称</label>
            <input
              v-model="formName"
              type="text"
              maxlength="64"
              class="w-full h-10 px-3 rounded-lg border border-[var(--border-default)] text-sm"
            />
          </div>
          <div>
            <label class="block text-xs text-[var(--text-secondary)] mb-1">账户类型</label>
            <select v-model="formType" class="w-full h-10 px-3 rounded-lg border border-[var(--border-default)] text-sm">
              <option v-for="opt in accountTypes" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
            </select>
          </div>
          <div v-if="!editingAccount">
            <label class="block text-xs text-[var(--text-secondary)] mb-1">期初余额（元）</label>
            <input
              v-model="formInitialBalance"
              type="text"
              inputmode="decimal"
              class="w-full h-10 px-3 rounded-lg border border-[var(--border-default)] text-sm tabular-nums"
            />
          </div>
        </div>
        <div class="flex justify-end gap-2">
          <button
            type="button"
            class="h-10 px-4 rounded-lg bg-[var(--bg-subtle)] text-sm"
            @click="showCreateModal = false"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="submitting"
            class="h-10 px-4 rounded-lg bg-[var(--brand-primary)] text-white text-sm font-semibold disabled:opacity-60"
            @click="handleSave"
          >
            {{ submitting ? "保存中..." : "保存" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
