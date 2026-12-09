export interface StorageAdapter {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

const memoryFallback = new Map<string, string>();

const webAdapter: StorageAdapter = {
  getItem(key: string) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return memoryFallback.get(key) ?? null;
    }
  },
  setItem(key: string, value: string) {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      memoryFallback.set(key, value);
    }
  },
  removeItem(key: string) {
    try {
      window.localStorage.removeItem(key);
    } catch {
      memoryFallback.delete(key);
    }
  },
};

let activeAdapter: StorageAdapter = webAdapter;

export function setStorageAdapter(adapter: StorageAdapter): void {
  activeAdapter = adapter;
}

export const storage = {
  get(key: string): string | null {
    return activeAdapter.getItem(key);
  },
  set(key: string, value: string): void {
    activeAdapter.setItem(key, value);
  },
  remove(key: string): void {
    activeAdapter.removeItem(key);
  },
};

export const STORAGE_KEYS = {
  TOKEN: "bk_access_token",
  USER: "bk_user",
  SERVER_URL: "bk_server_url",
} as const;
