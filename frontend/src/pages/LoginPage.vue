<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError, validateServerUrl } from "@/api/client";
import { useAuthStore } from "@/stores/auth";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const username = ref("");
const password = ref("");
const serverUrlInput = ref(auth.serverUrl);
const showServerConfig = ref(Boolean(auth.serverUrl));
const submitting = ref(false);
const errorMessage = ref("");

async function handleSubmit(): Promise<void> {
  errorMessage.value = "";
  const urlError = validateServerUrl(serverUrlInput.value);
  if (urlError) {
    errorMessage.value = urlError;
    return;
  }
  if (!username.value.trim() || !password.value) {
    errorMessage.value = "请输入用户名和密码";
    return;
  }

  auth.setServerUrl(serverUrlInput.value);
  submitting.value = true;
  try {
    await auth.login(username.value, password.value);
    const rawRedirect = typeof route.query.redirect === "string" ? route.query.redirect : "";
    const redirect = rawRedirect.startsWith("/") && !rawRedirect.startsWith("//")
      ? rawRedirect
      : window.innerWidth < 768
        ? "/transactions"
        : "/dashboard";
    await router.replace(redirect);
  } catch (err) {
    if (err instanceof ApiError) {
      errorMessage.value = err.message;
    } else {
      errorMessage.value = "登录失败，请重试";
    }
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <div class="min-h-screen flex items-center justify-center bg-[var(--bg-page)] px-4 safe-top safe-bottom">
    <div class="w-full max-w-sm bg-[var(--bg-surface)] rounded-2xl border border-[var(--border-default)] p-6 shadow-sm">
      <h1 class="text-2xl font-bold text-[var(--text-primary)] mb-1">极简记账</h1>
      <p class="text-sm text-[var(--text-secondary)] mb-6">自托管无广告个人账本</p>

      <div
        v-if="auth.authNotice"
        class="mb-4 px-3 py-2.5 rounded-lg bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)] text-sm"
      >
        {{ auth.authNotice }}
      </div>

      <div
        v-if="errorMessage"
        role="alert"
        class="mb-4 px-3 py-2.5 rounded-lg bg-[var(--semantic-expense-bg)] text-[var(--semantic-expense)] text-sm"
      >
        {{ errorMessage }}
      </div>

      <form class="space-y-4" @submit.prevent="handleSubmit">
        <div>
          <label class="block text-sm font-medium text-[var(--text-primary)] mb-1">用户名</label>
          <input
            v-model="username"
            type="text"
            autocomplete="username"
            placeholder="请输入账号"
            class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm focus:outline-none focus:border-[var(--brand-primary)]"
          />
        </div>

        <div>
          <label class="block text-sm font-medium text-[var(--text-primary)] mb-1">密码</label>
          <input
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm focus:outline-none focus:border-[var(--brand-primary)]"
          />
        </div>

        <div>
          <button
            type="button"
            class="text-xs text-[var(--brand-primary)] hover:underline"
            @click="showServerConfig = !showServerConfig"
          >
            {{ showServerConfig ? "收起服务器地址配置" : "配置服务器地址（安卓/自定义域名）" }}
          </button>
          <div v-if="showServerConfig" class="mt-2">
            <input
              v-model="serverUrlInput"
              type="url"
              placeholder="留空默认同源，或填 https://book.example.com"
              class="w-full h-11 px-3 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-sm focus:outline-none focus:border-[var(--brand-primary)]"
            />
            <p class="mt-1 text-xs text-[var(--text-muted)]">
              切换服务器地址时会自动清除旧登录凭证
            </p>
          </div>
        </div>

        <button
          type="submit"
          :disabled="submitting"
          class="w-full h-11 rounded-lg bg-[var(--brand-primary)] hover:bg-[var(--brand-primary-hover)] disabled:opacity-60 text-white text-sm font-semibold transition-colors"
        >
          {{ submitting ? "登录中..." : "登录" }}
        </button>
      </form>
    </div>
  </div>
</template>
