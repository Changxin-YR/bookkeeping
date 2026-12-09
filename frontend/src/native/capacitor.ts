import { App as CapApp } from "@capacitor/app";
import { Capacitor } from "@capacitor/core";
import { Preferences } from "@capacitor/preferences";
import { StatusBar, Style } from "@capacitor/status-bar";
import type { Router } from "vue-router";
import { STORAGE_KEYS, setStorageAdapter } from "@/utils/storage";

const ROOT_TAB_PATHS = new Set(["/transactions", "/accounts", "/dashboard", "/login"]);

function showExitToast(message: string): void {
  const existing = document.getElementById("bk-exit-toast");
  if (existing) existing.remove();
  const el = document.createElement("div");
  el.id = "bk-exit-toast";
  el.textContent = message;
  el.style.cssText =
    "position:fixed;bottom:84px;left:50%;transform:translateX(-50%);background:rgba(17,24,39,0.88);color:#fff;padding:8px 16px;border-radius:9999px;font-size:13px;z-index:9999;";
  document.body.appendChild(el);
  window.setTimeout(() => el.remove(), 1800);
}

export async function initNativeBridge(router: Router): Promise<void> {
  if (!Capacitor.isNativePlatform()) {
    return;
  }

  // Hydrate cached Preferences synchronously-accessible in memory so auth store & API client read instantly
  const cache = new Map<string, string>();
  for (const key of Object.values(STORAGE_KEYS)) {
    const { value } = await Preferences.get({ key });
    if (value !== null) {
      cache.set(key, value);
    }
  }

  setStorageAdapter({
    getItem(key: string) {
      return cache.get(key) ?? null;
    },
    setItem(key: string, value: string) {
      cache.set(key, value);
      void Preferences.set({ key, value });
    },
    removeItem(key: string) {
      cache.delete(key);
      void Preferences.remove({ key });
    },
  });

  try {
    await StatusBar.setOverlaysWebView({ overlay: false });
    await StatusBar.setStyle({ style: Style.Light });
  } catch {
    // Ignore on platforms where StatusBar is unavailable
  }

  let lastBackPress = 0;
  await CapApp.addListener("backButton", () => {
    const currentPath = router.currentRoute.value.path;
    if (!ROOT_TAB_PATHS.has(currentPath)) {
      router.back();
      return;
    }
    const now = Date.now();
    if (now - lastBackPress < 2000) {
      void CapApp.exitApp();
    } else {
      lastBackPress = now;
      showExitToast("再按一次退出应用");
    }
  });
}
