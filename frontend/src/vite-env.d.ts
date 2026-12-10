/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 构建期默认服务器地址，安卓包内置用；网页部署留空走同源 */
  readonly VITE_DEFAULT_SERVER_URL?: string;
  /** 仅调试构建使用：允许 http 明文连本地/局域网后端 */
  readonly VITE_ALLOW_CLEARTEXT_HTTP?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
