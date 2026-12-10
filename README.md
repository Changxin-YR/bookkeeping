# 极简自托管个人记账系统（随手记核心复刻）v1.0

无广告、零浮点、云端实时同步的自托管个人账本。支持手机安卓独立 `.apk` 快捷记账与电脑网页端微信（`.xlsx`/`.csv`）和支付宝（`.csv`）账单批量导入、四级自动归类、整批撤销、月度复盘下钻与预算预警。

---

## 1. 自有服务器 Docker 一键部署

1. 复制环境变量模板并填写强密码与至少 32 字符的 `JWT_SECRET`：
   ```bash
   cd deploy
   cp .env.example .env
   # 编辑 .env，设置 POSTGRES_PASSWORD、JWT_SECRET、CORS_ALLOW_ORIGINS
   ```
2. 启动 PostgreSQL 16 + FastAPI 后端 + Nginx 前端：
   ```bash
   docker compose up -d --build
   ```
3. 初始化个人账号与默认两级分类/关键词规则（关闭公开注册，仅通过 CLI 创建）：
   ```bash
   docker exec -it bk-backend python -m app.cli seed-user admin your_strong_password
   docker exec -it bk-backend python -m app.cli seed-defaults --username admin
   ```
4. 在宿主机 Caddy 或 Nginx 上将你的 HTTPS 域名反代到 `http://127.0.0.1:8080`（默认 `WEB_HTTP_PORT`）。

> **子目录部署**：如需把站点挂在 `https://<域名>/bookkeeping/` 下，在 `deploy/.env` 设置
> `WEB_BASE_PATH=/bookkeeping/`，宿主机 Nginx 把 `/bookkeeping/` 前缀剥掉后反代到
> `http://127.0.0.1:<WEB_HTTP_PORT>/`，并把 `/api/` 反代到同一端口即可（示例见
> `deploy/host-nginx.example.conf`）。前端构建会把 `base` 注入为同一路径，刷新任意深链接都不会 404。
>
> 当前线上实例：<https://23331.cloud/bookkeeping/>（CentOS 7 + Docker Compose + 宿主机 Nginx TLS）。

---

## 2. 每日定时备份与恢复冒烟验证

* 配置宿主机 `crontab -e`（每日东八区 03:00 执行）：
  ```cron
  0 3 * * * /path/to/bookkeeping/deploy/backup.sh >> /var/log/bk-backup.log 2>&1
  ```
* 手动执行恢复冒烟演练（在隔离临时库 `bk_restore_verify` 恢复并校验核心表后自动销毁）：
  ```bash
  ./deploy/verify-restore.sh /var/backups/bookkeeping/bk_YYYY-MM-DD_HHMMSS.dump.gz
  # 加密备份同样支持：./deploy/verify-restore.sh /var/backups/bookkeeping/bk_YYYY-MM-DD_HHMMSS.dump.gz.gpg
  ```
* 备份默认以 `0600` 权限、`0700` 目录保存；在 `deploy/.env` 设置 `BACKUP_GPG_RECIPIENT=<公钥邮箱>` 后，
  备份会额外用 GPG 公钥加密为 `.dump.gz.gpg`（需宿主机已安装 `gpg` 并导入接收者公钥）。

---

## 3. 安卓独立 `.apk` 构建（Capacitor）

```bash
cd frontend
npm ci
# Debug APK（允许 10.0.2.2 / 局域网 HTTP 调试；生产仍强制 HTTPS）
npm run build:android:debug
cd android
./gradlew assembleDebug
cd ..

# Release APK（强制 HTTPS，需在 android/app/build.gradle 配置签名）
npm run build
npx cap sync android
cd android
./gradlew assembleRelease
```

> Debug 构建脚本会设置 `VITE_ALLOW_CLEARTEXT_HTTP=true` 与 `CAPACITOR_CLEARTEXT=true`，
> 同时让 WebView 使用 `http://localhost` scheme 并写入 cleartext 配置；Release/生产构建不设置这两个变量，
> 仍只允许 HTTPS。若手动构建 debug，请自行设置这两个环境变量后再执行 `vite build` + `npx cap sync android`。
> 后端 `CORS_ALLOW_ORIGINS` 需包含 `http://localhost`（默认值已包含），否则 Debug APK 跨域请求会被拒绝。

安装后在登录页展开“配置服务器地址”，填入你的 HTTPS 域名（如 `https://book.example.com`）即可云端同步；Debug 联调可填 `http://10.0.2.2:8000` 或局域网地址。
