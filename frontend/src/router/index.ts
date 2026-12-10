import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";
import { useAuthStore } from "@/stores/auth";

export const routes: RouteRecordRaw[] = [
  {
    path: "/login",
    name: "login",
    component: () => import("@/pages/LoginPage.vue"),
    meta: { public: true, title: "登录" },
  },
  {
    path: "/",
    redirect: () => (window.innerWidth < 768 ? "/transactions" : "/dashboard"),
  },
  {
    path: "/dashboard",
    name: "dashboard",
    component: () => import("@/pages/DashboardPage.vue"),
    meta: { title: "月度复盘" },
  },
  {
    path: "/transactions",
    name: "transactions",
    component: () => import("@/pages/TransactionsPage.vue"),
    meta: { title: "流水明细" },
  },
  {
    path: "/record",
    name: "record",
    component: () => import("@/pages/RecordPage.vue"),
    meta: { title: "记一笔", hideBottomNav: true, showBack: true },
  },
  {
    path: "/transactions/:id/edit",
    name: "transaction-edit",
    component: () => import("@/pages/RecordPage.vue"),
    meta: { title: "编辑流水", hideBottomNav: true, showBack: true },
  },
  {
    path: "/imports",
    name: "imports",
    component: () => import("@/pages/ImportsPage.vue"),
    meta: { title: "账单导入" },
  },
  {
    path: "/budgets",
    name: "budgets",
    component: () => import("@/pages/BudgetsPage.vue"),
    meta: { title: "预算管理" },
  },
  {
    path: "/accounts",
    name: "accounts",
    component: () => import("@/pages/AccountsPage.vue"),
    meta: { title: "账户与资产" },
  },
  {
    path: "/categories",
    name: "categories",
    component: () => import("@/pages/CategoriesPage.vue"),
    meta: { title: "分类管理" },
  },
  {
    path: "/:pathMatch(.*)*",
    redirect: () => (window.innerWidth < 768 ? "/transactions" : "/dashboard"),
  },
];

export function createAppRouter() {
  const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    routes,
  });

  router.beforeEach((to) => {
    const auth = useAuthStore();
    if (!to.meta.public && !auth.isAuthenticated) {
      return { path: "/login", query: { redirect: to.fullPath } };
    }
    if (to.path === "/login" && auth.isAuthenticated) {
      return window.innerWidth < 768 ? "/transactions" : "/dashboard";
    }
    return true;
  });

  return router;
}

const router = createAppRouter();
export default router;
