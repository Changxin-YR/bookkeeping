import { createPinia } from "pinia";
import { createApp } from "vue";
import { setUnauthorizedHandler } from "@/api/client";
import { initNativeBridge } from "@/native/capacitor";
import App from "./App.vue";
import router from "./router";
import { useAuthStore } from "./stores/auth";
import "./style.css";

async function bootstrap(): Promise<void> {
  await initNativeBridge(router);

  const app = createApp(App);
  const pinia = createPinia();

  app.use(pinia);
  app.use(router);

  setUnauthorizedHandler((code) => {
    const auth = useAuthStore(pinia);
    const notice = code === "TOKEN_EXPIRED" ? "登录已过期，请重新登录" : "登录凭证无效，请重新登录";
    auth.clearSession(notice);
    if (router.currentRoute.value.path !== "/login") {
      void router.replace({ path: "/login", query: { redirect: router.currentRoute.value.fullPath } });
    }
  });

  app.mount("#app");
}

void bootstrap();
