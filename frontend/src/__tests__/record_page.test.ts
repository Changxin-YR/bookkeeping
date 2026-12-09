import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import RecordPage from "@/pages/RecordPage.vue";
import { STORAGE_KEYS, storage } from "@/utils/storage";

describe("RecordPage form preservation and idempotency key reuse", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    storage.remove(STORAGE_KEYS.TOKEN);
  });

  it("preserves form inputs on network failure, reuses Idempotency-Key on retry, and rotates key on edit", async () => {
    storage.set(STORAGE_KEYS.TOKEN, "valid-token");
    const sentIdemKeys: string[] = [];
    let postCallCount = 0;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";

        if (url.includes("/accounts")) {
          return new Response(
            JSON.stringify({
              total_balance_cents: 10000,
              active_balance_cents: 10000,
              items: [
                {
                  id: 1,
                  name: "微信零钱",
                  account_type: "WECHAT",
                  initial_balance_cents: 10000,
                  current_balance_cents: 10000,
                  is_archived: false,
                  has_transactions: false,
                },
              ],
            }),
            { status: 200, headers: { "content-type": "application/json" } },
          );
        }

        if (url.includes("/categories")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: 10,
                  parent_id: null,
                  level: 1,
                  name: "餐饮美食",
                  flow_type: "EXPENSE",
                  sort_order: 0,
                  is_system: true,
                  is_archived: false,
                  has_transactions: false,
                  children: [
                    {
                      id: 11,
                      parent_id: 10,
                      level: 2,
                      name: "外卖",
                      flow_type: "EXPENSE",
                      sort_order: 0,
                      is_system: true,
                      is_archived: false,
                      has_transactions: false,
                      children: [],
                    },
                  ],
                },
              ],
            }),
            { status: 200, headers: { "content-type": "application/json" } },
          );
        }

        if (url.includes("/transactions") && method === "POST") {
          postCallCount += 1;
          const headers = init?.headers as Record<string, string>;
          sentIdemKeys.push(headers["Idempotency-Key"]);
          if (postCallCount <= 2) {
            throw new TypeError("Failed to fetch");
          }
          return new Response(JSON.stringify({ id: 99 }), {
            status: 201,
            headers: { "content-type": "application/json" },
          });
        }

        return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
      }),
    );

    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/record", component: RecordPage },
        { path: "/transactions", component: { template: "<div />" } },
      ],
    });
    await router.push("/record");
    await router.isReady();

    const wrapper = mount(RecordPage, {
      global: {
        plugins: [createPinia(), router],
      },
    });
    await flushPromises();

    const amountInput = wrapper.find('input[inputmode="decimal"]');
    const noteInput = wrapper.find('input[placeholder="写点备注..."]');
    await amountInput.setValue("35.50");
    await noteInput.setValue("午餐外卖");

    const saveBtn = wrapper.findAll("button").find((b) => b.text().includes("保存"))!;

    // 1st submit: network error -> form MUST remain intact
    await saveBtn.trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("无法连接服务器");
    expect((amountInput.element as HTMLInputElement).value).toBe("35.50");
    expect((noteInput.element as HTMLInputElement).value).toBe("午餐外卖");

    // 2nd submit (retry without editing): MUST reuse identical Idempotency-Key
    await saveBtn.trigger("click");
    await flushPromises();
    expect(sentIdemKeys).toHaveLength(2);
    expect(sentIdemKeys[0]).toBe(sentIdemKeys[1]);

    // Edit note -> 3rd submit MUST rotate Idempotency-Key and succeed
    await noteInput.setValue("午餐外卖加蛋");
    await saveBtn.trigger("click");
    await flushPromises();
    expect(sentIdemKeys).toHaveLength(3);
    expect(sentIdemKeys[2]).not.toBe(sentIdemKeys[1]);
  });
});
