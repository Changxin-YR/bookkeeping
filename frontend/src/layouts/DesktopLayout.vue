<script setup lang="ts">
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "@/stores/auth";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const navItems = [
  { to: "/dashboard", label: "月度复盘" },
  { to: "/transactions", label: "流水明细" },
  { to: "/imports", label: "账单导入" },
  { to: "/budgets", label: "预算管理" },
  { to: "/accounts", label: "账户管理" },
  { to: "/categories", label: "分类管理" },
];

async function handleLogout(): Promise<void> {
  await auth.logout();
  router.replace("/login");
}
</script>

<template>
  <div class="min-h-screen flex bg-[var(--bg-page)]">
    <aside
      class="w-[220px] shrink-0 bg-[var(--bg-surface)] border-r border-[var(--border-default)] flex flex-col justify-between p-4 sticky top-0 h-screen"
    >
      <div>
        <div class="px-3 py-2 mb-4 flex items-center justify-between">
          <span class="text-lg font-bold text-[var(--text-primary)]">极简记账</span>
          <RouterLink
            to="/record"
            class="text-xs font-semibold px-2.5 py-1.5 rounded-lg bg-[var(--brand-primary)] text-white hover:bg-[var(--brand-primary-hover)]"
          >
            + 记一笔
          </RouterLink>
        </div>

        <nav class="space-y-1">
          <RouterLink
            v-for="item in navItems"
            :key="item.to"
            :to="item.to"
            class="block px-3 py-2.5 rounded-lg text-sm font-medium transition-colors"
            :class="
              route.path === item.to
                ? 'bg-blue-50 text-[var(--brand-primary)]'
                : 'text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]'
            "
          >
            {{ item.label }}
          </RouterLink>
        </nav>
      </div>

      <div class="pt-4 border-t border-[var(--border-default)] flex items-center justify-between px-2">
        <span class="text-sm text-[var(--text-secondary)] truncate">{{ auth.user?.username ?? "已登录" }}</span>
        <button
          type="button"
          class="text-xs font-medium text-[var(--semantic-expense)] hover:underline"
          @click="handleLogout"
        >
          退出
        </button>
      </div>
    </aside>

    <main class="flex-1 min-w-0 p-6">
      <div class="max-w-6xl mx-auto">
        <slot />
      </div>
    </main>
  </div>
</template>
