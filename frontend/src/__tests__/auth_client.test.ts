import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, setUnauthorizedHandler, validateServerUrl } from "@/api/client";
import { useAccountsStore } from "@/stores/accounts";
import { useAuthStore } from "@/stores/auth";
import { STORAGE_KEYS, storage } from "@/utils/storage";

describe("auth store and API client 401/serverUrl semantics", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    storage.remove(STORAGE_KEYS.TOKEN);
    storage.remove(STORAGE_KEYS.USER);
    storage.remove(STORAGE_KEYS.SERVER_URL);
  });

  afterEach(() => {
    setUnauthorizedHandler(null);
    vi.restoreAllMocks();
  });

  it("atomically clears token and domain stores when serverUrl changes", () => {
    const auth = useAuthStore();
    const accounts = useAccountsStore();

    storage.set(STORAGE_KEYS.TOKEN, "token-old");
    auth.token = "token-old";
    auth.user = { id: 1, username: "alice" };
    accounts.totalBalanceCents = 99900;

    auth.setServerUrl("https://book2.example.com/");
    expect(auth.serverUrl).toBe("https://book2.example.com");
    expect(auth.token).toBeNull();
    expect(auth.user).toBeNull();
    expect(storage.get(STORAGE_KEYS.TOKEN)).toBeNull();
    expect(accounts.totalBalanceCents).toBe(0);
  });

  it("validates HTTPS in release mode and allows dev hosts in dev mode", () => {
    expect(validateServerUrl("https://book.example.com", false)).toBeNull();
    expect(validateServerUrl("http://192.168.1.5:8000", false)).not.toBeNull();
    expect(validateServerUrl("http://192.168.1.5:8000", true)).toBeNull();
    expect(validateServerUrl("http://10.0.2.2:8000", true)).toBeNull();
  });

  it("triggers unauthorized handler on 401 TOKEN_EXPIRED", async () => {
    const auth = useAuthStore();
    storage.set(STORAGE_KEYS.TOKEN, "expired-jwt");
    auth.token = "expired-jwt";

    const handler = vi.fn((code: string) => {
      auth.clearSession(code === "TOKEN_EXPIRED" ? "登录已过期，请重新登录" : "登录无效");
    });
    setUnauthorizedHandler(handler);

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ code: "TOKEN_EXPIRED", message: "登录已过期", detail: null }),
          { status: 401, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    await expect(apiRequest("/accounts")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledWith("TOKEN_EXPIRED");
    expect(auth.token).toBeNull();
    expect(auth.authNotice).toBe("登录已过期，请重新登录");
  });
});
