import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import BudgetsPage from "@/pages/BudgetsPage.vue";
import { STORAGE_KEYS, storage } from "@/utils/storage";

describe("BudgetsPage warning/over/negative/archived rendering", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    storage.remove(STORAGE_KEYS.TOKEN);
  });

  it("renders 80% warning, 100% over, negative net expense 0%, and archived read-only clear button", async () => {
    storage.set(STORAGE_KEYS.TOKEN, "valid-token");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            month: "2026-03",
            total: {
              month: "2026-03",
              category_l1_id: null,
              category_l1_name: null,
              is_archived: false,
              budget_cents: 100000,
              spent_cents: 85000,
              remaining_cents: 15000,
              usage_percent: 85.0,
              status: "WARNING",
            },
            categories: [
              {
                month: "2026-03",
                category_l1_id: 10,
                category_l1_name: "餐饮美食",
                is_archived: false,
                budget_cents: 50000,
                spent_cents: 62000,
                remaining_cents: -12000,
                usage_percent: 124.0,
                status: "OVER",
              },
              {
                month: "2026-03",
                category_l1_id: 11,
                category_l1_name: "服饰退货",
                is_archived: false,
                budget_cents: 30000,
                spent_cents: -5000,
                remaining_cents: 35000,
                usage_percent: 0.0,
                status: "NORMAL",
              },
              {
                month: "2026-03",
                category_l1_id: 12,
                category_l1_name: "旧分类",
                is_archived: true,
                budget_cents: 20000,
                spent_cents: 10000,
                remaining_cents: 10000,
                usage_percent: 50.0,
                status: "NORMAL",
              },
            ],
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    const wrapper = mount(BudgetsPage);
    await flushPromises();

    const text = wrapper.text();
    expect(text).toContain("即将超支");
    expect(text).toContain("已超支 ¥120.00");
    expect(text).toContain("已用 0%（含退款冲减）");
    expect(text).toContain("剩余 ¥350.00");
    expect(text).toContain("(已停用)");
    expect(text).toContain("已停用只读");
    expect(text).toContain("清除预算");
    expect(text).not.toContain("NaN");
    expect(text).not.toContain("Infinity");
  });
});
