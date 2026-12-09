<script setup lang="ts">
import { useRoute } from "vue-router";

const route = useRoute();
</script>

<template>
  <div class="bg-[var(--bg-surface)] rounded-xl border border-[var(--border-default)] p-8 text-center space-y-2">
    <h2 class="text-lg font-semibold text-[var(--text-primary)]">{{ route.meta.title }}</h2>
    <p class="text-sm text-[var(--text-secondary)]">该桌面端功能模块将在 T005 阶段接入。</p>
  </div>
</template>
