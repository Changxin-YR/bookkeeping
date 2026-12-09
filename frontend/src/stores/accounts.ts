import { defineStore } from "pinia";
import { ref } from "vue";
import { apiRequest } from "@/api/client";
import type { AccountListResponse, AccountOut, AccountType } from "@/api/types";

export const useAccountsStore = defineStore("accounts", () => {
  const items = ref<AccountOut[]>([]);
  const totalBalanceCents = ref(0);
  const activeBalanceCents = ref(0);
  const loading = ref(false);

  async function fetchAccounts(includeArchived = false): Promise<void> {
    loading.value = true;
    try {
      const res = await apiRequest<AccountListResponse>(
        `/accounts?include_archived=${includeArchived ? "true" : "false"}`,
      );
      items.value = res.items;
      totalBalanceCents.value = res.total_balance_cents;
      activeBalanceCents.value = res.active_balance_cents;
    } finally {
      loading.value = false;
    }
  }

  async function createAccount(payload: {
    name: string;
    account_type: AccountType;
    initial_balance_cents: number;
  }): Promise<AccountOut> {
    const created = await apiRequest<AccountOut>("/accounts", {
      method: "POST",
      body: payload,
    });
    return created;
  }

  async function updateAccount(
    id: number,
    payload: Partial<{ name: string; account_type: AccountType; is_archived: boolean }>,
  ): Promise<AccountOut> {
    return apiRequest<AccountOut>(`/accounts/${id}`, {
      method: "PATCH",
      body: payload,
    });
  }

  async function deleteAccount(id: number): Promise<void> {
    await apiRequest<void>(`/accounts/${id}`, { method: "DELETE" });
  }

  function $reset(): void {
    items.value = [];
    totalBalanceCents.value = 0;
    activeBalanceCents.value = 0;
    loading.value = false;
  }

  return {
    items,
    totalBalanceCents,
    activeBalanceCents,
    loading,
    fetchAccounts,
    createAccount,
    updateAccount,
    deleteAccount,
    $reset,
  };
});
