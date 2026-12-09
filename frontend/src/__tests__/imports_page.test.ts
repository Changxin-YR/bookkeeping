import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import ImportsPage from "@/pages/ImportsPage.vue";
import { STORAGE_KEYS, storage } from "@/utils/storage";

describe("ImportsPage rollback BATCH_MUTATED conflict display", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    storage.remove(STORAGE_KEYS.TOKEN);
  });

  it("displays BATCH_MUTATED conflict IDs clearly when rollback is rejected", async () => {
    storage.set(STORAGE_KEYS.TOKEN, "valid-token");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/accounts")) {
          return new Response(JSON.stringify({ total_balance_cents: 0, active_balance_cents: 0, items: [] }), {
            status: 200,
            headers: { "content-type": "application/json" },
          });
        }
        if (url.includes("/categories")) {
          return new Response(JSON.stringify({ items: [] }), {
            status: 200,
            headers: { "content-type": "application/json" },
          });
        }
        if (url.includes("/imports/batches")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  batch_id: 8,
                  source: "WECHAT",
                  filename: "微信支付账单.xlsx",
                  status: "COMMITTED",
                  total_rows: 10,
                  invalid_rows: 0,
                  imported_rows: 10,
                  skipped_rows: 0,
                  expires_at: "2026-12-10T00:00:00+08:00",
                  created_at: "2026-12-09T00:00:00+08:00",
                  committed_at: "2026-12-09T00:01:00+08:00",
                  rolled_back_at: null,
                },
              ],
            }),
            { status: 200, headers: { "content-type": "application/json" } },
          );
        }
        if (url.includes("/imports/8/rollback") && init?.method === "POST") {
          return new Response(
            JSON.stringify({
              code: "BATCH_MUTATED",
              message: "批次流水已修改",
              detail: { expected_rows: 10, actual_rows: 9, mutated_transaction_ids: [501, 502] },
            }),
            { status: 409, headers: { "content-type": "application/json" } },
          );
        }
        return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
      }),
    );

    const wrapper = mount(ImportsPage, { global: { plugins: [createPinia()] } });
    await flushPromises();

    // Switch to History tab
    const historyBtn = wrapper.findAll("button").find((b) => b.text().includes("导入批次历史"))!;
    await historyBtn.trigger("click");
    await flushPromises();

    // Trigger rollback
    const rollbackBtn = wrapper.findAll("button").find((b) => b.text().includes("整批撤销"))!;
    await rollbackBtn.trigger("click");
    await flushPromises();

    const confirmBtn = wrapper.findAll("button").find((b) => b.text().includes("确认撤销"))!;
    await confirmBtn.trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain("501, 502");
  });
});
