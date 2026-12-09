import { defineStore } from "pinia";
import { ref } from "vue";
import { apiRequest } from "@/api/client";
import type { CategoryListResponse, CategoryOut, FlowType } from "@/api/types";

export const useCategoriesStore = defineStore("categories", () => {
  const tree = ref<CategoryOut[]>([]);
  const loading = ref(false);

  async function fetchCategories(includeArchived = false): Promise<void> {
    loading.value = true;
    try {
      const res = await apiRequest<CategoryListResponse>(
        `/categories?include_archived=${includeArchived ? "true" : "false"}`,
      );
      tree.value = res.items;
    } finally {
      loading.value = false;
    }
  }

  function byFlow(flowType: FlowType, includeArchived = false): CategoryOut[] {
    return tree.value
      .filter((l1) => l1.flow_type === flowType && (includeArchived || !l1.is_archived))
      .map((l1) => ({
        ...l1,
        children: l1.children.filter((l2) => includeArchived || !l2.is_archived),
      }));
  }

  function $reset(): void {
    tree.value = [];
    loading.value = false;
  }

  return {
    tree,
    loading,
    fetchCategories,
    byFlow,
    $reset,
  };
});
