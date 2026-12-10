import { STORAGE_KEYS, storage } from "@/utils/storage";
import type { ApiErrorEnvelope } from "./types";

export class ApiError extends Error {
  status: number;
  code: string;
  detail: unknown;

  constructor(status: number, code: string, message: string, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

type UnauthorizedHandler = (code: string) => void;
let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

export function normalizeServerUrl(url: string): string {
  return url.trim().replace(/\/+$/, "");
}

export function validateServerUrl(
  url: string,
  allowCleartextDev = import.meta.env.DEV || import.meta.env.VITE_ALLOW_CLEARTEXT_HTTP === "true",
): string | null {
  const normalized = normalizeServerUrl(url);
  if (!normalized) {
    return null; // Empty means same-origin web deployment
  }
  if (normalized.startsWith("https://")) {
    return null;
  }
  if (allowCleartextDev && /^http:\/\/(localhost|127\.0\.0\.1|10\.0\.2\.2|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$/i.test(normalized)) {
    return null;
  }
  return allowCleartextDev
    ? "服务器地址须以 https:// 开头（本地调试允许 http://localhost / 10.0.2.2 / 局域网 IP）"
    : "生产环境仅允许 https:// 服务器地址";
}

/**
 * 构建期写入的默认服务器地址（如安卓安装包内置 https://23331.cloud）。
 * 用户未在「配置服务器地址」里填入时生效；网页部署不设置该变量，仍是同源请求。
 */
export function getDefaultServerUrl(): string {
  return normalizeServerUrl(import.meta.env.VITE_DEFAULT_SERVER_URL ?? "");
}

export function getApiBaseUrl(): string {
  const configured = normalizeServerUrl(storage.get(STORAGE_KEYS.SERVER_URL) ?? "");
  const base = configured || getDefaultServerUrl();
  return base ? `${base}/api/v1` : "/api/v1";
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  skipAuth?: boolean;
  timeoutMs?: number;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { ...(options.headers ?? {}) };

  if (!options.skipAuth) {
    const token = storage.get(STORAGE_KEYS.TOKEN);
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  let body: BodyInit | undefined;
  if (options.body !== undefined) {
    if (options.body instanceof FormData) {
      body = options.body;
    } else {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.body);
    }
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), options.timeoutMs ?? 15000);

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method,
      headers,
      body,
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timeoutId);
    const isAbort = err instanceof DOMException && err.name === "AbortError";
    throw new ApiError(
      0,
      isAbort ? "NETWORK_TIMEOUT" : "NETWORK_ERROR",
      isAbort ? "请求超时，请检查网络后重试" : "无法连接服务器，请检查网络或服务器地址",
    );
  } finally {
    clearTimeout(timeoutId);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    payload = await response.json();
  }

  if (!response.ok) {
    const envelope = (payload && typeof payload === "object" ? payload : {}) as Partial<ApiErrorEnvelope>;
    const code = typeof envelope.code === "string" ? envelope.code : "HTTP_ERROR";
    const message = typeof envelope.message === "string" ? envelope.message : `请求失败 (${response.status})`;
    const detail = "detail" in envelope ? envelope.detail : null;

    if (response.status === 401 && !options.skipAuth && unauthorizedHandler) {
      unauthorizedHandler(code);
    }
    throw new ApiError(response.status, code, message, detail);
  }

  return payload as T;
}
