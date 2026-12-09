<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ApiError, apiRequest } from "@/api/client";
import type { CategoryOut, FlowType } from "@/api/types";
import { useCategoriesStore } from "@/stores/categories";

const categoriesStore = useCategoriesStore();

const activeFlow = ref<FlowType>("EXPENSE");
const includeArchived = ref(false);
const errorMessage = ref("");

const newL1Name = ref("");
const addingChildFor = ref<number | null>(null);
const newChildName = ref("");
const renamingId = ref<number | null>(null);
const renameInput = ref("");
const submitting = ref(false);

const visibleTree = computed(() => categoriesStore.byFlow(activeFlow.value, includeArchived.value));

async function refresh(): Promise<void> {
  errorMessage.value = "";
  try {
    await categoriesStore.fetchCategories(includeArchived.value);
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "加载分类失败";
  }
}

async function createL1(): Promise<void> {
  if (submitting.value) return;
  if (!newL1Name.value.trim()) {
    errorMessage.value = "请输入一级分类名称";
    return;
  }
  submitting.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<CategoryOut>("/categories", {
      method: "POST",
      body: { parent_id: null, name: newL1Name.value.trim(), flow_type: activeFlow.value, sort_order: 0 },
    });
    newL1Name.value = "";
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "新增一级分类失败";
  } finally {
    submitting.value = false;
  }
}

async function createL2(parentId: number): Promise<void> {
  if (submitting.value) return;
  if (!newChildName.value.trim()) {
    errorMessage.value = "请输入二级分类名称";
    return;
  }
  submitting.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<CategoryOut>("/categories", {
      method: "POST",
      body: { parent_id: parentId, name: newChildName.value.trim(), flow_type: activeFlow.value, sort_order: 0 },
    });
    addingChildFor.value = null;
    newChildName.value = "";
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "新增二级分类失败";
  } finally {
    submitting.value = false;
  }
}

async function saveRename(id: number): Promise<void> {
  if (submitting.value) return;
  if (!renameInput.value.trim()) {
    errorMessage.value = "请输入分类名称";
    return;
  }
  submitting.value = true;
  errorMessage.value = "";
  try {
    await apiRequest<CategoryOut>(`/categories/${id}`, {
      method: "PATCH",
      body: { name: renameInput.value.trim() },
    });
    renamingId.value = null;
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "重命名失败";
  } finally {
    submitting.value = false;
  }
}

async function toggleArchive(cat: CategoryOut): Promise<void> {
  errorMessage.value = "";
  try {
    await apiRequest<CategoryOut>(`/categories/${cat.id}`, {
      method: "PATCH",
      body: { is_archived: !cat.is_archived },
    });
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "操作失败";
  }
}

async function deleteCat(cat: CategoryOut): Promise<void> {
  if (!window.confirm(`确认删除分类「${cat.name}」？`)) return;
  errorMessage.value = "";
  try {
    await apiRequest<void>(`/categories/${cat.id}`, { method: "DELETE" });
    await refresh();
  } catch (err) {
    errorMessage.value = err instanceof ApiError ? err.message : "删除失败";
  }
}

