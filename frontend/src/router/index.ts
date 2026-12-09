import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";
import AccountsPage from "@/pages/AccountsPage.vue";
import BudgetsPage from "@/pages/BudgetsPage.vue";
import CategoriesPage from "@/pages/CategoriesPage.vue";
import DashboardPage from "@/pages/DashboardPage.vue";
import ImportsPage from "@/pages/ImportsPage.vue";
import LoginPage from "@/pages/LoginPage.vue";
import RecordPage from "@/pages/RecordPage.vue";
import TransactionsPage from "@/pages/TransactionsPage.vue";
import { useAuthStore } from "@/stores/auth";

export const routes: RouteRecordRaw[] = [
  {
    path: "/login",
    name: "login",
    component: LoginPage,
    meta: { public: true, title: "登录" },
  },
  {
    path: "/",
    redirect: () => (window.innerWidth < 768 ? "/transactions" : "/dashboard"),
  },
  {
    path: "/dashboard",
    name: "dashboard",
    component: DashboardPage,
    meta: { title: "月度复盘" },
  },
  {
    path: "/transactions",
    name: "transactions",
    component: TransactionsPage,
    meta: { title: "流水明细" },
  },
  {
    path: "/record",
    name: "record",
    component: RecordPage,
    meta: { title: "记一笔", hideBottomNav: true, showBack: true },
  },
  {
    path: "/transactions/:id/edit",
    name: "transaction-edit",
    component: RecordPage,
    meta: { title: "编辑流水", hideBottomNav: true, showBack: true },
  },
  {
    path: "/imports",
    name: "imports",
    component: ImportsPage,
    meta: { title: "账单导入" },
  },
  {
    path: "/budgets",
    name: "budgets",
    component: BudgetsPage,
    meta: { title: "预算管理" },
  },
  {
    path: "/accounts",
    name: "accounts",
    component: AccountsPage,
    meta: { title: "账户与资产" },
  },
  {
    path: "/categories",
    name: "categories",
    component: CategoriesPage,
    meta: { title: "分类管理" },
  },
  {
    path: "/:pathMatch(.*)*",
    redirect: () => (window.innerWidth < 768 ? "/transactions" : "/dashboard"),
  },
];

export function createAppRouter() {
  const router = createRouter({
    history: createWebHistory(),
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
