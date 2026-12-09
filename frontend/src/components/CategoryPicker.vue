<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { CategoryOut } from "@/api/types";

const props = defineProps<{
  categories: CategoryOut[];
  modelValue: number | null;
  archivedFallback?: { id: number; name: string; l1Name: string | null } | null;
}>();

const emit = defineEmits<{
  (e: "update:modelValue", value: number): void;
}>();

const selectedL1Id = ref<number | null>(null);

watch(
  [() => props.categories, () => props.modelValue],
  () => {
    if (props.modelValue !== null) {
      const parent = props.categories.find((l1) => l1.children.some((c) => c.id === props.modelValue));
      if (parent) {
        selectedL1Id.value = parent.id;
        return;
      }
    }
    if (!props.categories.some((l1) => l1.id === selectedL1Id.value)) {
      selectedL1Id.value = props.categories[0]?.id ?? null;
    }
  },
  { immediate: true },
);

const activeChildren = computed(() => {
  const parent = props.categories.find((l1) => l1.id === selectedL1Id.value);
  return parent?.children ?? [];
});

const isUsingArchivedFallback = computed(() => {
  if (!props.archivedFallback || props.modelValue !== props.archivedFallback.id) return false;
  return !props.categories.some((l1) => l1.children.some((c) => c.id === props.archivedFallback?.id));
});
</script>

<template>
  <div class="space-y-3">
    <div
      v-if="isUsingArchivedFallback && archivedFallback"
      class="px-3 py-2 rounded-lg bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)] text-xs"
    >
      当前保留历史分类：{{ archivedFallback.l1Name ? `${archivedFallback.l1Name} / ` : "" }}{{ archivedFallback.name }} (已停用)
    </div>

    <div v-if="categories.length === 0" class="text-sm text-[var(--text-secondary)] py-2">
      暂无可用分类
    </div>

    <template v-else>
      <div class="flex gap-2 overflow-x-auto pb-1">
        <button
          v-for="l1 in categories"
          :key="l1.id"
          type="button"
          class="shrink-0 min-h-[38px] px-3.5 rounded-full text-sm font-medium border transition-colors"
          :class="
            selectedL1Id === l1.id
              ? 'bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]'
              : 'bg-[var(--bg-subtle)] text-[var(--text-primary)] border-transparent'
          "
          @click="selectedL1Id = l1.id"
        >
          {{ l1.name }}
        </button>
      </div>

      <div class="grid grid-cols-3 sm:grid-cols-4 gap-2">
        <button
          v-for="l2 in activeChildren"
          :key="l2.id"
          type="button"
          class="min-h-[44px] px-2 py-2 rounded-lg text-sm font-medium border text-center transition-colors"
          :class="
            modelValue === l2.id
              ? 'bg-blue-50 text-[var(--brand-primary)] border-[var(--brand-primary)]'
              : 'bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-default)]'
          "
          @click="emit('update:modelValue', l2.id)"
        >
          {{ l2.name }}
        </button>
      </div>
    </template>
  </div>
</template>
