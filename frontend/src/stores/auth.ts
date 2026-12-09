import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { apiRequest, normalizeServerUrl } from "@/api/client";
import type { LoginResponse, UserOut } from "@/api/types";
import { STORAGE_KEYS, storage } from "@/utils/storage";
import { useAccountsStore } from "./accounts";
import { useCategoriesStore } from "./categories";

function loadStoredUser(): UserOut | null {
  const raw = storage.get(STORAGE_KEYS.USER);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserOut;
  } catch {
    return null;
  }
}

export const useAuthStore = defineStore("auth", () => {
  const token = ref<string | null>(storage.get(STORAGE_KEYS.TOKEN));
  const user = ref<UserOut | null>(loadStoredUser());
  const serverUrl = ref<string>(storage.get(STORAGE_KEYS.SERVER_URL) ?? "");
  const authNotice = ref<string>("");

  const isAuthenticated = computed(() => Boolean(token.value));

  function clearSession(notice = ""): void {
    token.value = null;
    user.value = null;
    authNotice.value = notice;
    storage.remove(STORAGE_KEYS.TOKEN);
    storage.remove(STORAGE_KEYS.USER);
    useAccountsStore().$reset();
    useCategoriesStore().$reset();
  }

  function setServerUrl(nextUrl: string): void {
    const normalized = normalizeServerUrl(nextUrl);
    if (normalized !== serverUrl.value) {
      serverUrl.value = normalized;
      if (normalized) {
        storage.set(STORAGE_KEYS.SERVER_URL, normalized);
      } else {
        storage.remove(STORAGE_KEYS.SERVER_URL);
      }
      // Atomically clear old token and cached domain stores on server switch
      clearSession("");
    }
  }

  async function login(username: string, password: string): Promise<void> {
    const res = await apiRequest<LoginResponse>("/auth/login", {
      method: "POST",
      body: { username: username.trim(), password },
      skipAuth: true,
    });
    token.value = res.access_token;
    user.value = res.user;
    authNotice.value = "";
    storage.set(STORAGE_KEYS.TOKEN, res.access_token);
    storage.set(STORAGE_KEYS.USER, JSON.stringify(res.user));
  }

  async function logout(): Promise<void> {
    try {
      // Revoke the server session, but never keep the user waiting long when
      // the network is down; local credentials are cleared either way.
      await apiRequest<void>("/auth/logout", { method: "POST", timeoutMs: 4000 });
    } catch {
      // Local session must still be cleared when the server is unreachable.
    }
    clearSession("");
  }

  return {
    token,
    user,
    serverUrl,
    authNotice,
    isAuthenticated,
    login,
    logout,
    clearSession,
    setServerUrl,
  };
});