onMounted(() => {
  void refresh();
});
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-xl font-bold text-[var(--text-primary)]">两级分类管理</h1>
      <div class="flex items-center gap-3">
        <div class="flex bg-[var(--bg-subtle)] p-1 rounded-lg text-sm">
          <button
            type="button"
            class="px-3 py-1 rounded-md font-medium"
            :class="activeFlow === 'EXPENSE' ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
            @click="activeFlow = 'EXPENSE'"
          >
            支出分类
          </button>
          <button
            type="button"
            class="px-3 py-1 rounded-md font-medium"
            :class="activeFlow === 'INCOME' ? 'bg-[var(--bg-surface)] text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
            @click="activeFlow = 'INCOME'"
          >
            收入分类
          </button>
        </div>
        <label class="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
          <input v-model="includeArchived" type="checkbox" @change="refresh" />
          显示已停用
        </label>
      </div>
    </div>

    <div
      v-if="errorMessage"
      role="alert"
      class="px-3 py-2.5 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm"
    >
      {{ errorMessage }}
    </div>

    <!-- Add L1 -->
    <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-3 flex gap-2">
      <input
        v-model="newL1Name"
        type="text"
        maxlength="64"
        placeholder="输入新的一级分类名称"
        class="flex-1 h-9 px-3 rounded-lg border border-[var(--border-default)] text-sm"
        @keyup.enter="createL1"
      />
      <button
        type="button"
        :disabled="submitting"
        class="h-9 px-4 rounded-lg bg-[var(--brand-primary)] text-white text-sm font-medium disabled:opacity-60"
        @click="createL1"
      >
        + 新增一级分类
      </button>
    </div>

    <!-- Tree -->
    <div class="space-y-3">
      <div
        v-for="l1 in visibleTree"
        :key="l1.id"
        class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] overflow-hidden"
      >
        <div class="px-4 py-3 bg-[var(--bg-subtle)] flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <template v-if="renamingId === l1.id">
              <input v-model="renameInput" class="h-8 px-2 rounded border border-[var(--border-default)] bg-white text-sm" />
              <button type="button" class="text-xs text-[var(--brand-primary)] font-medium" @click="saveRename(l1.id)">保存</button>
              <button type="button" class="text-xs text-[var(--text-secondary)]" @click="renamingId = null">取消</button>
            </template>
            <template v-else>
              <span class="font-semibold text-sm">{{ l1.name }}</span>
              <span v-if="l1.is_archived" class="text-xs text-[var(--semantic-warning)]">(已停用)</span>
            </template>
          </div>
          <div class="flex items-center gap-3 text-xs">
            <button
              v-if="!l1.is_archived"
              type="button"
              class="text-[var(--brand-primary)] hover:underline"
              @click="addingChildFor = addingChildFor === l1.id ? null : l1.id; newChildName = ''"
            >
              + 子分类
            </button>
            <button type="button" class="text-[var(--text-secondary)] hover:underline" @click="renamingId = l1.id; renameInput = l1.name">
              重命名
            </button>
            <button type="button" class="text-[var(--text-secondary)] hover:underline" @click="toggleArchive(l1)">
              {{ l1.is_archived ? "启用" : "停用" }}
            </button>
            <button
              v-if="l1.children.length === 0 && !l1.has_transactions"
              type="button"
              class="text-[var(--semantic-expense)] hover:underline"
              @click="deleteCat(l1)"
            >
              删除
            </button>
          </div>
        </div>

        <div v-if="addingChildFor === l1.id" class="px-4 py-2.5 border-b border-[var(--border-default)] flex gap-2 bg-blue-50/40">
          <input
            v-model="newChildName"
            type="text"
            placeholder="输入新的二级分类名称"
            class="flex-1 h-8 px-2.5 rounded border border-[var(--border-default)] bg-white text-sm"
            @keyup.enter="createL2(l1.id)"
          />
          <button type="button" class="h-8 px-3 rounded bg-[var(--brand-primary)] text-white text-xs font-medium" @click="createL2(l1.id)">
            添加
          </button>
        </div>

        <div class="divide-y divide-[var(--border-default)]">
          <div v-if="l1.children.length === 0" class="px-4 py-3 text-xs text-[var(--text-muted)]">暂无二级分类</div>
          <div
            v-for="l2 in l1.children"
            :key="l2.id"
            class="px-4 py-2.5 flex items-center justify-between text-sm"
          >
            <div class="flex items-center gap-2">
              <template v-if="renamingId === l2.id">
                <input v-model="renameInput" class="h-8 px-2 rounded border border-[var(--border-default)] text-sm" />
                <button type="button" class="text-xs text-[var(--brand-primary)] font-medium" @click="saveRename(l2.id)">保存</button>
                <button type="button" class="text-xs text-[var(--text-secondary)]" @click="renamingId = null">取消</button>
              </template>
              <template v-else>
                <span>{{ l2.name }}</span>
                <span v-if="l2.is_archived" class="text-xs text-[var(--semantic-warning)]">(已停用)</span>
              </template>
            </div>
            <div class="flex items-center gap-3 text-xs">
              <button type="button" class="text-[var(--text-secondary)] hover:underline" @click="renamingId = l2.id; renameInput = l2.name">
                重命名
              </button>
              <button type="button" class="text-[var(--text-secondary)] hover:underline" @click="toggleArchive(l2)">
                {{ l2.is_archived ? "启用" : "停用" }}
              </button>
              <button
                v-if="!l2.has_transactions"
                type="button"
                class="text-[var(--semantic-expense)] hover:underline"
                @click="deleteCat(l2)"
              >
                删除
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
