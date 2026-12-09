<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();

const pageTitle = computed(() => (route.meta.title as string) || "极简记账");
const hideBottomNav = computed(() => Boolean(route.meta.hideBottomNav));
const showBack = computed(() => Boolean(route.meta.showBack));
</script>

<template>
  <div class="min-h-screen flex flex-col bg-[var(--bg-page)]">
    <header
      class="sticky top-0 z-20 bg-[var(--bg-surface)] border-b border-[var(--border-default)] safe-top"
    >
      <div class="h-12 px-4 flex items-center justify-between">
        <button
          v-if="showBack"
          type="button"
          class="min-w-[44px] min-h-[44px] -ml-2 flex items-center text-[var(--brand-primary)] text-sm font-medium"
          @click="router.back()"
        >
          ← 返回
        </button>
        <div v-else class="w-10" />
        <h1 class="text-base font-semibold text-[var(--text-primary)] truncate">{{ pageTitle }}</h1>
        <div class="w-10" />
      </div>
    </header>

    <main class="flex-1 w-full max-w-lg mx-auto px-3 pt-3" :class="hideBottomNav ? 'pb-6' : 'pb-24'">
      <slot />
    </main>

    <nav
      v-if="!hideBottomNav"
      class="fixed bottom-0 left-0 right-0 z-30 bg-[var(--bg-surface)] border-t border-[var(--border-default)] safe-bottom"
    >
      <div class="max-w-lg mx-auto h-14 px-4 grid grid-cols-3 items-center">
        <RouterLink
          to="/transactions"
          class="flex flex-col items-center justify-center min-h-[44px] text-xs font-medium"
          :class="route.path === '/transactions' ? 'text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
        >
          <span>流水</span>
        </RouterLink>

        <div class="flex justify-center">
          <RouterLink
            to="/record"
            class="h-11 px-5 rounded-full bg-[var(--brand-primary)] hover:bg-[var(--brand-primary-hover)] text-white text-sm font-semibold flex items-center justify-center shadow-sm"
          >
            + 记一笔
          </RouterLink>
        </div>

        <RouterLink
          to="/accounts"
          class="flex flex-col items-center justify-center min-h-[44px] text-xs font-medium"
          :class="route.path === '/accounts' ? 'text-[var(--brand-primary)]' : 'text-[var(--text-secondary)]'"
        >
          <span>资产与设置</span>
        </RouterLink>
      </div>
    </nav>
  </div>
</template>
